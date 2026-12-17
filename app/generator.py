"""Gemini-powered Python/Pillow pixel-art generator for Govee LED curtains."""

from __future__ import annotations

import json
import os
import re
from typing import Tuple

from google import genai
from google.genai import types

SYSTEM_PROMPT = """You are an expert LED pixel-art animator creating animations for Govee Curtain Lights (a low-resolution 2D RGB LED matrix, typically 20 pixels wide by 26 pixels high).

Your job is to write clean, self-contained Python code using Pillow (`PIL.Image`, `PIL.ImageDraw`) and standard math/colorsys/random libraries that generates an animated sequence of LED frames.

STRICT REQUIREMENTS:
1. Define a function with exact signature:
   `def generate_frames(width: int, height: int) -> list[tuple[Image.Image, int]]:`
   returning a list of `(PIL.Image (mode "RGB", size (width, height)), duration_ms)` tuples.
2. Allowed imports ONLY: `PIL.Image`, `PIL.ImageDraw`, `PIL.ImageFilter`, `PIL.ImageChops`, `PIL.ImageEnhance`, `math`, `random`, `colorsys`, `itertools`, `collections`. Do NOT import `os`, `sys`, `numpy`, or anything else.
3. LED MATRIX DESIGN RULES (CRITICAL FOR LOOKING GREAT ON REAL CURTAIN LIGHTS):
   - Use pure black `(0, 0, 0)` for the background (off LEDs make icons pop dramatically!).
   - Use bold, saturated, vibrant colors (pure red `(255, 20, 20)`, bright green `(0, 230, 40)`, warm gold `(255, 200, 0)`, crisp white `(255, 255, 255)`, cyan `(0, 210, 255)`). Avoid muddy low-contrast greys.
   - Design pixel-art icons explicitly for the `width x height` grid (e.g. `20x26`) using pixel bitmaps (ASCII art grids mapped to RGB dicts) or crisp geometric shapes so every icon (tree, Santa, reindeer, candy cane, wreath, snowman, etc.) is immediately recognizable at `20x26`!
   - NEVER try to draw tiny unreadable text with default PIL fonts; if text is requested, draw a crisp 3x5 or 5x7 pixel font or scrolling banner.
   - Keep animations smooth and lively (twinkling lights, gentle sway, blinking nose, falling snow, glowing aura) AND honor requested durations (e.g., 10 seconds per icon with smooth fade-out / fade-in transitions!).
   - Keep total frame count efficient (<= 450 frames) by using sensible frame durations: e.g., `150–250ms` per frame (4–6 FPS) for gentle icon animations and `80–120ms` for smooth fade transitions. That easily covers 50–60+ second multi-icon sequences in ~250–350 frames and keeps the GIF well under 300 KB for Govee Home App!
   - For fade-out / fade-in transitions, scale every pixel's `(r, g, b)` by a brightness factor `0.0 -> 1.0` (so it fades cleanly to pure black `(0, 0, 0)` and back up into the next icon).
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
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    data = json.loads(text)
    title = str(data.get("title", "Custom Curtain Animation")).strip()[:80]
    code = str(data.get("code", "")).strip()
    if not code:
        raise ValueError("Gemini returned empty code")
    return title, code


def generate_animation_code(prompt: str, width: int, height: int) -> Tuple[str, str]:
    """Ask Gemini to write a Pillow animation script for the given prompt and LED grid."""
    client = _get_client()
    user_msg = (
        f"Target LED Curtain Grid: {width} pixels wide x {height} pixels high.\n"
        f"User Request:\n{prompt}\n\n"
        "Write crisp, recognizable pixel art designed specifically for this exact grid size. "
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
) -> Tuple[str, str]:
    """Ask Gemini to modify an existing animation script based on user feedback."""
    client = _get_client()
    user_msg = (
        f"Target LED Curtain Grid: {width} pixels wide x {height} pixels high.\n"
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
