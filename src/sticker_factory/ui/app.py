from __future__ import annotations

import os
import json
import time
import zipfile
import shutil
from typing import List, Dict

import gradio as gr
import requests
from PIL import Image

from ..config import Settings
from ..services.image_utils import process_sticker_sheet, slice_grid_3x3

def _api_base(s: Settings) -> str:
    return f"http://{s.backend_host}:{s.backend_port}"

def load_preset_packs() -> Dict[str, List[str]]:
    # 建議把你原本 app.py 的 PRESET_PACKS 搬到 assets/preset_packs.json :contentReference[oaicite:19]{index=19}
    path = os.path.join("assets", "preset_packs.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    # fallback: minimal
    return {"日常用語篇": ["早安（微笑揮手）", "謝謝（鞠躬感謝）", "辛苦了（關心點頭）"]}

def create_ui() -> gr.Blocks:
    s = Settings()
    API_BASE = _api_base(s)
    TEMP_WORK_DIR = os.path.join(s.data_dir, "workspace")
    os.makedirs(TEMP_WORK_DIR, exist_ok=True)

    PRESET_PACKS = load_preset_packs()
    pack_names = list(PRESET_PACKS.keys())

    def api_generate_sheet(ref_paths: List[str], prompt: str) -> str:
        url = f"{API_BASE}/generate_sticker_sheet"
        files = [("files", open(p, "rb")) for p in ref_paths]
        try:
            res = requests.post(url, data={"prompt": prompt}, files=files, timeout=240)
            res.raise_for_status()
            out = os.path.join(TEMP_WORK_DIR, f"sheet_{int(time.time())}.png")
            with open(out, "wb") as f:
                f.write(res.content)
            return out
        finally:
            for _, fh in files:
                try: fh.close()
                except: pass

    def local_cut(sheet_path: str) -> List[str]:
        out_dir = os.path.join(TEMP_WORK_DIR, "cut")
        return process_sticker_sheet(sheet_path, out_dir, f"cut_{int(time.time())}")

    def pack_zip(sticker_paths: List[str]) -> str:
        out_zip = os.path.join(s.data_dir, "downloads", f"LINE_Stickers_{int(time.time())}.zip")
        os.makedirs(os.path.dirname(out_zip), exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for p in sticker_paths:
                z.write(p, arcname=os.path.basename(p))
        return out_zip

    with gr.Blocks(title="LINE Sticker AI Studio (Productized)") as demo:
        gr.Markdown("# LINE Sticker AI Studio")

        with gr.Row():
            ref_imgs = gr.File(label="上傳參考圖（可多張）", file_count="multiple", type="filepath")
            prompt = gr.Textbox(label="Prompt", lines=8, value="請生成一張包含12個貼圖的大圖(3欄x4列)，背景純綠 RGB(0,255,0)。")

        with gr.Row():
            pack = gr.Dropdown(label="預設語句包", choices=pack_names, value=pack_names[0] if pack_names else None)
            gen_btn = gr.Button("生成大圖")
            cut_btn = gr.Button("切割貼圖")
            zip_btn = gr.Button("打包 ZIP")

        sheet_img = gr.Image(label="生成的大圖", type="filepath")
        gallery = gr.Gallery(label="切割後貼圖", columns=4, height="auto", object_fit="contain")
        zip_file = gr.File(label="ZIP 下載", type="filepath")

        state_sheet = gr.State(None)
        state_cut = gr.State([])

        def on_generate(ref_paths, prompt_text, pack_name):
            refs = ref_paths or []
            if not refs:
                return None, None
            # （可選）把 pack 的短句塞到 prompt 裡：你原本 app.py 有類似做法 :contentReference[oaicite:20]{index=20}
            texts = PRESET_PACKS.get(pack_name, [])
            full_prompt = prompt_text + "\n" + "本次語句：" + "、".join(texts[:12])
            out = api_generate_sheet(refs, full_prompt)
            return out, out

        def on_cut(sheet_path):
            if not sheet_path:
                return [], []
            cut_paths = local_cut(sheet_path)
            return cut_paths, cut_paths

        def on_zip(cut_paths):
            if not cut_paths:
                return None
            out = pack_zip(cut_paths)
            return out

        gen_btn.click(on_generate, [ref_imgs, prompt, pack], [sheet_img, state_sheet])
        cut_btn.click(on_cut, [state_sheet], [gallery, state_cut])
        zip_btn.click(on_zip, [state_cut], [zip_file])

    return demo

demo = create_ui()
