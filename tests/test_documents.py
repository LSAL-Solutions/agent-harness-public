"""`read_documents` (`harness.documents`): documents at links come back as text, page by page, through NeMo
Retriever in this process; a link that can't be read says why, and a long document is read on from where it was cut.
The links are served by httpx's mock transport, and web pages are chunked with a small local tokenizer."""

import asyncio
import shutil
import subprocess

import httpx
import pytest

from agent_harness.agents import Build, Documents
from agent_harness.context import FLEET
from agent_harness.tools import documents
from agent_harness.tools.documents import document_tools, suffix_of

OMNI = "nemotron-3-nano-omni"


def tiny_pdf(pages):
    """A PDF with one line of Helvetica text on each page."""
    fonts = 3 + 2 * len(pages)
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
                   b" ".join(b"%d 0 R" % (3 + 2 * i) for i in range(len(pages))), len(pages))]
    for i, text in enumerate(pages):
        stream = b"BT /F1 18 Tf 72 720 Td (%s) Tj ET" % text.encode()
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 %d 0 R >> >> >>" % (4 + 2 * i, fonts))
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


SITE = {
    "/paper.pdf": ("application/pdf", tiny_pdf(["Hooks decide retention.", "Captions lift completion."])),
    "/guide.html": ("text/html; charset=utf-8",
                    b"<html><body><h1>Short-form hooks</h1><p>A hook in the first 1.5 seconds decides whether "
                    b"a viewer stays.</p></body></html>"),
    "/notes": ("text/plain", b"Plain notes about pacing and cuts."),
    "/logo.png": ("image/png", b"\x89PNG\r\n\x1a\n not text"),
}


@pytest.fixture(autouse=True)
def forget():
    documents._kept.clear()
    yield
    documents._kept.clear()


@pytest.fixture
def site():
    fetched = []

    def serve(request):
        fetched.append(request.url.path)
        if request.url.path not in SITE:
            return httpx.Response(404)
        kind, body = SITE[request.url.path]
        return httpx.Response(200, headers={"content-type": kind}, content=body)

    return httpx.MockTransport(serve), fetched


@pytest.fixture
def tokenizer(tmp_path):
    """A small byte-level tokenizer, for chunking web pages and text without Hugging Face."""
    tokenizers = pytest.importorskip("tokenizers")
    trained = tokenizers.ByteLevelBPETokenizer()
    trained.train_from_iterator(["short-form hooks decide retention, pacing and cuts"] * 5, vocab_size=300,
                                min_frequency=1)
    trained.save(str(tmp_path / "tokenizer.json"))
    return {"HARNESS_RETRIEVER_TOKENIZER": str(tmp_path)}


def reading(env, transport, links, **kwargs):
    [tool] = document_tools(env, transport=transport)
    return asyncio.run(tool.ainvoke({"links": links, **kwargs}))


def test_each_document_comes_back_page_by_page_and_each_failure_says_why(site, tokenizer):
    pytest.importorskip("nemo_retriever")
    transport, fetched = site
    text = reading(tokenizer, transport, ["https://docs.example.test/paper.pdf", "https://docs.example.test/guide.html",
                                          "https://docs.example.test/notes", "https://docs.example.test/missing.pdf",
                                          "https://docs.example.test/logo.png", "ftp://docs.example.test/paper.pdf"])
    parts = {chunk.split("\n", 1)[0]: chunk for chunk in ("\n" + text).split("\n## ")[1:]}
    pdf = parts["https://docs.example.test/paper.pdf"]
    assert "2 pages" in pdf and "### Page 1\n\nHooks decide retention." in pdf
    assert "### Page 2\n\nCaptions lift completion." in pdf
    page = parts["https://docs.example.test/guide.html"]
    assert "### Part 1" in page and "Short-form hooks" in page and "first 1.5 seconds" in page
    assert "Plain notes about pacing and cuts." in parts["https://docs.example.test/notes"]
    assert "Not read: HTTPStatusError" in parts["https://docs.example.test/missing.pdf"]
    assert "image/png isn't a document type" in parts["https://docs.example.test/logo.png"]
    assert "give an http or https link" in parts["ftp://docs.example.test/paper.pdf"]
    assert sorted(fetched) == ["/guide.html", "/logo.png", "/missing.pdf", "/notes", "/paper.pdf"]


def test_a_long_document_is_read_on_from_where_it_was_cut_without_fetching_it_again(site, tokenizer):
    pytest.importorskip("nemo_retriever")
    transport, fetched = site
    link = "https://docs.example.test/paper.pdf"
    first = reading(tokenizer, transport, [link], max_chars=1000)
    assert "### Page 1" in first and "### Page 2" in first        # both fit
    cut = reading(tokenizer, transport, [link], max_chars=1000, first_page=2)
    assert "### Page 1" not in cut and "Captions lift completion." in cut
    assert reading(tokenizer, transport, [link], first_page=9).endswith("(nothing from page 9 on)")
    assert fetched == ["/paper.pdf"]                              # kept for the reads that followed
    pages = [(1, "a" * 1500), (2, "b" * 10)]
    assert "(cut here: ask for first_page=2 to read on)" in documents.render(link, ".pdf", pages, 1, 1500)


def test_a_document_that_fails_to_extract_says_so(site, monkeypatch):
    transport, _ = site

    def missing(files, tokenizer=None):
        raise ImportError("No module named 'nemo_retriever'")

    monkeypatch.setattr(documents, "extract", missing)
    text = reading({}, transport, ["https://docs.example.test/paper.pdf"])
    assert "Not read: NeMo Retriever isn't installed (agent-harness[retriever])" in text

    def broken(files, tokenizer=None):
        raise RuntimeError("the tokenizer isn't cached")

    monkeypatch.setattr(documents, "extract", broken)
    assert "Not read: RuntimeError: the tokenizer isn't cached" in reading({}, transport,
                                                                            ["https://docs.example.test/notes"])


def test_a_documents_type_comes_from_its_content_type_else_its_link():
    assert suffix_of("https://x.test/a", "application/pdf; qs=1") == ".pdf"
    assert suffix_of("https://x.test/a.htm", "application/octet-stream") == ".html"
    assert suffix_of("https://x.test/readme.markdown", "") == ".md"
    assert suffix_of("https://x.test/a", "text/csv") == ".txt"
    assert suffix_of("https://x.test/a.zip", "application/zip") is None


def test_the_documents_capability_claims_its_ref():
    from test_agents import researcher
    part = Documents().contribute(Build(researcher(tools=("harness.documents",)), FLEET[OMNI], None))
    [tool] = part.tools
    assert part.claims == frozenset({"harness.documents"}) and tool.name == "read_documents"
    assert tool.metadata == {"harness": {"effect": "read", "egress": ["*"]}}
    assert Documents().contribute(Build(researcher(), FLEET[OMNI], None)).tools == ()


DECK = """<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" office:version="1.3"
 office:mimetype="application/vnd.oasis.opendocument.presentation"><office:body><office:presentation>
 <draw:page draw:name="one"><draw:frame svg:width="20cm" svg:height="5cm" svg:x="2cm" svg:y="2cm"><draw:text-box>
  <text:p>Slide one: hooks decide retention.</text:p></draw:text-box></draw:frame></draw:page>
 <draw:page draw:name="two"><draw:frame svg:width="20cm" svg:height="5cm" svg:x="2cm" svg:y="2cm"><draw:text-box>
  <text:p>Slide two: captions lift completion.</text:p></draw:text-box></draw:frame></draw:page>
</office:presentation></office:body></office:document>
"""


@pytest.fixture
def office(tmp_path, monkeypatch):
    """A Word file and a two-slide PowerPoint deck, made with LibreOffice, which NeMo Retriever then reads them with."""
    pytest.importorskip("nemo_retriever")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))    # LibreOffice's profile, as the server's HOME=/tmp
    (tmp_path / "brief.txt").write_text("Short-form hooks\n\nA hook in the first second decides retention.\n")
    (tmp_path / "deck.fodp").write_text(DECK)
    if shutil.which("libreoffice") and shutil.which("soffice"):
        for source, kind in (("brief.txt", "docx"), ("deck.fodp", "pptx")):
            subprocess.run(["soffice", "--headless", "--convert-to", kind, "--outdir", str(tmp_path),
                            str(tmp_path / source)], capture_output=True, timeout=180, check=False)
    made = {name: (tmp_path / name).read_bytes() for name in ("brief.docx", "deck.pptx") if (tmp_path / name).is_file()}
    if len(made) < 2:
        pytest.skip("LibreOffice's Writer and Impress aren't installed here (the platform image has them)")
    return made


def test_word_and_powerpoint_files_come_back_page_by_page(office):
    kinds = {"/brief.docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             "/deck.pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, headers={"content-type": kinds[request.url.path]}, content=office[request.url.path[1:]]))
    text = reading({}, transport, ["https://docs.example.test/brief.docx", "https://docs.example.test/deck.pptx"])
    parts = {chunk.split("\n", 1)[0]: chunk for chunk in ("\n" + text).split("\n## ")[1:]}
    brief, deck = parts["https://docs.example.test/brief.docx"], parts["https://docs.example.test/deck.pptx"]
    assert "### Page 1" in brief and "A hook in the first second decides retention." in brief
    assert "2 pages" in deck and "### Page 1\n\nSlide one: hooks decide retention." in deck
    assert "### Page 2\n\nSlide two: captions lift completion." in deck

