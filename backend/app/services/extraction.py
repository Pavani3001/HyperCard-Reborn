"""Text extraction and chunking. Never invents text: what comes out is what is in the file."""
import re
from dataclasses import dataclass
from pathlib import Path

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".txt": "txt", ".md": "md", ".markdown": "md"}
MIN_TEXT_CHARS = 40


class ExtractionError(Exception):
    """Raised with a user-readable message."""


@dataclass
class Page:
    number: int | None  # None for formats without pages
    text: str


@dataclass
class Chunk:
    idx: int
    page: int | None
    text: str


def file_type_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise ExtractionError(f"Unsupported file type '{ext or 'none'}'. Allowed types: {allowed}.")
    return ALLOWED_EXTENSIONS[ext]


def sniff_ok(file_type: str, head: bytes) -> bool:
    if file_type == "pdf":
        return head.startswith(b"%PDF")
    return b"\x00" not in head[:2048]  # text files must not look binary


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate line wraps
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pages(path: Path, file_type: str) -> list[Page]:
    if file_type == "pdf":
        import pymupdf

        try:
            doc = pymupdf.open(path)
        except Exception as exc:  # corrupted / encrypted files
            raise ExtractionError(f"The PDF could not be opened ({type(exc).__name__}). It may be corrupted.") from exc
        with doc:
            if doc.needs_pass:
                raise ExtractionError("The PDF is password protected. Remove the password and upload it again.")
            pages = [Page(i + 1, _clean(p.get_text("text"))) for i, p in enumerate(doc)]
        total = sum(len(p.text) for p in pages)
        if total < MIN_TEXT_CHARS:
            raise ExtractionError(
                "No extractable text found. This looks like a scanned (image-only) PDF. "
                "OCR is not enabled in this build; upload a text-based PDF or a TXT/Markdown version."
            )
        return [p for p in pages if p.text]
    text = _clean(_decode(path.read_bytes()))
    if len(text) < MIN_TEXT_CHARS:
        raise ExtractionError("The document is empty or contains too little text to analyse.")
    return [Page(None, text)]


def chunk_pages(pages: list[Page], target: int = 900) -> list[Chunk]:
    """Split on paragraph boundaries into chunks of roughly `target` characters, keeping page numbers."""
    chunks: list[Chunk] = []
    for page in pages:
        paras = [p.strip() for p in re.split(r"\n\s*\n", page.text) if p.strip()]
        if len(paras) <= 1 and len(page.text) > target * 1.5:  # PDFs often use single newlines
            paras = [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z])", page.text) if p.strip()]
        buf = ""
        for para in paras:
            if buf and len(buf) + len(para) + 1 > target:
                chunks.append(Chunk(len(chunks), page.number, buf))
                buf = ""
            while len(para) > target * 2:  # hard split for pathological paragraphs
                cut = para.rfind(" ", 0, target)
                cut = cut if cut > 0 else target
                chunks.append(Chunk(len(chunks), page.number, para[:cut].strip()))
                para = para[cut:].strip()
            buf = f"{buf}\n{para}".strip() if buf else para
        if buf:
            chunks.append(Chunk(len(chunks), page.number, buf))
    return chunks
