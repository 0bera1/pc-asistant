"""vision.py testi: 1920x1080 ekran görüntüsü + ızgara + JPEG; ölçekli mod."""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from PIL import Image

from app import vision
from app.config import load_config, resolve_path

PASSED = 0
FAILED = 0


def check(cond: bool, msg: str) -> None:
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  [OK] {msg}")
    else:
        FAILED += 1
        print(f"  [HATA] {msg}")


def main() -> int:
    print("== test_vision ==")
    cfg = load_config()
    res = vision.capture(cfg)
    meta = res.meta
    kb = len(res.jpeg_bytes) / 1024
    print(f"  meta: {meta}")
    print(f"  JPEG boyutu: {kb:.1f} KB")
    check(meta["width"] == 1920 and meta["height"] == 1080, "tam çözünürlük 1920x1080")
    check(meta["grid_px"] == 100, "grid_px = 100")
    check(abs(meta["scale"] - 1.0) < 1e-9, "ölçek = 1.0 (tam çözünürlük)")
    check(kb < 600, f"JPEG < 600 KB ({kb:.1f} KB)")

    img = Image.open(io.BytesIO(res.jpeg_bytes))
    check(img.format == "JPEG", "çıktı gerçekten JPEG")
    check(img.size == (1920, 1080), "JPEG çözünürlüğü 1920x1080")

    out_path = resolve_path(cfg.logging.dir) / "screenshot.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    check(out_path.exists() and out_path.stat().st_size > 0, f"logs/screenshot.png kaydedildi: {out_path}")

    # Izgara çizgisi var mı? (100. sütunda düz zemin ile fark beklenir)
    px_line = img.getpixel((100, 500))
    px_bg = img.getpixel((110, 500))
    check(px_line != px_bg or img.getpixel((100, 300)) != img.getpixel((110, 300)), "ızgara çizgisi görüntüde mevcut")

    # Ölçekli mod
    cfg2 = cfg.copy()
    cfg2.vision.max_width = 1280
    res2 = vision.capture(cfg2, save_debug=False)
    m2 = res2.meta
    print(f"  ölçekli meta: {m2} ({len(res2.jpeg_bytes)/1024:.1f} KB)")
    check(m2["width"] == 1280 and m2["height"] == 720, "max_width=1280 -> 1280x720")
    check(abs(m2["scale"] - 1.5) < 1e-6, "ölçek = 1.5 (koordinat dönüşümü için)")
    img2 = Image.open(io.BytesIO(res2.jpeg_bytes))
    check(img2.size == (1280, 720), "ölçekli JPEG 1280x720")

    print(f"Sonuç: {PASSED} geçti, {FAILED} hata")
    return 0 if FAILED == 0 else 1


def test_vision():
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
