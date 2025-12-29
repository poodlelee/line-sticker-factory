from __future__ import annotations

import base64
import os
import time
import shutil
import requests
from typing import List, Tuple, Optional
from fastapi import UploadFile

from ..config import Settings
from .image_utils import process_sticker_sheet, slice_grid_3x3

def _save_uploads(files: List[UploadFile], out_dir: str, prefix: str) -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for f in files:
        p = os.path.join(out_dir, f"{prefix}_{int(time.time())}_{f.filename}")
        with open(p, "wb") as w:
            shutil.copyfileobj(f.file, w)
        paths.append(p)
    return paths

def call_image_gen_api(
    settings: Settings,
    prompt: str,
    image_paths: List[str],
    timeout_sec: Optional[int] = None,
) -> bytes:
    """
    送 prompt + 參考圖給 IMAGE_GEN_API_URL，回傳產生的 PNG bytes。
    你現有 backend 就是用這種模式在呼叫 :contentReference[oaicite:9]{index=9}
    """
    timeout_sec = timeout_sec or settings.image_gen_timeout_sec
    files_payload: List[Tuple[str, Tuple[str, object, str]]] = []
    fhs = []
    try:
        for p in image_paths:
            fh = open(p, "rb")
            fhs.append(fh)
            files_payload.append(("files", (os.path.basename(p), fh, "image/png")))

        resp = requests.post(
            settings.image_gen_api_url,
            data={"prompt": prompt},
            files=files_payload,
            timeout=timeout_sec,
        )
        resp.raise_for_status()

        # 兼容兩種回傳：json base64 或直接 bytes
        ct = resp.headers.get("content-type", "")
        if "application/json" in ct:
            j = resp.json()
            b64 = None
            if "images_base64" in j and j["images_base64"]:
                b64 = j["images_base64"][0]
            elif "image_base64" in j:
                b64 = j["image_base64"]
            if not b64:
                raise RuntimeError("No image_base64 returned from image gen api")
            return base64.b64decode(b64)

        return resp.content
    finally:
        for fh in fhs:
            try:
                fh.close()
            except:
                pass

def generate_anchor_triptych(settings: Settings, prompt: str, files: List[UploadFile]) -> str:
    paths = _save_uploads(files, settings.temp_upload_dir, "anchor")
    png_bytes = call_image_gen_api(settings, prompt, paths, timeout_sec=120)
    out = os.path.join(settings.download_dir, f"anchor_triptych_{int(time.time())}.png")
    with open(out, "wb") as w:
        w.write(png_bytes)
    return out

def generate_sheet(settings: Settings, prompt: str, ref_files: List[UploadFile]) -> str:
    paths = _save_uploads(ref_files, settings.temp_upload_dir, "ref")
    png_bytes = call_image_gen_api(settings, prompt, paths, timeout_sec=240)
    out = os.path.join(settings.download_dir, f"sheet_{int(time.time())}.png")
    with open(out, "wb") as w:
        w.write(png_bytes)
    return out

def cut_sheet_to_stickers(settings: Settings, sheet_path: str) -> List[str]:
    out_dir = os.path.join(settings.data_dir, "workspace", "cut")
    os.makedirs(out_dir, exist_ok=True)
    return process_sticker_sheet(sheet_path, out_dir, f"cut_{int(time.time())}")

def slice_stability_grid(settings: Settings, grid_path: str) -> List[str]:
    out_dir = os.path.join(settings.data_dir, "workspace", "stability_refs")
    os.makedirs(out_dir, exist_ok=True)
    return slice_grid_3x3(grid_path, out_dir, f"stab_{int(time.time())}")
