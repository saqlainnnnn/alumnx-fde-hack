"""Turns a PDF or DOCX into plain text. Runs as its own process, because uploaded files can't be
trusted: a broken or hostile one can only stop this process, not the server."""

import io
import resource
import sys

import pypdfium2
from docx import Document
from docx.oxml.ns import qn

MAX_MEMORY_BYTES = 400 * 1024 * 1024
MAX_CPU_SECONDS = 10
MAX_PAGES = 15
MAX_CHARACTERS = 30_000


def read_pdf(data: bytes) -> str:
    document = pypdfium2.PdfDocument(data)
    page_count = min(len(document), MAX_PAGES)
    pages = [document[number].get_textpage().get_text_range() for number in range(page_count)]
    return "\n".join(pages)


def read_docx(data: bytes) -> str:
    """Goes through the whole body, so text in tables and text boxes is included."""
    body = Document(io.BytesIO(data)).element.body
    # Word stores text boxes twice. This is the copy for old versions.
    old_copies = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
    for copy in list(body.iter(old_copies)):
        copy.getparent().remove(copy)
    parts = []
    for element in body.iter(qn("w:p"), qn("w:t"), qn("w:tab"), qn("w:br")):
        if element.tag == qn("w:t"):
            parts.append(element.text or "")
        elif element.tag == qn("w:tab"):
            parts.append(" ")
        else:
            parts.append("\n")
    return "".join(parts)


READERS = {"pdf": read_pdf, "docx": read_docx}


def main() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY_BYTES, MAX_MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_CPU_SECONDS, MAX_CPU_SECONDS))
    text = READERS[sys.argv[1]](sys.stdin.buffer.read())
    # Postgres can't store null characters.
    text = text.replace("\x00", "").strip()[:MAX_CHARACTERS]
    sys.stdout.buffer.write(text.encode("utf-8", errors="ignore"))


if __name__ == "__main__":
    main()
