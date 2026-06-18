"""make_fixture.py — generate a clean schematic floor-plan PNG for Track B tests.

Run once (or import generate_schematic_floor_plan() to call programmatically):

    python make_fixture.py

Produces:
    schematic_floor_plan.png  — black thin walls on white, 7 rooms (C2-like layout):
        Entry | Hall | Living | Kitchen | Bedroom_Parents | Bedroom_Child | Bath

Layout (pixel grid, 500×500 px, walls = 5 px):
  All rooms separated by 5-px black walls; outer border also 5 px.

        ┌─────────┬────────────────────┐
        │ Entry   │      Living        │
        │ (50×60) ├────────────────────┤
        ├─────────┤      Kitchen       │
        │  Hall   │    (160×90)        │
        │(60×380) ├──────────┬─────────┤
        │         │ Bed_Par  │  Bath   │
        ├─────────│ (155×155)│ (90×90) │
        │         ├──────────┴─────────┤
        │         │   Bed_Child        │
        │         │   (245×130)        │
        └─────────┴────────────────────┘

The image is white (255) everywhere; walls are black (0).
"""

from pathlib import Path
import numpy as np

try:
    from PIL import Image, ImageDraw
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False

try:
    import cv2 as _cv2
    _CV2_AVAILABLE = True
except ImportError:
    _CV2_AVAILABLE = False

_W   = 500   # image width  (px)
_H   = 500   # image height (px)
_WL  = 5     # wall line thickness (px)


def _rect(draw, x0, y0, x1, y1, wl=_WL):
    """Draw a filled white rectangle then its black border lines."""
    draw.rectangle([x0, y0, x1, y1], fill=255)
    # Top
    draw.rectangle([x0, y0, x1, y0 + wl - 1], fill=0)
    # Bottom
    draw.rectangle([x0, y1 - wl + 1, x1, y1], fill=0)
    # Left
    draw.rectangle([x0, y0, x0 + wl - 1, y1], fill=0)
    # Right
    draw.rectangle([x1 - wl + 1, y0, x1, y1], fill=0)


def generate_schematic_floor_plan(out_path: Path | str | None = None) -> Path:
    """Generate the floor plan PNG and return its Path."""
    out_path = Path(out_path) if out_path is not None else Path(__file__).parent / "schematic_floor_plan.png"

    if _PIL_AVAILABLE:
        _make_with_pil(out_path)
    elif _CV2_AVAILABLE:
        _make_with_cv2(out_path)
    else:
        raise RuntimeError("Neither PIL nor cv2 available — cannot generate fixture.")

    return out_path


def _make_with_pil(out_path: Path):
    img  = Image.new("L", (_W, _H), color=255)
    draw = ImageDraw.Draw(img)

    wl = _WL

    # ── Outer border ──────────────────────────────────────────────────────────
    draw.rectangle([0, 0, _W - 1, _H - 1], outline=0, width=wl)

    # Layout coordinates (all interior lines drawn as thin walls)
    #
    # Vertical divider: Hall | Day+Night zones — x = 110
    # Horizontal lines in day zone:
    #   Kitchen top at y = 150
    #   Kitchen/Bedrooms divide at y = 240
    # Horizontal in night zone:
    #   Bath divide x = 360, y = 240..390
    #   Bed_Child starts y = 390
    #
    # Rooms:
    #   Entry:         (wl, wl,  110, 110)
    #   Hall:          (wl, 110, 110, 490)
    #   Living:        (110, wl, 490, 150)
    #   Kitchen:       (110, 150, 490, 240)
    #   Bed_Parents:   (110, 240, 360, 390)
    #   Bath:          (360, 240, 490, 390)
    #   Bed_Child:     (110, 390, 490, 490)

    # Clear interior to white first
    draw.rectangle([wl, wl, _W - wl, _H - wl], fill=255)

    # Internal vertical wall (Hall | Day+Night)
    draw.rectangle([110, wl, 110 + wl, _H - wl], fill=0)

    # Horizontal: Living bottom / Kitchen top  y=150
    draw.rectangle([110 + wl, 150, _W - wl, 150 + wl], fill=0)

    # Horizontal: Kitchen bottom / Bedrooms top  y=240
    draw.rectangle([110 + wl, 240, _W - wl, 240 + wl], fill=0)

    # Vertical: Bed_Parents | Bath  x=360
    draw.rectangle([360, 240 + wl, 360 + wl, 390], fill=0)

    # Horizontal: Bed_Parents bottom / Bed_Child top  y=390
    draw.rectangle([110 + wl, 390, _W - wl, 390 + wl], fill=0)

    # Horizontal divider: Entry | Hall  y=110
    draw.rectangle([wl, 110, 110, 110 + wl], fill=0)

    img.save(str(out_path))


def _make_with_cv2(out_path: Path):
    img = np.full((_H, _W), 255, dtype=np.uint8)
    wl  = _WL

    def hline(y, x0, x1):
        img[y:y + wl, x0:x1] = 0

    def vline(x, y0, y1):
        img[y0:y1, x:x + wl] = 0

    # Outer border
    img[:wl, :] = 0
    img[-wl:, :] = 0
    img[:, :wl] = 0
    img[:, -wl:] = 0

    # Internal walls
    vline(110, wl,  _H - wl)      # Hall | Day+Night
    hline(110, wl,  110)          # Entry | Hall divider
    hline(150, 110 + wl, _W - wl) # Living | Kitchen
    hline(240, 110 + wl, _W - wl) # Kitchen | Bedrooms
    vline(360, 240 + wl, 390)     # Bed_Parents | Bath
    hline(390, 110 + wl, _W - wl) # Bed_Parents | Bed_Child

    _cv2.imwrite(str(out_path), img)


if __name__ == "__main__":
    p = generate_schematic_floor_plan()
    print(f"Fixture saved to: {p}")
