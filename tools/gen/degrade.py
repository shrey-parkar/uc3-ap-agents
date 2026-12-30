"""Make clean PDFs look scanned or photographed, and build the files the intake gate must reject.

Everything is seeded so the same story always gives byte-identical files (except where a
library adds its own randomness, noted below).
"""
from __future__ import annotations

import io
import zipfile

import cv2

# Same bytes on every machine: OpenCV's multi-threaded and OpenCL paths can round differently run to run
# (seen on Windows), which changes the scanned PDFs' bytes but not what they show.
cv2.setNumThreads(1)
cv2.ocl.setUseOpenCL(False)
import numpy as np
import pikepdf
import pymupdf
from reportlab.pdfgen import canvas

from layouts import A4, register_fonts


def dpi_for(pdf: bytes, target_px: int) -> int:
    """Resolution that makes the first page about target_px wide (receipts are narrow, so they need more)."""
    width_pt = pymupdf.open(stream=pdf, filetype="pdf")[0].rect.width
    return max(110, min(400, int(target_px / (width_pt / 72))))


def pdf_to_gray(pdf: bytes, dpi: int) -> list[np.ndarray]:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    out = []
    for page in doc:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        out.append(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy())
    return out


def pdf_to_bgr(pdf: bytes, dpi: int) -> list[np.ndarray]:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    out = []
    for page in doc:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB)
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        out.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    return out


def scan_effect(img: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Grey paper, slight tilt, toner noise, soft focus, lower contrast."""
    h, w = img.shape[:2]
    angle = float(rng.uniform(-1.8, 1.8))
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    img = cv2.warpAffine(img, m, (w, h), borderValue=235)
    img = cv2.convertScaleAbs(img, alpha=float(rng.uniform(0.78, 0.9)), beta=float(rng.uniform(18, 32)))
    noise = rng.normal(0, rng.uniform(4, 8), img.shape).astype(np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    specks = rng.random(img.shape) < 0.0006
    img[specks] = rng.integers(40, 120)
    return cv2.GaussianBlur(img, (3, 3), 0)


def images_to_pdf(images: list[np.ndarray], quality: int = 60) -> bytes:
    """Image-only PDF (no text layer), like a scanner produces."""
    doc = pymupdf.open()
    for img in images:
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        h, w = img.shape[:2]
        width = A4[0]
        page = doc.new_page(width=width, height=width * h / w)
        page.insert_image(page.rect, stream=jpg.tobytes())
    return doc.tobytes(garbage=3, deflate=True, no_new_id=True)


def scanned_pdf(pdf: bytes, rng: np.random.Generator) -> bytes:
    return images_to_pdf([scan_effect(p, rng) for p in pdf_to_gray(pdf, dpi_for(pdf, 1100))])


def photo_effect(img: np.ndarray, rng: np.random.Generator, blur: bool = False) -> np.ndarray:
    """Document lying on a desk, shot at an angle with a phone, uneven light."""
    h, w = img.shape[:2]
    pad = int(0.12 * max(h, w))
    H, W = h + 2 * pad, w + 2 * pad
    desk = np.zeros((H, W, 3), np.uint8)
    base = np.array([rng.integers(70, 110), rng.integers(90, 130), rng.integers(120, 160)], np.uint8)
    desk[:] = base
    desk = cv2.add(desk, rng.integers(0, 18, (H, W, 3), dtype=np.uint8))
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    j = lambda: float(rng.uniform(0.01, 0.06)) * min(w, h)
    dst = np.float32([[pad + j(), pad + j()], [pad + w - j(), pad + j()],
                      [pad + w - j(), pad + h - j()], [pad + j(), pad + h - j()]])
    m = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(img, m, (W, H), borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), m, (W, H))
    out = desk.copy()
    out[mask > 0] = warped[mask > 0]
    # light falls off towards one corner
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = float(rng.uniform(0.2, 0.8)) * W, float(rng.uniform(0.2, 0.8)) * H
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / max(H, W)
    shade = (1.0 - 0.45 * dist).clip(0.55, 1.0)
    out = (out.astype(np.float32) * shade[..., None]).clip(0, 255).astype(np.uint8)
    k = 17 if blur else 3
    out = cv2.GaussianBlur(out, (k, k), 0)
    target_w = 1100 if not blur else 620   # blurred photos are small but still above the 500 px gate minimum
    if out.shape[1] > target_w:
        out = cv2.resize(out, (target_w, int(out.shape[0] * target_w / out.shape[1])), interpolation=cv2.INTER_AREA)
    return out


def photo_bytes(pdf: bytes, rng: np.random.Generator, ext: str = ".jpg", blur: bool = False) -> bytes:
    img = photo_effect(pdf_to_bgr(pdf, dpi_for(pdf, 1000))[0], rng, blur)
    params = [cv2.IMWRITE_JPEG_QUALITY, 55 if blur else 82] if ext == ".jpg" else []
    ok, data = cv2.imencode(ext, img, params)
    return data.tobytes()


def tiff_bytes(pdf: bytes, rng: np.random.Generator) -> bytes:
    img = scan_effect(pdf_to_gray(pdf, dpi_for(pdf, 1100))[0], rng)
    ok, data = cv2.imencode(".tif", img)
    return data.tobytes()


def heic_bytes(pdf: bytes, rng: np.random.Generator) -> bytes:
    """iPhone photo format. The intake gate converts it to JPG."""
    import pillow_heif
    from PIL import Image
    img = photo_effect(pdf_to_bgr(pdf, dpi_for(pdf, 1000))[0], rng)
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    heif = pillow_heif.from_pillow(pil)
    buf = io.BytesIO()
    heif.save(buf, quality=80)
    return buf.getvalue()


# ---------------------------------------------------------------- files the gate must reject
def _simple_pdf(pages: int, text_fn) -> bytes:
    register_fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    for i in range(pages):
        text_fn(c, i)
        c.showPage()
    c.save()
    return buf.getvalue()


def bad_file(kind: str, rng: np.random.Generator, sample_pdf: bytes) -> bytes:
    if kind == "empty":
        return b""
    if kind == "junk":
        return bytes.fromhex("d0cf11e0a1b11ae1") + rng.integers(0, 256, 12000, dtype=np.uint8).tobytes()
    if kind == "oversized":
        # a valid PDF followed by padding: 11 MB on disk (zeros compress well in the zip)
        return sample_pdf + b"\n%" + b"0" * (11 * 1024 * 1024 - len(sample_pdf))
    if kind == "password":
        out = io.BytesIO()
        with pikepdf.open(io.BytesIO(sample_pdf)) as pdf:
            pdf.save(out, encryption=pikepdf.Encryption(user="outlet05", owner="supplier-owner", R=4, aes=False, metadata=False),  # RC4: deterministic bytes; still a password-locked PDF
                     static_id=True)
        return out.getvalue()
    if kind == "corrupted":
        return b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n" + rng.integers(0, 256, 30000, dtype=np.uint8).tobytes()
    if kind == "fake_type":
        return b"MZ\x90\x00\x03\x00\x00\x00" + rng.integers(0, 256, 24000, dtype=np.uint8).tobytes()
    if kind == "blank":
        return _simple_pdf(1, lambda c, i: None)
    if kind == "too_many_pages":
        def page(c, i):
            c.setFont("LS", 20)
            c.drawString(60, 760, f"Supplier catalogue 2027 – page {i + 1}")
            c.setFont("LS", 11)
            for r in range(20):
                c.drawString(60, 720 - r * 28, f"Item {i * 20 + r + 1:04d}  ·  description  ·  AED {(r + 1) * 7.5:.2f}")
        return _simple_pdf(35, page)
    if kind == "tiny_image":
        img = cv2.resize(pdf_to_bgr(sample_pdf, 60)[0], (380, 537), interpolation=cv2.INTER_AREA)
        return cv2.imencode(".png", img)[1].tobytes()
    if kind == "active_content":
        out = io.BytesIO()
        with pikepdf.open(io.BytesIO(sample_pdf)) as pdf:
            pdf.Root.OpenAction = pikepdf.Dictionary(S=pikepdf.Name.JavaScript,
                                                     JS=pikepdf.String("app.alert('Please enable content');"))
            pdf.save(out, static_id=True)
        return out.getvalue()
    if kind == "unsupported":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, body in (("[Content_Types].xml", "<Types/>"), ("word/document.xml", "<w:document>Menu specials</w:document>")):
                info = zipfile.ZipInfo(name, date_time=(2026, 12, 9, 10, 0, 0))
                z.writestr(info, body)
        return buf.getvalue()
    raise ValueError(kind)
