"""`read_documents` (`harness.documents`): the text of documents at links, page by page, extracted in this process
with NVIDIA's NeMo Retriever Library (`nemo_retriever`, the `retriever` extra).

The tool fetches each link itself (httpx, with the process's proxy settings), up to `HARNESS_DOCUMENTS_MAX_BYTES`
(50 MB by default) each, into a scratch directory. It then runs NeMo Retriever's in-process ingestor over the files
with text extraction only: PDFs through pdfium, Word and PowerPoint files turned into PDFs by LibreOffice (which the
platform image installs, headless) and read the same way, web pages as Markdown, and text, Markdown and JSON as they
are. No NIM, GPU or embedding is involved. Web pages and text come back in parts, chunked with the tokenizer NeMo Retriever pins;
the platform image caches it at build time. `HARNESS_RETRIEVER_TOKENIZER` names a directory holding a
`tokenizer.json` to use instead.

Each document comes back under `## <link>`, page by page (`### Page n`, or `### Part n` for a web page or text), from
`first_page` on and up to `max_chars`. Where the text is cut, a note says which page to ask for next. A link that
couldn't be read says why. Extractions run one at a time; the last few documents read are kept for ten minutes, so
reading on through a long one doesn't fetch it again.
"""

import asyncio
import os
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

from langchain.tools import tool

TYPES = {"application/pdf": ".pdf", "text/html": ".html", "application/xhtml+xml": ".html", "text/plain": ".txt",
         "text/markdown": ".md", "application/json": ".json",
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
         "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx"}
SUFFIXES = frozenset(TYPES.values()) | {".htm", ".markdown"}
PAGED = {".pdf", ".docx", ".pptx"}
MAX_BYTES = 50 * 1024 * 1024
KEPT, KEPT_FOR = 16, 600
_extracting = threading.Lock()
_kept = OrderedDict()   # link -> (when, kind, pages)


def suffix_of(link, content_type):
    """The file suffix NeMo Retriever reads a document by: from its content type, else from its link's path."""
    kind = (content_type or "").split(";")[0].strip().lower()
    if kind in TYPES:
        return TYPES[kind]
    suffix = PurePosixPath(urlparse(link).path).suffix.lower()
    if suffix in SUFFIXES:
        return {".htm": ".html", ".markdown": ".md"}.get(suffix, suffix)
    if kind.startswith("text/"):
        return ".txt"
    return None


def extract(files, tokenizer=None):
    """`{path: [(page, text), ...]}` and `{path: error}` for local `files`, through NeMo Retriever, text only."""
    from nemo_retriever import create_ingestor
    from nemo_retriever.common.params.models import ExtractParams, HtmlChunkParams, TextChunkParams

    params = ExtractParams(extract_text=True, extract_images=False, extract_tables=False, extract_charts=False,
                           extract_infographics=False, extract_page_as_image=False, use_page_elements=False,
                           method="pdfium")
    chunks = {"overlap_tokens": 0, **({"tokenizer_model_id": tokenizer} if tokenizer else {})}
    with _extracting:
        rows, failed = (create_ingestor(run_mode="inprocess").files([str(f) for f in files])
                        .extract(params, text_params=TextChunkParams(**chunks),
                                 html_params=HtmlChunkParams(**chunks))
                        .ingest(return_failures=True))
    pages = {}
    for _, row in rows.iterrows():
        text = str(row.get("text") or "").strip()
        if text:
            pages.setdefault(str(row["path"]), []).append((int(row["page_number"]), text))
    errors = {str(path): str(error) for path, error in failed}
    return {path: sorted(found) for path, found in pages.items()}, errors


async def fetch(client, link, limit):
    async with client.stream("GET", link) as response:
        response.raise_for_status()
        data, size = [], 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > limit:
                raise ValueError(f"it is larger than {limit} bytes")
            data.append(chunk)
        return b"".join(data), response.headers.get("content-type", "")


def render(link, kind, pages, first_page, max_chars):
    label = "Page" if kind in PAGED else "Part"
    out, used = [f"## {link}", f"{len(pages)} {label.lower()}s"], 0
    for number, text in pages:
        if number < first_page:
            continue
        if used and used + len(text) > max_chars:
            out.append(f"(cut here: ask for first_page={number} to read on)")
            break
        if len(text) > max_chars:
            text = text[:max_chars] + f"\n(cut at {max_chars} characters)"
        out += [f"### {label} {number}", text]
        used += len(text)
    if not used:
        out.append(f"(nothing from {label.lower()} {first_page} on)")
    return "\n\n".join(out)


def _remembered(link):
    found = _kept.get(link)
    if found is None or time.monotonic() - found[0] > KEPT_FOR:
        _kept.pop(link, None)
        return None
    return found[1], found[2]


def _remember(link, kind, pages):
    _kept[link] = (time.monotonic(), kind, pages)
    _kept.move_to_end(link)
    while len(_kept) > KEPT:
        _kept.popitem(last=False)


async def read(links, *, first_page=1, max_chars=20_000, env=None, transport=None):
    """The documents at `links`, as the tool returns them."""
    import httpx

    env = os.environ if env is None else env
    limit = int(env.get("HARNESS_DOCUMENTS_MAX_BYTES") or MAX_BYTES)
    tokenizer = env.get("HARNESS_RETRIEVER_TOKENIZER") or None
    answers, wanted = {}, {}
    for link in dict.fromkeys(links):
        if urlparse(link).scheme not in ("http", "https"):
            answers[link] = f"## {link}\n\nNot read: give an http or https link."
        elif (found := _remembered(link)) is not None:
            answers[link] = render(link, *found, first_page, max_chars)
        else:
            wanted[link] = None
    if wanted:
        with tempfile.TemporaryDirectory(prefix="read-documents-") as scratch:
            scratch, files = Path(scratch).resolve(), {}
            async with httpx.AsyncClient(follow_redirects=True, timeout=60, transport=transport,
                                         headers={"User-Agent": "agent-harness read_documents"}) as client:
                fetched = await asyncio.gather(*(fetch(client, link, limit) for link in wanted),
                                               return_exceptions=True)
            for i, (link, got) in enumerate(zip(wanted, fetched)):
                if isinstance(got, BaseException):
                    answers[link] = f"## {link}\n\nNot read: {type(got).__name__}: {got}"
                    continue
                data, content_type = got
                suffix = suffix_of(link, content_type)
                if suffix is None:
                    answers[link] = f"## {link}\n\nNot read: {content_type or 'an unknown type'} isn't a document type"
                    continue
                path = scratch / f"{i}{suffix}"
                path.write_bytes(data)
                files[str(path)] = (link, suffix)
            if files:
                try:
                    pages, errors = await asyncio.to_thread(extract, list(files), tokenizer)
                except ImportError:
                    pages, errors = {}, dict.fromkeys(files, "NeMo Retriever isn't installed (agent-harness[retriever])")
                except Exception as error:  # the batch failed as a whole: each document says why
                    pages, errors = {}, dict.fromkeys(files, f"{type(error).__name__}: {error}")
                for path, (link, suffix) in files.items():
                    if pages.get(path):
                        _remember(link, suffix, pages[path])
                        answers[link] = render(link, suffix, pages[path], first_page, max_chars)
                    else:
                        why = errors.get(path) or "it has no text to extract (a scan or an image needs general-omni)"
                        answers[link] = f"## {link}\n\nNot read: {why}"
    return "\n\n".join(answers[link] for link in dict.fromkeys(links))


def document_tools(env=None, *, transport=None):
    """`read_documents`. `env`: where it reads its settings (the process's environment by default); `transport`:
    httpx's, for tests."""

    @tool
    async def read_documents(links: list[str], first_page: int = 1, max_chars: int = 20_000) -> str:
        """Read the text of documents at links: PDFs, Word and PowerPoint files, web pages, text, Markdown and JSON.
        Each comes back page by page (a slide is a page; a web page or a text file comes in parts), from first_page on, up to max_chars characters per document,
        with a note saying where to read on. Use it for long pages and documents rather than the browser; a scan or
        a picture has no text to read.

        Args:
            links: http or https links, several at once.
            first_page: the page (or part) to start from, to read on through a long document.
            max_chars: how much of each document to return.
        """
        return await read(links, first_page=max(1, first_page), max_chars=max(1000, max_chars), env=env,
                          transport=transport)

    read_documents.metadata = {"harness": {"effect": "read", "egress": ["*"]}}
    return (read_documents,)
