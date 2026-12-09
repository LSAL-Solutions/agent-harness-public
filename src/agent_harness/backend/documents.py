"""Documents as text, for `VectorBackend` to index: what a file attached to a message, or loaded into a library,
says.

`text_of(mime_type, data)` reads a text file (`text/*`, JSON, XML, YAML) as UTF-8 and a PDF's text layer with
`pypdf`. A file with no text to read (a scanned PDF, an image, a spreadsheet) gives None: it is kept as it came, not
searchable. `pieces(text, limit)` cuts text into files of at most `limit` bytes, after a blank line where it can,
so a long document stays within `HarnessBackend`'s file limit.
"""

import io
import re

TEXT_TYPES = ("text/", "application/json", "application/xml", "application/yaml", "application/x-yaml")
PDF = "application/pdf"
UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def is_text(mime_type):
    return (mime_type or "").split(";")[0].strip().lower().startswith(TEXT_TYPES)


def text_of(mime_type, data):
    """The text `data` holds, or None when it has none to read."""
    mime = (mime_type or "").split(";")[0].strip().lower()
    if is_text(mime):
        return data.decode("utf-8", errors="replace")
    if mime != PDF:
        return None
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        text = "\n\n".join((page.extract_text() or "").strip() for page in PdfReader(io.BytesIO(data)).pages)
    except (PyPdfError, OSError, ValueError, KeyError):  # a broken file has no text to read
        return None
    return text.strip() or None


def file_name(name, fallback):
    """`name` as one safe file name (its last path part, other characters as dashes), or `fallback`."""
    last = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return UNSAFE.sub("-", last).strip("-.") or fallback


def pieces(text, limit):
    """`text` in pieces of at most `limit` bytes: cut after the last blank line that fits, else the last line
    break, else between characters."""
    data, out = text.encode(), []
    while len(data) > limit:
        blank, line = data.rfind(b"\n\n", 0, limit - 1), data.rfind(b"\n", 0, limit)
        cut = blank + 2 if blank >= 0 else line + 1 if line >= 0 else limit
        while data[cut] & 0xC0 == 0x80:  # inside a character: back to its first byte
            cut -= 1
        if cut == 0:
            raise ValueError(f"a piece of {limit} bytes can't hold one character")
        out.append(data[:cut].decode())
        data = data[cut:]
    out.append(data.decode())
    return out


def part_names(name, count):
    """`name` for a document kept in `count` files: itself, or `report.part-01.txt`, `report.part-02.txt`, ..."""
    if count == 1:
        return [name]
    stem, dot, ext = name.rpartition(".")
    stem, ext = (stem, f".{ext}") if dot and stem else (name, "")
    return [f"{stem}.part-{n:02}{ext}" for n in range(1, count + 1)]
