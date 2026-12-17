"""FastAPI application for Govee Curtain GIF Studio."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.calibration import CALIBRATION_SCRIPTS
from app.generator import (
    fix_animation_code,
    generate_animation_code,
    refine_animation_code,
)
from app.sandbox import SandboxError, extract_preview_frames, render_animation

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
ANIM_DIR = DATA_DIR / "animations"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

PRESETS = [
    {"id": "H70B3", "name": "Curtain Lights 2 (H70B3)", "width": 20, "height": 26},
    {"id": "H70B1", "name": "Curtain Lights 1 (H70B1)", "width": 20, "height": 26},
    {"id": "H70BC", "name": "Curtain Lights Pro (H70BC)", "width": 30, "height": 32},
    {"id": "H70B3x2", "name": "Curtain Lights 2 (2x Spliced)", "width": 40, "height": 26},
]

app = FastAPI(title="Govee Curtain GIF Studio", version="0.2.0")


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=2000)
    width: int = Field(default=20, ge=8, le=80)
    height: int = Field(default=26, ge=8, le=80)
    safe_bottom_row: Optional[int] = Field(default=16, ge=8, le=80)


class RefineRequest(BaseModel):
    instruction: str = Field(..., min_length=2, max_length=2000)
    safe_bottom_row: Optional[int] = Field(default=None, ge=8, le=80)


class RunCodeRequest(BaseModel):
    title: str = Field(default="Custom Script", max_length=80)
    code: str = Field(..., min_length=10, max_length=40000)
    width: int = Field(default=20, ge=8, le=80)
    height: int = Field(default=26, ge=8, le=80)


class CalibrationRequest(BaseModel):
    width: int = Field(default=20, ge=8, le=80)
    height: int = Field(default=26, ge=8, le=80)


def _anim_path(anim_id: str) -> Path:
    if not anim_id or "/" in anim_id or "\\" in anim_id or ".." in anim_id:
        raise HTTPException(status_code=400, detail="Invalid animation ID")
    return ANIM_DIR / anim_id


def _load_meta(anim_dir: Path) -> dict[str, Any]:
    meta_file = anim_dir / "meta.json"
    if not meta_file.exists():
        raise HTTPException(status_code=404, detail="Animation not found")
    return json.loads(meta_file.read_text(encoding="utf-8"))


def _render_with_autoheal(code: str, title: str, width: int, height: int, out_dir: Path) -> tuple[str, str, dict[str, Any]]:
    try:
        render_meta = render_animation(code, width, height, out_dir)
        return title, code, render_meta
    except SandboxError as first_err:
        try:
            fixed_title, fixed_code = fix_animation_code(code, str(first_err), width, height)
            render_meta = render_animation(fixed_code, width, height, out_dir)
            return fixed_title or title, fixed_code, render_meta
        except Exception as second_err:
            raise HTTPException(status_code=422, detail=f"Failed to render animation: {second_err}") from second_err


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/presets")
def get_presets() -> dict[str, Any]:
    return {"presets": PRESETS}


@app.get("/api/animations")
def list_animations() -> dict[str, Any]:
    ANIM_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for child in ANIM_DIR.iterdir():
        meta_file = child / "meta.json"
        if child.is_dir() and meta_file.exists():
            try:
                items.append(json.loads(meta_file.read_text(encoding="utf-8")))
            except Exception:
                continue
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return {"animations": items}


@app.get("/api/animations/{anim_id}")
def get_animation(anim_id: str) -> dict[str, Any]:
    anim_dir = _anim_path(anim_id)
    meta = _load_meta(anim_dir)
    code = (anim_dir / "anim.py").read_text(encoding="utf-8") if (anim_dir / "anim.py").exists() else ""
    preview = extract_preview_frames(anim_dir / "native.gif")
    return {"meta": meta, "code": code, "preview": preview}


@app.get("/api/animations/{anim_id}/gif")
def download_gif(anim_id: str, scale: int = Query(default=1, ge=1, le=5)) -> FileResponse:
    anim_dir = _anim_path(anim_id)
    meta = _load_meta(anim_dir)
    filename = "scaled.gif" if scale >= 5 else "native.gif"
    gif_path = anim_dir / filename
    if not gif_path.exists():
        raise HTTPException(status_code=404, detail="GIF file not found")
    safe_title = "".join(c if c.isalnum() or c in "-_" else "_" for c in meta.get("title", anim_id)).strip("_") or anim_id
    dl_name = f"{safe_title}_{meta['width']}x{meta['height']}{'_5x' if scale >= 5 else ''}.gif"
    return FileResponse(
        path=gif_path,
        media_type="image/gif",
        filename=dl_name,
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/api/calibration/{kind}")
def api_calibration(kind: str, req: CalibrationRequest) -> dict[str, Any]:
    spec = CALIBRATION_SCRIPTS.get(kind)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown calibration kind: {kind}")

    ANIM_DIR.mkdir(parents=True, exist_ok=True)
    anim_id = f"cal-{kind}-{req.width}x{req.height}"
    anim_dir = ANIM_DIR / anim_id

    try:
        render_meta = render_animation(spec["code"], req.width, req.height, anim_dir)
    except SandboxError as exc:
        shutil.rmtree(anim_dir, ignore_errors=True)
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    meta = {
        "id": anim_id,
        "title": spec["title"],
        "prompt": spec["description"],
        "history": [spec["description"]],
        "created_at": datetime.now(timezone.utc).isoformat(),
        **render_meta,
    }
    (anim_dir / "anim.py").write_text(spec["code"], encoding="utf-8")
    (anim_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    preview = extract_preview_frames(anim_dir / "native.gif")
    return {"meta": meta, "code": spec["code"], "preview": preview}


@app.post("/api/generate")
def api_generate(req: GenerateRequest) -> dict[str, Any]:
    ANIM_DIR.mkdir(parents=True, exist_ok=True)
    anim_id = uuid.uuid4().hex[:10]
    anim_dir = ANIM_DIR / anim_id

    try:
        title, code = generate_animation_code(req.prompt, req.width, req.height, req.safe_bottom_row)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini generation failed: {exc}") from exc

    try:
        title, code, render_meta = _render_with_autoheal(code, title, req.width, req.height, anim_dir)
    except HTTPException:
        shutil.rmtree(anim_dir, ignore_errors=True)
        raise

    meta = {
        "id": anim_id,
        "title": title,
        "prompt": req.prompt,
        "safe_bottom_row": req.safe_bottom_row,
        "history": [req.prompt],
        "created_at": datetime.now(timezone.utc).isoformat(),
        **render_meta,
    }
    (anim_dir / "anim.py").write_text(code, encoding="utf-8")
    (anim_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    preview = extract_preview_frames(anim_dir / "native.gif")
    return {"meta": meta, "code": code, "preview": preview}


@app.post("/api/animations/{anim_id}/refine")
def api_refine(anim_id: str, req: RefineRequest) -> dict[str, Any]:
    anim_dir = _anim_path(anim_id)
    old_meta = _load_meta(anim_dir)
    old_code = (anim_dir / "anim.py").read_text(encoding="utf-8")
    width = int(old_meta["width"])
    height = int(old_meta["height"])
    safe_row = req.safe_bottom_row if req.safe_bottom_row is not None else old_meta.get("safe_bottom_row")

    try:
        title, code = refine_animation_code(old_code, old_meta.get("title", ""), req.instruction, width, height, safe_row)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini refinement failed: {exc}") from exc

    title, code, render_meta = _render_with_autoheal(code, title, width, height, anim_dir)
    history = list(old_meta.get("history", [])) + [req.instruction]
    meta = {
        **old_meta,
        "title": title,
        "safe_bottom_row": safe_row,
        "history": history,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        **render_meta,
    }
    (anim_dir / "anim.py").write_text(code, encoding="utf-8")
    (anim_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    preview = extract_preview_frames(anim_dir / "native.gif")
    return {"meta": meta, "code": code, "preview": preview}


@app.post("/api/run-code")
def api_run_code(req: RunCodeRequest) -> dict[str, Any]:
    ANIM_DIR.mkdir(parents=True, exist_ok=True)
    anim_id = uuid.uuid4().hex[:10]
    anim_dir = ANIM_DIR / anim_id
    try:
        render_meta = render_animation(req.code, req.width, req.height, anim_dir)
    except SandboxError as exc:
        shutil.rmtree(anim_dir, ignore_errors=True)
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    meta = {
        "id": anim_id,
        "title": req.title,
        "prompt": "(custom Python script)",
        "history": ["(custom Python script)"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        **render_meta,
    }
    (anim_dir / "anim.py").write_text(req.code, encoding="utf-8")
    (anim_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    preview = extract_preview_frames(anim_dir / "native.gif")
    return {"meta": meta, "code": req.code, "preview": preview}


@app.delete("/api/animations/{anim_id}")
def delete_animation(anim_id: str) -> JSONResponse:
    anim_dir = _anim_path(anim_id)
    if anim_dir.exists():
        shutil.rmtree(anim_dir)
    return JSONResponse({"deleted": anim_id})


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.json")
def manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")
