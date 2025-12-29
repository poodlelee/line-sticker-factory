import subprocess
import time
import threading
import os
import sys

def start_backend():
    print("🚀 正在啟動後端伺服器 (FastAPI)...")
    # 使用 uvicorn 啟動 backend.app
    subprocess.run([sys.executable, "-m", "uvicorn", "backend:app", "--host", "127.0.0.1", "--port", "8000"])

def start_zrok(port):
    """(選擇性) 啟動 zrok 通道"""
    print(f"🌍 正在建立 zrok 通道 (Port {port})...")
    # 這裡請替換成您的 zrok 指令，或確保環境變數已設定
    try:
        cmd = ["zrok", "share", "public", f"http://localhost:{port}", "--headless"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        while True:
            line = proc.stdout.readline()
            if "https://" in line:
                print(f"✅ Zrok URL: {line.strip()}")
            if not line: break
    except Exception as e:
        print(f"❌ Zrok 啟動失敗: {e}")

if __name__ == "__main__":
    # 1. 在執行緒中啟動後端
    backend_thread = threading.Thread(target=start_backend, daemon=True)
    backend_thread.start()
    
    # 等待後端啟動
    time.sleep(5)
    
    # 2. 啟動 Gradio (前端)
    print("🎨 正在啟動 Gradio 前端...")
    # 直接匯入 app 並啟動，這樣可以共用 process
    from app import demo
    
    # 啟動 zrok 給 Gradio (Port 7860)
    zrok_thread = threading.Thread(target=start_zrok, args=(7890,), daemon=True)
    zrok_thread.start()

    demo.queue().launch(server_name="0.0.0.0", server_port=7890, share=True)