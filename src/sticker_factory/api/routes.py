from __future__ import annotations

from fastapi import APIRouter, File, UploadFile, Form
from fastapi.responses import FileResponse, JSONResponse
from typing import List

from ..config import Settings, ensure_dirs
from ..services.pipeline import generate_anchor_triptych, generate_sheet

router = APIRouter()

@router.get("/health")
def health():
    return {"ok": True}

@router.post("/generate_anchor_triptych")
def api_generate_anchor_triptych(
    prompt: str = Form(...),
    files: List[UploadFile] = File(...),
):
    """
    你原本 backend.py 就有這支 endpoint :contentReference[oaicite:13]{index=13}
    """
    try:
        settings = Settings()
        ensure_dirs(settings)
        out_path = generate_anchor_triptych(settings, prompt, files)
        return FileResponse(out_path, media_type="image/png")
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@router.post("/generate_sticker_sheet")
def api_generate_sticker_sheet(
    prompt: str = Form(...),
    files: List[UploadFile] = File(...),
):
    """
    你的 Gradio 會呼叫這支來生成穩定圖與最終大圖 :contentReference[oaicite:14]{index=14}
    """
    try:
        settings = Settings()
        ensure_dirs(settings)
        out_path = generate_sheet(settings, prompt, files)
        return FileResponse(out_path, media_type="image/png")
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
