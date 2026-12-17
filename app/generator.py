"""Gemini-powered Python/Pillow pixel-art generator for Govee LED curtains."""

from __future__ import annotations

import json
import os
import re
from typing import Optional, Tuple

from google import genai
from google.genai import types

SYSTEM_PROMPT = """You are an expert LED pixel-art animator creating animations for Govee Curtain Lights (a low-resolution 2D RGB LED matrix, typically 20 pixels wide by 26 pixels high).

Your job is to write clean, self-contained Python code using Pillow (`PIL.Image`, `PIL.ImageDraw`) and standard math/colorsys/random libraries that generates an animated sequence of LED frames.

STRICT REQUIREMENTS:
1. Define a function with exact signature:
   `def generate_frames(width: int, height: int) -> list[tuple[Image.Image, int]]:`
   returning a list of `(PIL.Image (mode "RGB", size (width, height)), duration_ms)` tuples.
2. Allowed imports ONLY: `PIL.Image`, `PIL.ImageDraw`, `PIL.ImageFilter`, `PIL.ImageChops`, `PIL.ImageEnhance`, `math`, `random`, `colorsys`, `itertools`, `collections`. Do NOT import `os`, `sys`, `numpy`, or anything else.
3. EMPIRICALLY CALIBRATED H70B3 LED CURTAIN OPTICS (MEASURED ON REAL HARDWARE):
   - Pure black `(0, 0, 0)` background (off LEDs make icons pop dramatically).
   - Leave **1-pixel dark `(0, 0, 0)` gaps/outlines** between contrasting adjacent colors so shapes stay crisp from street distance.
   - **AVOID GLARE BLOOM:** Full `255` fills wash out to white glare on real LEDs. Keep large filled areas around 65–85% intensity, reserving `255` ONLY for tiny 1–2px stars/sparkles!
   - **CALIBRATED H70B3 RGB PALETTE (IMPORTANT — H70B3 green shifts cyan/mint and yellow shifts white!):**
     * Deep Santa Red: `(220, 8, 8)` (bright highlight `(255, 15, 15)`)
     * True Christmas Pine Green: `(100, 220, 0)` (dark pine `(45, 110, 0)`) — NEVER use `(0, 255, 50)` for Christmas green or it looks cyan/teal!
     * Rich Warm Gold / Star: `(230, 115, 0)` (highlight `(255, 160, 10)`)
     * Deep Warm Orange: `(230, 48, 0)`
     * Crisp Snow / Beard White: `(185, 185, 200)` for fills, `(255, 255, 255)` for tiny sparkles only
     * Royal Blue: `(20, 60, 220)` · Ice Cyan: `(0, 180, 220)` · Brown (reindeer/trunk): `(140, 55, 5)`
   - **GAMMA 2.2 FADES (MANDATORY — VERIFIED ON HARDWARE):** Human eyes perceive LED brightness logarithmically. Linear fades stay glaringly bright and snap off abruptly. ALWAYS apply `g = max(0.0, min(1.0, t)) ** 2.2` before scaling `(r, g, b)` for every fade-in, fade-out, or cross-fade! Use crisp on/off sparkles for twinkling tree ornaments and stars.
   - Design pixel-art icons explicitly for the `width x height` grid using pixel bitmaps (ASCII art grids mapped to RGB dicts) or crisp geometric shapes so every icon (tree, Santa, reindeer, candy cane, wreath, snowman, etc.) is immediately recognizable!
   - NEVER use default PIL tiny bitmap fonts for text; draw crisp 3x5 / 5x7 pixel letters if text is requested.
   - Keep total frame count efficient (<= 450 frames) by using sensible frame durations: e.g., `150–250ms` per frame (4–6 FPS) for gentle icon animations and `80–120ms` for smooth gamma-corrected fade transitions. That easily covers 50–60+ second multi-icon sequences in ~250–350 frames and keeps the GIF well under 300 KB for Govee Home App!
4. OUTPUT FORMAT:
   Return a JSON object with two keys:
   - `"title"`: short catchy 2-5 word title for the animation
   - `"code"`: the complete Python source code (no markdown fences inside the JSON string).
"""


def _get_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set")
    return genai.Client(api_key=api_key)


def _model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()


def _parse_response(text: str) -> Tuple[str, str]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    data = json.loads(text)
    title = str(data.get("title", "Custom Curtain Animation")).strip()[:80]
    code = str(data.get("code", "")).strip()
    if not code:
        raise ValueError("Gemini returned empty code")
    return title, code


def _safe_zone_note(height: int, safe_bottom_row: Optional[int]) -> str:
    if safe_bottom_row and safe_bottom_row < height - 1:
        return (
            f"IMPORTANT MEASURED PHYSICAL SAFE ZONE: Rows 1..{safe_bottom_row} hang crystal-clear across the bay window glass "
            f"(row 0 is the top mounting bar, row {safe_bottom_row} is the exact bottom window sill), "
            f"while rows {safe_bottom_row + 1}..{height - 1} drape into an ivy hedge. "
            f"Design and center ALL main icon pixel-art cleanly inside rows 1..{safe_bottom_row} (using the full 20-pixel width and ~15–16 rows height), "
            f"and leave rows {safe_bottom_row + 1}..{height - 1} pure black `(0, 0, 0)` (or at most faint ground snow/glow) so nothing gets hidden in the hedge.\n"
        )
    return ""


def generate_animation_code(
    prompt: str,
    width: int,
    height: int,
    safe_bottom_row: Optional[int] = None,
) -> Tuple[str, str]:
    """Ask Gemini to write a Pillow animation script for the given prompt and LED grid."""
    client = _get_client()
    user_msg = (
        f"Target LED Curtain Grid: {width} pixels wide x {height} pixels high.\n"
        f"{_safe_zone_note(height, safe_bottom_row)}"
        f"User Request:\n{prompt}\n\n"
        "Write crisp, recognizable pixel art designed specifically for this exact grid size, using gamma 2.2 for fades. "
        "Return JSON with keys `title` and `code`."
    )
    resp = client.models.generate_content(
        model=_model_name(),
        contents=user_msg,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            temperature=0.7,
        ),
    )
    return _parse_response(resp.text or "")


def refine_animation_code(
    existing_code: str,
    existing_title: str,
    instruction: str,
    width: int,
    height: int,
    safe_bottom_row: Optional[int] = None,
) -> Tuple[str, str]:
    """Ask Gemini to modify an existing animation script based on user feedback."""
    client = _get_client()
    user_msg = (
        f"Target LED Curtain Grid: {width} pixels wide x {height} pixels high.\n"
        f"{_safe_zone_note(height, safe_bottom_row)}"
        f"Current Title: {existing_title}\n"
        f"Current Python Code:\n```python\n{existing_code}\n```\n\n"
        f"Requested Changes:\n{instruction}\n\n"
        "Update the script to apply the requested changes while keeping everything else great. "
        "Return JSON with keys `title` and `code`."
    )
    resp = client.models.generate_content(
        model=_model_name(),
        contents=user_msg,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            temperature=0.5,
        ),
    )
    return _parse_response(resp.text or "")


def fix_animation_code(
    broken_code: str,
    error_message: str,
    width: int,
    height: int,
) -> Tuple[str, str]:
    """Auto-heal a generated script that failed validation or execution."""
    client = _get_client()
    user_msg = (
        f"Target LED Curtain Grid: {width}x{height}.\n"
        f"The following Python animation script failed:\n```python\n{broken_code}\n```\n\n"
        f"Error:\n{error_message}\n\n"
        "Fix the bug and return valid JSON with keys `title` and `code`."
    )
    resp = client.models.generate_content(
        model=_model_name(),
        contents=user_msg,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )
    return _parse_response(resp.text or "")
