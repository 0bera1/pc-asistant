"""Ekran görüntüsü yakalama, koordinat ızgarası ve JPEG üretimi."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.config import load_config, resolve_path


@dataclass
class CaptureResult:
    jpeg_bytes: bytes
    meta: dict
    image: Image.Image | None = field(default=None, repr=False)


def _capture_primary() -> Image.Image:
    """Birincil ekranı (monitors[1]) RGB görüntü olarak yakalar."""
    import mss

    ctx = mss.MSS() if hasattr(mss, "MSS") else mss.mss()
    try:
        monitor = ctx.monitors[1]
        shot = ctx.grab(monitor)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    finally:
        try:
            ctx.close()
        except Exception:
            pass


def _load_font(size: int = 16):
    for name in ("arialbd.ttf", "arial.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def draw_grid(image: Image.Image, grid_px: int = 100, font_size: int = 16) -> Image.Image:
    """Görüntüye yarı saydam ızgara ve koordinat etiketleri çizer.

    Etiketler, gönderilen görüntünün piksel koordinatlarını gösterir.
    Görüntü tam çözünürlükteyse (varsayılan) bunlar ekranın gerçek koordinatlarıdır.
    """
    grid_px = int(grid_px)
    base = image.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    w, h = base.size
    font = _load_font(font_size)
    line_color = (255, 230, 0, 110)
    text_color = (255, 255, 0, 255)
    box_color = (0, 0, 0, 170)

    # Çizgiler
    for x in range(grid_px, w, grid_px):
        d.line([(x, 0), (x, h - 1)], fill=line_color, width=1)
    for y in range(grid_px, h, grid_px):
        d.line([(0, y), (w - 1, y)], fill=line_color, width=1)

    # Etiket yardımcısı
    def label(x: int, y: int, text: str, anchor: str = "lt"):
        bbox = d.textbbox((x, y), text, font=font, anchor=anchor)
        pad = 2
        d.rectangle(
            [bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad],
            fill=box_color,
        )
        d.text((x, y), text, font=font, fill=text_color, anchor=anchor)

    # Dikey çizgi etiketleri: üst ve alt kenar
    xs = list(range(0, w, grid_px))
    for x in xs:
        if x == w:
            continue
        tx = x + 3 if x + 40 < w else w - 3
        anchor = "lt" if x + 40 < w else "rt"
        label(tx, 2, str(x), anchor)
        label(tx, h - 2, str(x), anchor.replace("t", "b"))

    # Yatay çizgi etiketleri: sol ve sağ kenar
    ys = list(range(0, h, grid_px))
    for y in ys:
        ty = y + 3 if y + 24 < h else h - 3
        anchor = "lt" if y + 24 < h else "lb"
        label(2, ty, str(y), anchor)
        label(w - 2, ty, str(y), anchor.replace("l", "r"))

    result = Image.alpha_composite(base, overlay).convert("RGB")
    return result


def encode_jpeg(image: Image.Image, quality: int = 85) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=int(quality), optimize=True)
    return buf.getvalue()


def capture(cfg=None, save_debug: bool | None = None, grid: bool = True) -> CaptureResult:
    """Birincil ekranı yakalar, ızgara ekler ve JPEG + meta döndürür."""
    if cfg is None:
        cfg = load_config()
    grid_px = int(cfg.vision.grid_px)
    quality = int(cfg.vision.jpeg_quality)
    max_width = int(cfg.vision.max_width)
    debug = bool(cfg.vision.save_debug) if save_debug is None else bool(save_debug)

    original = _capture_primary()
    orig_w, orig_h = original.size

    if max_width and orig_w > max_width:
        new_w = max_width
        new_h = max(1, round(orig_h * new_w / orig_w))
        image = original.resize((new_w, new_h), Image.LANCZOS)
        scale = orig_w / new_w
    else:
        image = original.copy()
        scale = 1.0

    if grid:
        image = draw_grid(image, grid_px)

    jpeg_bytes = encode_jpeg(image, quality)
    meta = {
        "width": image.width,
        "height": image.height,
        "orig_width": orig_w,
        "orig_height": orig_h,
        "grid_px": grid_px,
        "scale": round(scale, 6),
    }

    if debug:
        try:
            log_dir = resolve_path(cfg.logging.dir)
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "last_screen.jpg").write_bytes(jpeg_bytes)
        except Exception:
            pass

    return CaptureResult(jpeg_bytes=jpeg_bytes, meta=meta, image=image)
