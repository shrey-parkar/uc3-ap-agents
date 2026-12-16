"""The intake gate: decides, per file, whether it may enter the system.

Pure functions (no Azure, no database) so they are easy to test. Reason codes are a contract with
the web app, intake.files.reject_reason and the generated test data (data/generated/manifest.csv):

  junk                 system file (Thumbs.db, .DS_Store …): ignored
  empty_or_too_small   0 bytes or smaller than min_file_bytes
  too_large            bigger than max_file_mb, or an image over max_image_megapixels
  unsupported_type     not a PDF / JPEG / PNG / TIFF / HEIC (e.g. Word, Excel, zip)
  type_mismatch        named like a supported type but the content is something else
  damaged              cannot be opened
  password_protected   PDF that needs a password to open
  active_content       PDF with JavaScript, launch actions or embedded files
  page_count           PDF with more than max_pdf_pages pages
  blank                PDF with no text and no images
  resolution           image narrower or shorter than min_image_width_px
  upload_limit         the upload already has max_upload_files files or max_upload_mb_total MB
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
import unicodedata
from dataclasses import dataclass

REASONS = {
    "junk": "System file, ignored",
    "empty_or_too_small": "The file is empty or too small to be a document",
    "too_large": "The file is too large",
    "unsupported_type": "Only PDF, JPG, PNG, TIFF and HEIC (iPhone) files are accepted",
    "type_mismatch": "The file's name says one type but its content is something else",
    "damaged": "The file is damaged and cannot be opened",
    "password_protected": "The PDF is password-protected: upload it without the password",
    "active_content": "The PDF contains scripts or embedded files and was blocked for safety",
    "page_count": "The PDF has too many pages: split it and upload the parts",
    "blank": "The PDF has no text and no images",
    "resolution": "The image is too small to read: take a clearer photo",
    "upload_limit": "This upload already has the maximum number or size of files",
}

SYSTEM_FILES = {"thumbs.db", ".ds_store", "desktop.ini", "ehthumbs.db", "icon\r"}
SUPPORTED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".heif"}
logging.getLogger("pypdf").setLevel(logging.ERROR)  # damaged PDFs are expected here; no log noise

HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
MIME = {"pdf": "application/pdf", "jpeg": "image/jpeg", "png": "image/png", "tiff": "image/tiff",
        "heic": "image/heic"}
EXT = {"pdf": ".pdf", "jpeg": ".jpg", "png": ".png", "tiff": ".tif", "heic": ".heic"}


@dataclass(frozen=True)
class Limits:
    max_file_bytes: int = 10 * 1024 * 1024
    min_file_bytes: int = 2048
    max_pdf_pages: int = 30
    min_image_px: int = 500
    max_image_megapixels: int = 50

    @classmethod
    def from_settings(cls, s: dict[str, str]) -> "Limits":
        def num(key: str, default: int) -> int:
            try:
                return int(float(s.get(key, default)))
            except (TypeError, ValueError):
                return default
        return cls(
            max_file_bytes=num("max_file_mb", 10) * 1024 * 1024,
            min_file_bytes=num("min_file_bytes", 2048),
            max_pdf_pages=num("max_pdf_pages", 30),
            min_image_px=num("min_image_width_px", 500),
            max_image_megapixels=num("max_image_megapixels", 50),
        )


@dataclass(frozen=True)
class GateResult:
    ok: bool
    reason: str | None = None       # one of REASONS when not ok
    kind: str | None = None         # pdf | jpeg | png | tiff | heic (what the content really is)
    page_count: int | None = None
    content: bytes = b""            # what to store: the original, or a JPEG for HEIC photos
    stored_kind: str | None = None  # kind of `content`
    converted_from: str | None = None

    @property
    def mime(self) -> str | None:
        return MIME.get(self.stored_kind or "")

    @property
    def extension(self) -> str | None:
        return EXT.get(self.stored_kind or "")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_name(name: str) -> str:
    """Keep only the last path part, drop control characters, cap the length. Metadata only."""
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFC", name)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip()
    if len(name) > 200:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:190] + dot + ext[:9]) if dot and len(ext) < 10 else name[:200]
    return name or "unnamed"


def is_system_file(name: str) -> bool:
    lower = name.lower()
    return lower in SYSTEM_FILES or lower.startswith("._") or lower.startswith("~$")


def sniff(data: bytes) -> str | None:
    """What the content is, by its first bytes (never by the file name)."""
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if data[4:8] == b"ftyp" and data[8:12] in HEIC_BRANDS:
        return "heic"
    return None


def _extension(name: str) -> str:
    m = re.search(r"(\.[A-Za-z0-9]{1,5})$", name)
    return m.group(1).lower() if m else ""


# ---------------------------------------------------------------- PDF

_ACTIVE_KEYS = ("/JavaScript", "/JS", "/Launch", "/EmbeddedFile", "/EmbeddedFiles", "/RichMedia", "/XFA")


def _has_active_content(reader) -> bool:
    """Look for scripts, launch actions and attachments in the catalog and on each page."""
    def walk(obj, depth=0, seen=None):
        from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

        seen = seen if seen is not None else set()
        if depth > 12:
            return False
        if isinstance(obj, IndirectObject):
            key = (obj.idnum, obj.generation)
            if key in seen:
                return False
            seen.add(key)
            obj = obj.get_object()
        if isinstance(obj, DictionaryObject):
            for k, v in obj.items():
                if k in _ACTIVE_KEYS:
                    return True
                if k in ("/OpenAction", "/AA", "/Names", "/A", "/Annots", "/AcroForm") and walk(v, depth + 1, seen):
                    return True
        elif isinstance(obj, ArrayObject):
            return any(walk(v, depth + 1, seen) for v in obj)
        return False

    root = reader.trailer["/Root"]
    if walk(root):
        return True
    return any(walk(page, 0) for page in reader.pages)


def _page_has_content(page) -> bool:
    try:
        if (page.extract_text() or "").strip():
            return True
    except Exception:  # unreadable text layer: fall through to the image check
        pass
    resources = page.get("/Resources") or {}
    xobjects = resources.get("/XObject") if hasattr(resources, "get") else None
    if xobjects:
        return True
    try:
        data = page.get_contents()
        raw = data.get_data() if data is not None else b""
    except Exception:
        raw = b""
    # Vector drawings only (lines, filled shapes) still count as content.
    return bool(re.search(rb"\b(re|l|c|f|S|BI)\b", raw))


def _check_pdf(data: bytes, limits: Limits) -> GateResult:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    return GateResult(False, "password_protected", "pdf")
            except Exception:
                return GateResult(False, "password_protected", "pdf")
        pages = len(reader.pages)
    except Exception:
        return GateResult(False, "damaged", "pdf")
    if pages == 0:
        return GateResult(False, "damaged", "pdf")
    if pages > limits.max_pdf_pages:
        return GateResult(False, "page_count", "pdf", page_count=pages)
    try:
        if _has_active_content(reader):
            return GateResult(False, "active_content", "pdf", page_count=pages)
        has_content = any(_page_has_content(p) for p in reader.pages)
    except Exception:
        return GateResult(False, "damaged", "pdf", page_count=pages)
    if not has_content:
        return GateResult(False, "blank", "pdf", page_count=pages)
    return GateResult(True, None, "pdf", page_count=pages, content=data, stored_kind="pdf")


# ---------------------------------------------------------------- images

def _check_image(data: bytes, kind: str, limits: Limits) -> GateResult:
    from PIL import Image, ImageOps

    if kind == "heic":
        import pillow_heif

        pillow_heif.register_heif_opener()
    Image.MAX_IMAGE_PIXELS = limits.max_image_megapixels * 1_000_000
    try:
        with Image.open(io.BytesIO(data)) as probe:
            width, height = probe.size
            frames = getattr(probe, "n_frames", 1)
        if width * height > limits.max_image_megapixels * 1_000_000:
            return GateResult(False, "too_large", kind)
        with Image.open(io.BytesIO(data)) as img:
            img.load()  # fully decode: catches truncated or damaged files
            if kind == "heic":
                img = ImageOps.exif_transpose(img).convert("RGB")
                out = io.BytesIO()
                img.save(out, format="JPEG", quality=90)
                converted = out.getvalue()
    except Image.DecompressionBombError:
        return GateResult(False, "too_large", kind)
    except Exception:
        return GateResult(False, "damaged", kind)
    if min(width, height) < limits.min_image_px:
        return GateResult(False, "resolution", kind, page_count=frames)
    if kind == "heic":
        return GateResult(True, None, kind, page_count=1, content=converted, stored_kind="jpeg",
                          converted_from="heic")
    return GateResult(True, None, kind, page_count=frames, content=data, stored_kind=kind)


# ---------------------------------------------------------------- the gate

def check(name: str, data: bytes, limits: Limits) -> GateResult:
    """Run every content check on one file. Duplicate and upload-limit checks happen in intake.py."""
    if is_system_file(name):
        return GateResult(False, "junk")
    if not data:
        return GateResult(False, "empty_or_too_small")
    if len(data) > limits.max_file_bytes:
        return GateResult(False, "too_large", sniff(data))
    kind = sniff(data)
    if kind is None:
        return GateResult(False, "type_mismatch" if _extension(name) in SUPPORTED_EXTENSIONS else "unsupported_type")
    result = _check_pdf(data, limits) if kind == "pdf" else _check_image(data, kind, limits)
    # A tiny file that is otherwise fine (a stub, a truncated download) is still refused, but the
    # more specific reasons above (blank, damaged …) win.
    if result.ok and len(data) < limits.min_file_bytes:
        return GateResult(False, "empty_or_too_small", kind)
    return result
