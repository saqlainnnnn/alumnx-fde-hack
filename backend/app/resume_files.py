"""Checks an uploaded resume file and gets its text."""

import asyncio
import io
import sys
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import HTTPException, Request

from app.config import settings

FileType = Literal["pdf", "docx"]

EXTRACTOR = Path(__file__).parent / "extract_text.py"
EXTRACT_TIMEOUT_SECONDS = 20
# A scanned resume has no text, or only a stray word or two.
FEWEST_CHARACTERS = 100

WRONG_TYPE = (
    "I can only read PDF and DOCX files. If your resume is in another format, save it as a PDF "
    "and try again."
)
TOO_LARGE = "That file is too large. The limit is {limit} MB."


class UnreadableFileError(Exception):
    """The file is broken, locked with a password, or has no text."""


async def read_upload(request: Request) -> bytes:
    """Stops as soon as the limit is passed, so a huge file never fills the memory."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > settings.max_resume_bytes:
            limit = settings.max_resume_bytes // 1_000_000
            raise HTTPException(413, TOO_LARGE.format(limit=limit))
    return bytes(data)


def find_type(data: bytes) -> FileType:
    """Looks inside the file, because a name or a browser's label can be wrong."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if "word/document.xml" in archive.namelist():
                return "docx"
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        pass
    raise HTTPException(415, WRONG_TYPE)


async def extract_text(data: bytes, file_type: FileType) -> str:
    # The process gets no environment variables, so it never holds our keys.
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        str(EXTRACTOR),
        file_type,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={},
    )
    try:
        async with asyncio.timeout(EXTRACT_TIMEOUT_SECONDS):
            output, _ = await process.communicate(data)
    except TimeoutError:
        raise UnreadableFileError from None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    text = output.decode()
    if process.returncode != 0 or len(text) < FEWEST_CHARACTERS:
        raise UnreadableFileError
    return text
