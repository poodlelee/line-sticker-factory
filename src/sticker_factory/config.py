import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

def _bool(v: str, default: bool = False) -> bool:
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "y", "on"}

@dataclass(frozen=True)
class Settings:
    # server
    backend_host: str = os.getenv("BACKEND_HOST", "127.0.0.1")
    backend_port: int = int(os.getenv("BACKEND_PORT", "8000"))
    gradio_host: str = os.getenv("GRADIO_HOST", "0.0.0.0")
    gradio_port: int = int(os.getenv("GRADIO_PORT", "7890"))
    gradio_share: bool = _bool(os.getenv("GRADIO_SHARE", "false"), False)

    # base dirs (runtime)
    data_dir: str = os.getenv("DATA_DIR", "./data")
    temp_upload_dir: str = os.getenv("TEMP_UPLOAD_DIR", "./data/uploads")
    download_dir: str = os.getenv("DOWNLOAD_DIR", "./data/downloads")
    user_data_dir: str = os.getenv("USER_DATA_DIR", "./data/user_profile_data")
    stats_db_path: str = os.getenv("STATS_DB_PATH", "./data/stats/stats.db")

    # ollama
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    ollama_model_name: str = os.getenv("OLLAMA_MODEL_NAME", "qwen2.5vl:7b")

    # image gen api (你的 backend 會去呼叫它 :contentReference[oaicite:5]{index=5})
    image_gen_api_url: str = os.getenv("IMAGE_GEN_API_URL", "http://127.0.0.1:7860/generate")
    image_gen_max_retries: int = int(os.getenv("IMAGE_GEN_MAX_RETRIES", "3"))
    image_gen_timeout_sec: int = int(os.getenv("IMAGE_GEN_TIMEOUT_SEC", "900"))

    # line login (for playwright uploader)
    line_email: str = os.getenv("LINE_EMAIL", "").strip()
    line_password: str = os.getenv("LINE_PASSWORD", "").strip()

    # playwright
    pw_user_data_dir: str = os.getenv("PW_USER_DATA_DIR", "./data/playwright_line_profile")
    pw_channel: str = os.getenv("PW_CHANNEL", "chrome")
    pw_headless: bool = _bool(os.getenv("PW_HEADLESS", "false"), False)

def ensure_dirs(s: Settings) -> None:
    os.makedirs(s.data_dir, exist_ok=True)
    os.makedirs(s.temp_upload_dir, exist_ok=True)
    os.makedirs(s.download_dir, exist_ok=True)
    os.makedirs(s.user_data_dir, exist_ok=True)
    os.makedirs(os.path.dirname(s.stats_db_path), exist_ok=True)
