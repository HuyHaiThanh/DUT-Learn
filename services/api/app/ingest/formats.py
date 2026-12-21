"""RV87: which upload formats exist, how they are checked, and how each becomes a Document.

Office files (PowerPoint/Word/OpenDocument) are converted to PDF by LibreOffice in the
ingest worker; the PDF then replaces the upload as the version's file, so the reader,
citations, highlights and backups only ever see PDF or text. Source code and Jupyter
notebooks are stored as uploaded and read as Markdown with fenced code.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ingest.extract import Document, extract_pdf, extract_text

OFFICE = frozenset({"pptx", "ppt", "docx", "doc", "odp", "odt"})
# Extension → fence language. Plain text formats are read as they are.
CODE = {
    "c": "c",
    "h": "c",
    "cpp": "cpp",
    "cc": "cpp",
    "cxx": "cpp",
    "hpp": "cpp",
    "java": "java",
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    "cs": "csharp",
    "sql": "sql",
    "go": "go",
    "kt": "kotlin",
    "php": "php",
}
TEXT = frozenset({"txt", "md"})
NOTEBOOK = frozenset({"ipynb"})
EXTENSIONS = frozenset({"pdf"} | OFFICE | TEXT | NOTEBOOK | CODE.keys())

_ZIP = b"PK\x03\x04"  # OOXML and OpenDocument are zip packages
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .ppt/.doc
_FENCE = re.compile(r"^([ \t]*)```", re.MULTILINE)


class ConvertSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DUT_", env_file=".env", extra="ignore")
    soffice_path: str | None = None
    office_timeout_s: int = 180


class OfficeConversionError(Exception):
    """The Office file could not be converted (no LibreOffice, timeout, or a broken file)."""


SourceFormat = Literal["pdf", "slides", "document", "code", "notebook", "text", "markdown"]


def source_format(filename: str | None) -> SourceFormat | None:
    """RV88: the uploaded file's own type, shown instead of the reader's PDF/text kind."""
    if not filename or "." not in filename:
        return None
    extension = filename.rsplit(".", 1)[1].lower()
    if extension in {"pptx", "ppt", "odp"}:
        return "slides"
    if extension in {"docx", "doc", "odt"}:
        return "document"
    if extension in CODE:
        return "code"
    if extension in NOTEBOOK:
        return "notebook"
    if extension == "md":
        return "markdown"
    if extension == "txt":
        return "text"
    return "pdf" if extension == "pdf" else None


def material_kind(extension: str) -> Literal["pdf", "text"]:
    """How the reader shows a material: rendered pages (PDF, Office) or text pages."""
    return "pdf" if extension == "pdf" or extension in OFFICE else "text"


def check_upload(extension: str, data: bytes) -> str | None:
    """Return a Vietnamese reason the bytes are not a valid file of this type, or None."""
    if extension == "pdf":
        return None if data.startswith(b"%PDF-") else "Tệp PDF không hợp lệ."
    if extension in OFFICE:
        magic = _OLE if extension in {"ppt", "doc"} else _ZIP
        return None if data.startswith(magic) else "Tệp PowerPoint/Word không hợp lệ."
    try:
        text = data.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        return "Tệp văn bản phải có mã hóa UTF-8."
    if extension in NOTEBOOK:
        try:
            notebook_markdown(text)
        except (ValueError, TypeError, KeyError, AttributeError):
            return "Tệp notebook không hợp lệ."
    return None


def _guard_fences(code: str) -> str:
    # A line opening with ``` would close the wrapper fence; escape it visibly.
    return _FENCE.sub(r"\1\\```", code)


def code_markdown(code: str, language: str) -> str:
    return f"```{language}\n{_guard_fences(code.rstrip())}\n```\n"


def notebook_markdown(text: str) -> str:
    notebook = json.loads(text)
    cells = notebook["cells"]
    if not isinstance(cells, list):
        raise TypeError("cells")
    language = (
        notebook.get("metadata", {}).get("kernelspec", {}).get("language")
        or notebook.get("metadata", {}).get("language_info", {}).get("name")
        or "python"
    )
    parts: list[str] = []
    for cell in cells:
        source = cell.get("source", "")
        body = "".join(source) if isinstance(source, list) else str(source)
        if not body.strip():
            continue
        # Outputs are left out: they can be large, binary, or stale.
        if cell.get("cell_type") == "code":
            parts.append(code_markdown(body, str(language)))
        else:
            parts.append(body.rstrip() + "\n")
    return "\n".join(parts)


def extract_document(data: bytes, extension: str) -> Document:
    """The canonical Document of a stored version file (never an Office file)."""
    if extension == "pdf":
        return extract_pdf(data)
    if extension in TEXT:
        return extract_text(data)
    text = data.decode("utf-8-sig")
    if extension in NOTEBOOK:
        return extract_text(notebook_markdown(text).encode())
    if extension in CODE:
        return extract_text(code_markdown(text, CODE[extension]).encode())
    raise ValueError(f"Định dạng {extension} phải được chuyển sang PDF trước.")


def soffice_path() -> str | None:
    configured = ConvertSettings().soffice_path
    if configured:
        return configured if Path(configured).is_file() or shutil.which(configured) else None
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles"), "D:/Program Files"):
        candidate = Path(base or "") / "LibreOffice/program/soffice.exe"
        if base and candidate.is_file():
            return str(candidate)
    return None


# The uploaded file is untrusted input to LibreOffice: it gets no secrets from our
# environment (DUT_* holds the database URL and keys), only what it needs to start.
_PASSTHROUGH_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "PROGRAMFILES", "LANG", "LC_ALL")


def _run_isolated(argv: list[str], work: Path, timeout: int) -> None:
    env = {key: os.environ[key] for key in os.environ if key.upper() in _PASSTHROUGH_ENV}
    env.update(HOME=str(work), TMP=str(work), TEMP=str(work), TMPDIR=str(work))
    # Own process group, so a timeout can kill soffice.bin together with its launcher.
    if sys.platform == "win32":
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell, file name chosen by us
            argv,
            env=env,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    else:
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell, file name chosen by us
            argv,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        # soffice starts soffice.bin as a child; killing only the launcher leaves it running
        # (and, on Windows, holding the temporary directory open).
        if sys.platform == "win32":
            subprocess.run(  # noqa: S603, S607 - fixed argv
                ["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        raise
    if code != 0:
        raise subprocess.CalledProcessError(code, argv[0])


# LibreOffice is heavy; convert one file at a time per process.
_CONVERT_LOCK = threading.Lock()


def convert_office(data: bytes, extension: str) -> bytes:
    """Convert an Office file to PDF with headless LibreOffice, in a private profile."""
    soffice = soffice_path()
    if soffice is None:
        raise OfficeConversionError("LibreOffice is not installed")
    settings = ConvertSettings()
    with (
        _CONVERT_LOCK,
        tempfile.TemporaryDirectory(prefix="dut-office-", ignore_cleanup_errors=True) as work,
    ):
        root = Path(work)
        source = root / f"input.{extension}"
        source.write_bytes(data)
        profile = (root / "profile").as_uri()
        argv = [
            soffice,
            f"-env:UserInstallation={profile}",
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--convert-to",
            "pdf",
            "--outdir",
            str(root),
            str(source),
        ]
        try:
            _run_isolated(argv, root, settings.office_timeout_s)
        except (OSError, subprocess.SubprocessError) as error:
            raise OfficeConversionError(type(error).__name__) from None
        output = root / "input.pdf"
        if not output.is_file():
            raise OfficeConversionError("no output")
        pdf = output.read_bytes()
    if not pdf.startswith(b"%PDF-"):
        raise OfficeConversionError("not a PDF")
    return pdf
