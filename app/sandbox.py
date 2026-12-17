"""Sandboxed execution of Gemini-generated Pillow animation scripts."""

from __future__ import annotations

import ast
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image

ALLOWED_IMPORTS = {
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFilter",
    "PIL.ImageChops",
    "PIL.ImageEnhance",
    "math",
    "random",
    "colorsys",
    "itertools",
    "collections",
    "dataclasses",
    "typing",
}

BLOCKED_CALLS = {
    "eval",
    "exec",
    "compile",
    "open",
    "__import__",
    "input",
    "breakpoint",
    "getattr",
    "setattr",
    "delattr",
}


class SandboxError(RuntimeError):
    """Raised when generated code fails validation or execution."""


def validate_code(code: str) -> None:
    """Validate that generated Python code only uses safe imports and builtins."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise SandboxError(f"Syntax error in generated script: {exc}") from exc

    has_entrypoint = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "generate_frames":
            has_entrypoint = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if alias.name not in ALLOWED_IMPORTS and root not in ALLOWED_IMPORTS:
                    raise SandboxError(f"Disallowed import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root = mod.split(".")[0]
            if mod not in ALLOWED_IMPORTS and root not in ALLOWED_IMPORTS:
                raise SandboxError(f"Disallowed import from: {mod}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
                raise SandboxError(f"Disallowed builtin call: {node.func.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                if node.attr not in {"__init__", "__len__", "__iter__"}:
                    raise SandboxError(f"Disallowed dunder attribute access: {node.attr}")

    if not has_entrypoint:
        raise SandboxError("Generated script must define `def generate_frames(width: int, height: int):`")


RUNNER_TEMPLATE = r'''
import json
import sys
import traceback
from pathlib import Path
from PIL import Image

width = int(sys.argv[1])
height = int(sys.argv[2])
out_dir = Path(sys.argv[3])
script_path = Path(sys.argv[4])

code = script_path.read_text(encoding="utf-8")
ns = {}
exec(compile(code, str(script_path), "exec"), ns)

fn = ns.get("generate_frames")
if not callable(fn):
    raise RuntimeError("generate_frames(width, height) not found")

raw_frames = fn(width, height)
if not raw_frames or not isinstance(raw_frames, (list, tuple)):
    raise RuntimeError("generate_frames must return a non-empty list of (PIL.Image, duration_ms) tuples")

MAX_FRAMES = 600
if len(raw_frames) > MAX_FRAMES:
    raw_frames = raw_frames[:MAX_FRAMES]

pil_frames = []
durations = []
for idx, item in enumerate(raw_frames):
    if not isinstance(item, (list, tuple)) or len(item) != 2:
        raise RuntimeError(f"Frame {idx} must be a (PIL.Image, duration_ms) tuple")
    img, dur = item
    if not isinstance(img, Image.Image):
        raise RuntimeError(f"Frame {idx} image is not a PIL.Image")
    img = img.convert("RGB")
    if img.size != (width, height):
        img = img.resize((width, height), Image.Resampling.NEAREST)
    dur_ms = max(40, min(10000, int(dur)))
    pil_frames.append(img)
    durations.append(dur_ms)

# Build quantized frames for compact Govee-friendly GIF
native_path = out_dir / "native.gif"
scaled_path = out_dir / "scaled.gif"

def save_gif(frames, path, colors=128):
    # Quantize each frame cleanly with no dithering (keeps pure black #000000 crisp)
    qframes = [
        f.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        for f in frames
    ]
    qframes[0].save(
        path,
        save_all=True,
        append_images=qframes[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )

save_gif(pil_frames, native_path, colors=128)

# If native GIF is still > 650KB, re-quantize with fewer colors
if native_path.stat().st_size > 650_000:
    save_gif(pil_frames, native_path, colors=48)

scale = 5
scaled_frames = [
    f.resize((width * scale, height * scale), Image.Resampling.NEAREST)
    for f in pil_frames
]
save_gif(scaled_frames, scaled_path, colors=128)
if scaled_path.stat().st_size > 650_000:
    save_gif(scaled_frames, scaled_path, colors=48)

meta = {
    "width": width,
    "height": height,
    "frame_count": len(pil_frames),
    "total_duration_ms": sum(durations),
    "native_bytes": native_path.stat().st_size,
    "scaled_bytes": scaled_path.stat().st_size,
}
(out_dir / "render_meta.json").write_text(json.dumps(meta), encoding="utf-8")
'''


def render_animation(
    code: str,
    width: int,
    height: int,
    out_dir: Path,
    timeout_s: int = 20,
) -> dict[str, Any]:
    """Validate and execute generated script in a subprocess, producing native.gif & scaled.gif."""
    validate_code(code)
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="curtain-run-") as tmp:
        tmp_path = Path(tmp)
        script_path = tmp_path / "anim.py"
        runner_path = tmp_path / "runner.py"
        script_path.write_text(code, encoding="utf-8")
        runner_path.write_text(RUNNER_TEMPLATE, encoding="utf-8")

        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        try:
            proc = subprocess.run(
                [sys.executable, str(runner_path), str(width), str(height), str(out_dir), str(script_path)],
                capture_output=True,
                text=True,
                timeout=timeout_s,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise SandboxError(f"Animation script timed out after {timeout_s}s") from exc

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "Unknown error").strip()
            raise SandboxError(f"Animation script failed:\n{err[-1200:]}")

    meta_path = out_dir / "render_meta.json"
    if not meta_path.exists():
        raise SandboxError("Renderer did not produce metadata output")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def extract_preview_frames(gif_path: Path) -> dict[str, Any]:
    """Extract RGB pixel arrays and frame durations from native GIF for the LED canvas simulator."""
    frames_data: list[dict[str, Any]] = []
    with Image.open(gif_path) as im:
        width, height = im.size
        n_frames = getattr(im, "n_frames", 1)
        for i in range(n_frames):
            im.seek(i)
            dur = int(im.info.get("duration", 100)) or 100
            rgb = im.convert("RGB")
            # Pack as flat hex string RRGGBBRRGGBB... for compact JSON transport
            raw = rgb.tobytes().hex()
            frames_data.append({"d": dur, "p": raw})
    return {"width": width, "height": height, "frames": frames_data}
