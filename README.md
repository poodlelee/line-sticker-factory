# LINE Sticker Factory

Gradio + Backend API + Playwright automation pipeline  
for Gemini-based LINE sticker generation and upload.

## Features
- Prompt-driven sticker generation
- Phase 1/2/3 consistency workflow
- Gradio UI
- Playwright auto upload to LINE Creator

## Setup
```bash
conda create -n line-sticker python=3.10
conda activate line-sticker
pip install -r requirements.txt
python main.py
