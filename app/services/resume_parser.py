import io
import zipfile

import pymupdf
from docx import Document
from docx.table import Table

import re

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_PAGES = 10
MAX_DOCX_UNZIPPED = 20 * 1024 * 1024
MIN_CHARS = 100
MAX_CHARS = 30_000


class ResumeError(Exception):
    """A problem we can safely explain to the user."""


def _read_pdf(data: bytes) -> str:
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ResumeError("This PDF is password-protected.")
        if pdf.page_count > MAX_PAGES:
            raise ResumeError(f"Please send at most {MAX_PAGES} pages.")
        return "\n".join(page.get_text() for page in pdf)


def _read_docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_DOCX_UNZIPPED:
            raise ResumeError("This DOCX is too large when unpacked.")

    lines = []
    for block in Document(io.BytesIO(data)).iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = []
                for cell in row.cells:
                    text = cell.text.strip()
                    if text and text not in cells:
                        cells.append(text)
                lines.append(" | ".join(cells))
        else:
            lines.append(block.text)
    return "\n".join(lines)


def clean_text(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

def validate_text(text: str) -> str:
    text = clean_text(text)
    if len(text) < MIN_CHARS:
        raise ResumeError("I found very little text. Is it a scan or incomplete?")
    if len(text) > MAX_CHARS:
        raise ResumeError("That is too long for a resume.")
    return text


def extract_resume_text(data: bytes, filename: str) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        reader = _read_pdf
    elif name.endswith(".docx"):
        reader = _read_docx
    else:
        raise ResumeError("Please send a PDF or DOCX file.")

    try:
        text = reader(data)
    except ResumeError:
        raise
    except Exception as error:
        raise ResumeError("I couldn't read that file. It may be damaged.") from error
    return validate_text(text)