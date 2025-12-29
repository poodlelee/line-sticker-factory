import sys
import time
import threading
import subprocess
from .sticker_factory.config import Settings   # ✅ 相對 import

def start_backend(s: Settings):
    # ✅ 關鍵：uvicorn 要載入 src.sticker_factory...
    subprocess.run([
        sys.executable, "-m", "uvicorn",
        "src.sticker_factory.api.backend:app",
        "--host", s.backend_host,
        "--port", str(s.backend_port),
    ], check=False)

def start_gradio(s: Settings):
    # ✅ 關鍵：用 src.sticker_factory...（不要用 sticker_factory...）
    from src.sticker_factory.ui.app import demo
    demo.queue().launch(
        server_name=s.gradio_host,
        server_port=s.gradio_port,
        share=s.gradio_share,
    )

if __name__ == "__main__":
    s = Settings()

    t = threading.Thread(target=start_backend, args=(s,), daemon=True)
    t.start()

    time.sleep(3)
    start_gradio(s)
