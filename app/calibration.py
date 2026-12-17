"""Deterministic calibration GIF generators for Govee Curtain Lights."""

from __future__ import annotations

CALIBRATION_SCRIPTS: dict[str, dict[str, str]] = {
    "ruler": {
        "title": "Calibration: Row & Hedge Ruler",
        "description": "Color-coded rows (0=Red, 5=Yellow, 10=Cyan, 15=Green, 20=Magenta, 25=Blue) + blinking top-left white corner to measure exact hedge line and L/R orientation.",
        "code": '''from PIL import Image, ImageDraw

def generate_frames(width: int, height: int):
    # Color-coded horizontal ruler lines every 5 rows:
    # Row 0: Red | Row 5: Yellow | Row 10: Cyan | Row 15: Green | Row 20: Magenta | Last Row: Blue
    row_colors = {
        0: (255, 20, 20),
        5: (255, 220, 0),
        10: (0, 220, 255),
        15: (0, 255, 50),
        20: (255, 0, 220),
        height - 1: (40, 80, 255),
    }
    frames = []
    for f in range(8):
        img = Image.new("RGB", (width, height), (0, 0, 0))
        d = ImageDraw.Draw(img)

        # Subtle vertical column ticks every 5 columns
        for x in range(0, width, 5):
            for y in range(height):
                if y % 2 == 0:
                    d.point((x, y), fill=(28, 28, 36))

        # Bright horizontal row markers
        for r, col in row_colors.items():
            if 0 <= r < height:
                d.line([(0, r), (width - 1, r)], fill=col)

        # Blinking top-left (0,0) 3x3 white L-marker to verify L/R & top/bottom orientation
        if f % 2 == 0:
            for dx in range(3):
                d.point((dx, 0), fill=(255, 255, 255))
            for dy in range(3):
                d.point((0, dy), fill=(255, 255, 255))
            # Single bright dot at bottom-right
            d.point((width - 1, height - 1), fill=(255, 255, 255))

        frames.append((img, 500))
    return frames
''',
    },
    "gamma_fade": {
        "title": "Calibration: Gamma Fade & Twinkle",
        "description": "Left half = linear fade, Right half = gamma 2.2 fade across Red, Green, Blue, Gold, White + bottom twinkle strip.",
        "code": '''from PIL import Image, ImageDraw
import math

def generate_frames(width: int, height: int):
    colors = [
        (255, 20, 20),    # Red
        (0, 240, 40),     # Green
        (30, 100, 255),   # Blue
        (255, 190, 0),    # Warm Gold
        (255, 255, 255),  # White
    ]
    mid = width // 2
    # Keep main test bars in rows 1..min(18, height-4), twinkle strip below
    bar_bottom = min(height - 5, 18)
    steps_per_color = 24  # 12 up, 12 down @ 120ms = ~2.9s per color (~14.4s total)
    frames = []
    frame_idx = 0

    for base_r, base_g, base_b in colors:
        for s in range(steps_per_color):
            # Triangle wave 0 -> 1 -> 0
            half = steps_per_color / 2.0
            lin = (s / half) if s < half else (1.0 - (s - half) / half)
            lin = max(0.0, min(1.0, lin))
            gam = lin ** 2.2

            img = Image.new("RGB", (width, height), (0, 0, 0))
            d = ImageDraw.Draw(img)

            # Left half: Linear fade
            lc = (int(base_r * lin), int(base_g * lin), int(base_b * lin))
            d.rectangle([1, 2, mid - 2, bar_bottom], fill=lc)

            # Right half: Gamma 2.2 fade
            gc = (int(base_r * gam), int(base_g * gam), int(base_b * gam))
            d.rectangle([mid + 1, 2, width - 2, bar_bottom], fill=gc)

            # Bottom twinkle comparison row: slow sine twinkle on left, crisp sparkle on right
            ty = min(height - 2, bar_bottom + 2)
            for x in range(1, width - 1, 2):
                if x < mid:
                    tw = (0.5 + 0.5 * math.sin(frame_idx * 0.45 + x)) ** 2.2
                    d.point((x, ty), fill=(int(255 * tw), int(220 * tw), int(120 * tw)))
                else:
                    on = ((frame_idx + x) % 4) == 0
                    d.point((x, ty), fill=(255, 255, 255) if on else (40, 25, 0))

            frames.append((img, 120))
            frame_idx += 1
    return frames
''',
    },
    "palette": {
        "title": "Calibration: Color & Contrast Swatch",
        "description": "8 calibrated color swatches separated by 1px dark borders to verify real-world H70B3 LED color rendering.",
        "code": '''from PIL import Image, ImageDraw

def generate_frames(width: int, height: int):
    swatches = [
        (255, 10, 10),    # Pure Red
        (255, 85, 0),     # Deep Orange
        (255, 195, 0),    # Warm Gold
        (120, 255, 0),    # Warm Lime-Green (counters mint shift)
        (0, 230, 30),     # Pure Green
        (0, 210, 255),    # Cyan
        (30, 70, 255),    # Royal Blue
        (255, 235, 200),  # Warm White
    ]
    # 2 columns x 4 rows of swatches in top clear window area (rows 1..19)
    img = Image.new("RGB", (width, height), (0, 0, 0))
    d = ImageDraw.Draw(img)
    col_w = (width - 3) // 2
    row_h = 4
    for idx, col in enumerate(swatches):
        c = idx % 2
        r = idx // 2
        x0 = 1 + c * (col_w + 1)
        y0 = 2 + r * (row_h + 1)
        if y0 + row_h - 1 < height:
            d.rectangle([x0, y0, x0 + col_w - 1, y0 + row_h - 1], fill=col)

    # 2 identical frames so Govee accepts it as a valid GIF
    return [(img, 1000), (img.copy(), 1000)]
''',
    },
}
