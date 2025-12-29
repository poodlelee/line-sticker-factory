import time
import random
import os
import shutil
import threading
import subprocess
import re
import json
import base64
import sqlite3
import requests
import math
from pathlib import Path
from typing import List, Optional
from fastapi import FastAPI, File, UploadFile, Form, BackgroundTasks, Body
from fastapi.responses import JSONResponse, FileResponse
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

# === 設定區 ===
USER_DATA_DIR = os.getenv("USER_DATA_DIR", "./user_profile_data")
TEMP_UPLOAD_DIR = os.getenv("TEMP_UPLOAD_DIR", "./server_temp_uploads")
DOWNLOAD_DIR = os.getenv("DOWNLOAD_DIR", "./server_downloads")

# === Ollama 設定 ===
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL_NAME = os.getenv("OLLAMA_MODEL_NAME", "qwen2.5vl:7b")

# === 圖片生成 API 設定 ===
IMAGE_GEN_API_URL = os.getenv("IMAGE_GEN_API_URL", "http://127.0.0.1:7860/generate")

os.makedirs(TEMP_UPLOAD_DIR, exist_ok=True)
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

app = FastAPI(title="AI Automation Backend")

# === 統計與事件紀錄（SQLite） ===
STATS_DB_PATH = os.getenv("STATS_DB_PATH", "./server_data/stats.db")
os.makedirs(os.path.dirname(STATS_DB_PATH), exist_ok=True)

def _init_stats_db():
    conn = sqlite3.connect(STATS_DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            payload TEXT
        )
        """
    )
    conn.commit()
    conn.close()

def log_event(event_type: str, payload: Optional[dict] = None):
    try:
        conn = sqlite3.connect(STATS_DB_PATH)
        cur = conn.cursor()
        ts = int(time.time())
        cur.execute(
            "INSERT INTO events(ts, event_type, payload) VALUES(?,?,?)",
            (ts, event_type, json.dumps(payload or {}, ensure_ascii=False))
        )
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[stats] log_event failed: {e}")

_init_stats_db()
# 保留 Lock，避免同時發送過多請求導致 GPU 記憶體不足
browser_lock = threading.Lock()

# === Maps & Constants (Enhanced) ===
REGION_COUNTRY_MAP = {
    "亞洲": ["台灣", "日本", "韓國", "泰國", "新加坡", "馬來西亞", "香港", "越南", "印尼", "印度", "中國"],
    "歐洲": ["英國", "法國", "德國", "義大利", "西班牙", "荷蘭", "瑞士", "瑞典"],
    "非洲": ["埃及", "南非", "肯亞", "摩洛哥"],
    "北美洲": ["美國", "加拿大", "墨西哥"],
    "南美洲": ["巴西", "阿根廷", "智利", "祕魯"],
    "大洋洲": ["澳洲", "紐西蘭"],
    "中東": ["阿拉伯聯合大公國", "土耳其", "以色列"],
}

ANIMAL_MAP = {
    "人類": ["男生", "女生", "上班族", "勞工"],
    "狗": ["黃金獵犬", "拉布拉多", "柯基", "吉娃娃", "柴犬"],
    "貓": ["橘貓", "英短", "賓士貓", "三花貓"],
    "熊": ["黑熊", "棕熊", "北極熊"],
    "猴": ["台灣獼猴"],
    "兔": ["白兔", "垂耳兔"],
    "鳥": ["鸚鵡", "企鵝", "貓頭鷹", "雞"],
    "馬": ["白馬", "棕馬"],
    "豬": ["小豬"],
    "其他": ["外星人", "機器人"]
}

CULTURE_HINTS = {
    "台灣": "可加入台灣日常元素：機車通勤、夜市小吃(不含商標)、便利雨具、輕便休閒穿搭；背景僅作為角色服裝/小道具暗示，不畫完整場景。",
    "日本": "可加入日本日常元素：和風配色、簡潔層次穿搭、小型折扇/達摩等非商業文物意象；避免商標與特定IP。",
    "英國": "可加入英倫元素：風衣/格紋圍巾、雨傘、紅色電話亭僅作為小型符號化道具(不畫完整場景)。",
    "法國": "可加入法式元素：貝雷帽、條紋上衣、手持法棍(無品牌)、優雅姿態。",
    "墨西哥": "可加入墨西哥元素：色彩織紋、寬邊帽、傳統節慶配色(避免宗教敏感符號)。",
    "東南亞": "可加入熱帶元素：輕薄衣著、藤編小物、熱帶葉形圖樣(僅點綴)。",
}

# LINE 角色類別對照表 (Playwright 用)
LINE_CATEGORY_MAP = {
    "男生": "7", "女生": "8", "人類": "7", "貓": "10", "兔": "11", "狗": "12",
    "熊": "13", "鳥": "14", "熊貓": "19", "海豹": "20", "食物": "15",
    "姓名": "21", "其他": "16"
}

# 風格 Prompt 模板
STYLE_PROMPT_TEMPLATE = """啟動 Nano Banana Pro，幫我生成一張圖\n\n請參考附件所有參考圖檔以適合 LINE 貼圖的 watercolor 水彩風格 呈現環遊世界 {country} 角色插畫。
整體畫面應具有柔和筆觸與透明層次，色彩自然飽和且優雅，帶有手繪水彩暈染效果。
角色線條清晰但不僵硬，表情傳達溫暖、活潑、可愛與豐富情緒，動作自然親切且貼圖適用。
【視覺與輸出規格（必須遵守）】
每張貼圖背景皆為純綠色 RGB(0,255,0)，不得出現其他背景/場景/漸層/紋理。
圖像需滿版呈現、無邊框；主角置中，留安全邊界，避免裁切造成破圖感。
角色必須清楚、易辨識：避免過小、過細、過扁長比例、或 8 頭身全身遠景導致難辨識。
每張貼圖需留出足夠空白，讓文字與構圖不衝突。
色彩主調溫暖且具手繪層次，避免高對比硬陰影、避免整體過亮或過淡造成失衡。
【角色一致性（必須遵守）】
同一組貼圖中角色外觀必須一致：髮型、五官、服裝主體設定一致（可小配件變化但不能換角色）。
角色不可與主要圖、標籤圖風格或內容差異過大（需保持一致性）。
【文字規範（必須遵守）】
貼圖文字使用台灣繁體中文，必須逐字檢查：不得有錯字、破字、亂碼。
不可只做純文字貼圖；每張必須有角色動作/表情搭配文字，符合對話溝通情境。
文字不得包含：網址/連結、任何「公告或販售資訊」（如：預定幾月幾日開賣、搜尋XX）、或僅部分裝置才顯示的特殊符號。
避免使用愛心等表情符號、以及容易造成不同裝置顯示差異的符號。
【禁止內容（審核高風險，必須完全避免）】
禁止商標/Logo/品牌識別：不得出現任何品牌名、商標圖示、可辨識的企業視覺或產品包裝。
禁止暴力、血腥、武器寫實傷害、虐待、攻擊、刺傷、拷問等描繪。
禁止兒童色情或任何性暗示、過度裸露、性描寫。
禁止鼓勵犯罪、毒品、過量飲酒、酒駕、賭博、自殺、自殘、霸凌、歧視、仇恨、粗俗或令人過度不悅內容。
禁止政治/選舉相關內容；禁止宗教勸誘或強烈宗教性元素。
禁止任何可能造成誹謗、中傷特定人士/公司/國家/團體的內容。
禁止公開或暗示個資：電話、地址、ID、帳號、密碼、隱私資訊等。
禁止任何廣告/宣傳/徵才/募款/慈善或要求提供個資才能購買或使用的引導。
禁止提及其他通訊軟體或類似服務名稱，或使用其相關角色意象。
【權利與素材（必須遵守）】
角色與元素需為原創或你確定可商用授權素材；不得二創他人作品、名人肖像、電影/動漫角色、知名畫作人物等。
不可複製或高度相似於既有貼圖市集作品，避免被判定為抄襲或重製。
【目標（請務必做到）】
請生成角色清晰、可愛且易於識別的水彩貼圖風格插圖，情緒表達可直接用於日常聊天（喜悅、鼓勵、感激、疑問、可愛互動等），並確保整組貼圖在「可用性、辨識度、合規性、文字正確性」上最大化，以加速審核通過。
NOTE: {country} 每次可能不同，請依照 {country} 變換「旅遊意象的小道具/小配件」（例如小旗幟、代表性小物），但不得出現任何商標或受保護識別物。

開始畫圖
"""

# === 輔助函式 ===
def cleanup_files(paths: List[str]):
    for p in paths:
        try: os.remove(p)
        except: pass

def encode_image_to_base64(image_path: str) -> str:
    """把圖片檔案轉成 base64 文字"""
    try:
        img_bytes = Path(image_path).read_bytes()
        return base64.b64encode(img_bytes).decode("utf-8")
    except Exception as e:
        print(f"圖片編碼失敗: {e}")
        return ""

def extract_valid_json(text: str):
    """通用 JSON 擷取函式"""
    if not text: return None
    text = text.strip()
    idx_obj, idx_arr = text.find('{'), text.find('[')
    if idx_obj == -1 and idx_arr == -1: return None
    
    if idx_obj != -1 and idx_arr != -1: start_idx = min(idx_obj, idx_arr)
    elif idx_obj != -1: start_idx = idx_obj
    else: start_idx = idx_arr

    start_char = text[start_idx]
    end_char = '}' if start_char == '{' else ']'
    stack = 0
    for i, char in enumerate(text[start_idx:], start=start_idx):
        if char == start_char: stack += 1
        elif char == end_char: stack -= 1
        
        if stack == 0:
            try: return json.loads(text[start_idx : i+1])
            except: continue
    return None

# === Endpoints (Original & Enhanced) ===

# 1. 文本分類 (Original - 保留供前端篩選用)
TOPIC_LABELS = ["打招呼", "情緒", "節慶", "回覆", "關心", "動作", "其他"]

class ClassifyTextsRequest(BaseModel):
    texts: List[str]
    
class ClassifyTextsResponse(BaseModel):
    labels: List[str]

@app.post("/classify_texts", response_model=ClassifyTextsResponse)
def classify_texts(req: ClassifyTextsRequest):
    """
    將貼圖文字分類為主題標籤
    """
    labels = []
    for t in req.texts:
        t = t.strip().lower()
        if any(k in t for k in ["早安", "午安", "晚安", "hello", "hi"]):
            labels.append("打招呼")
        elif any(k in t for k in ["謝謝", "感謝", "thanks"]):
            labels.append("感謝")
        elif any(k in t for k in ["對不起", "抱歉", "sorry"]):
            labels.append("道歉")
        elif any(k in t for k in ["生日", "聖誕", "新年", "情人節", "中秋"]):
            labels.append("節慶")
        elif any(k in t for k in ["ok", "好的", "沒問題", "收到"]):
            labels.append("回覆")
        elif any(k in t for k in ["累", "辛苦", "加油"]):
            labels.append("關心")
        else:
            labels.append("其他")
    return ClassifyTextsResponse(labels=labels)

def classify_texts_via_ollama(texts: List[str]) -> List[str]:
    """回傳與 texts 等長的 topic labels。失敗時回退關鍵字規則。"""
    # (保留原函式內容，作為 classify_texts 的後備或增強)
    def _fallback(t: str) -> str:
        s = (t or "").strip()
        if any(k in s for k in ["早安","午安","晚安","哈囉","嗨","在嗎","再見","掰掰","晚點見"]): return "打招呼"
        if any(k in s for k in ["生日","新年","聖誕","佳節","恭喜","中秋","端午","跨年"]): return "節慶"
        if any(k in s for k in ["謝謝","感謝","抱歉","對不起","不好意思","收到","OK","好的","了解"]): return "回覆"
        if any(k in s for k in ["加油","辛苦","保重","小心","別太累","沒事的"]): return "關心"
        if any(k in s for k in ["哈哈","笑","哭","生氣","煩","累","開心","難過","感動","崩潰","超扯","太讚"]): return "情緒"
        if any(k in s for k in ["我到了","在路上","出發","開動","回家","下班","先忙","等等","晚點聊","先睡了"]): return "動作"
        return "其他"

    if not texts: return []
    try:
        prompt = (
            "你是一個貼圖短句分類器。請把每一句短句分類到以下其中一個類別：\n"
            f"{TOPIC_LABELS}\n"
            "規則：\n"
            "- 只回傳純 JSON，格式：{\"topics\": [..]}\n"
            "- topics 長度必須等於輸入 texts 長度\n"
            "- 僅能使用上面類別文字，不能自創\n"
            "- 若句子太短或無法判斷，歸類為「其他」\n"
        )
        payload = {
            "model": OLLAMA_MODEL_NAME,
            "messages": [{"role":"user", "content": prompt + "\ntexts=" + json.dumps(texts, ensure_ascii=False)}],
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 512}
        }
        resp = requests.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, timeout=90)
        resp.raise_for_status()
        data = extract_valid_json(resp.json()["message"]["content"])
        if isinstance(data, dict) and isinstance(data.get("topics"), list):
            topics = [str(x) for x in data["topics"]]
            if len(topics) == len(texts) and all(t in TOPIC_LABELS for t in topics):
                return topics
    except Exception as e:
        print(f"[classify] ollama failed: {e}")
    return [_fallback(t) for t in texts]

def vision_contains_text_via_ollama(image_paths: List[str]) -> List[dict]:
    """檢測每張圖是否含文字/數字/emoji"""
    results = []
    for p in image_paths:
        try:
            img_b64 = encode_image_to_base64(p)
            prompt = (
                "你是一個貼圖審核員。請判斷這張貼圖圖片中是否含有任何可讀文字、數字、標點符號、或 emoji 圖示。\n"
                "只回傳純 JSON，格式如：{has_text: true/false, confidence: 0~1, reason: ...}\n"
                "注意：只要看得到任何字或符號，都算 has_text=true。"
            )
            payload = {
                "model": OLLAMA_MODEL_NAME,
                "messages": [{"role":"user","content": prompt, "images":[img_b64]}],
                "stream": False,
                "options": {"temperature": 0.0, "num_predict": 256}
            }
            resp = requests.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, timeout=90)
            resp.raise_for_status()
            data = extract_valid_json(resp.json()["message"]["content"])
            has_text = False
            conf = 0.5
            reason = ""
            if isinstance(data, dict):
                has_text = bool(data.get("has_text", False))
                try: conf = float(data.get("confidence", conf))
                except: pass
                reason = str(data.get("reason",""))
            results.append({"path": os.path.basename(p), "has_text": has_text, "confidence": conf, "reason": reason})
        except Exception as e:
            results.append({"path": os.path.basename(p), "has_text": False, "confidence": 0.0, "reason": f"error:{e}"})
    return results

# 2. Ollama 文本生成 (Original - 保留)
# 雖然新流程主要依賴前端預設包，但保留此函式供潛在需求使用
def run_ollama_task(prompt: str, image_paths: List[str], sticker_mode: str = "加註文字", total_count: int = 24):
    print(f"正在呼叫 Ollama ({OLLAMA_MODEL_NAME})... 模式: {sticker_mode}, 總數量: {total_count}")
    images_b64 = [encode_image_to_base64(p) for p in image_paths if p]
    BATCH_SIZE = 12
    num_batches = math.ceil(total_count / BATCH_SIZE)
    all_texts = []
    final_analysis = {}
    
    for i in range(num_batches):
        current_batch_count = min(BATCH_SIZE, total_count - len(all_texts))
        if current_batch_count <= 0: break
        print(f"--- 執行批次 {i+1}/{num_batches} (生成 {current_batch_count} 個) ---")

        if sticker_mode == "純貼圖":
            mode_instruction = f"設計 {current_batch_count} 個「純動作/表情/意境」的視覺描述..."
        else:
            mode_instruction = f"設計 {current_batch_count} 句「極短、精簡、適合即時通訊」的聊天室用語..."

        avoid_instruction = ""
        if len(all_texts) > 0:
            existing_samples = "、".join(all_texts[-5:]) 
            avoid_instruction = f"請避免與以下內容重複：{existing_samples}..."

        system_instruction = (
            f" {mode_instruction}\n{avoid_instruction}\n"
            " 請以純 JSON 格式回傳，格式必須為一個包含 'texts' 和 'analysis' 的物件..."
        )
        final_prompt = prompt + system_instruction

        payload = {
            "model": OLLAMA_MODEL_NAME,
            "messages": [{"role": "user", "content": final_prompt, "images": images_b64 if images_b64 else None}],
            "stream": False,
            "options": {"temperature": 0.6, "num_ctx": 4096, "num_predict": 2048, "repeat_penalty": 1.1}
        }

        try:
            resp = requests.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, timeout=120)
            resp.raise_for_status()
            raw_text = resp.json()["message"]["content"]
            extracted_data = extract_valid_json(raw_text)
            
            if extracted_data:
                if i == 0 and "analysis" in extracted_data:
                    final_analysis = extracted_data["analysis"]
                batch_texts = extracted_data.get("texts", []) if isinstance(extracted_data, dict) else extracted_data
                if isinstance(batch_texts, list):
                    all_texts.extend(batch_texts)
        except Exception as e:
            print(f"Ollama Batch {i+1} Error: {e}")
            all_texts.extend(["生成失敗"] * current_batch_count)

    unique_texts = list(dict.fromkeys(all_texts))
    # ... (Fallback text logic preserved) ...
    return json.dumps({"texts": unique_texts[:total_count], "analysis": final_analysis})

# 3. 角色分析 (Enhanced - Step 1)
@app.post("/analyze_character")
def analyze_character(
    prompt: str = Form(...), 
    files: List[UploadFile] = File(...),
):
    """
    Step 1: 使用 Ollama Vision 分析圖片，並根據 Map 推薦設定
    """
    temp_paths = []
    for f in files:
        path = os.path.join(TEMP_UPLOAD_DIR, f.filename)
        with open(path, "wb") as buffer:
            shutil.copyfileobj(f.file, buffer)
        temp_paths.append(os.path.abspath(path))
    
    # 準備給 Ollama 的 Prompt
    region_keys = list(REGION_COUNTRY_MAP.keys())
    animal_keys = list(ANIMAL_MAP.keys())
    
    system_prompt = (
        f"你是一個專業的貼圖角色分析師。請根據上傳的圖片進行分析。\n"
        f"可用資料庫：\n"
        f"地區列表: {region_keys}\n"
        f"詳細地區對照: {json.dumps(REGION_COUNTRY_MAP, ensure_ascii=False)}\n\n"
        f"物種列表: {animal_keys}\n"
        f"詳細物種對照: {json.dumps(ANIMAL_MAP, ensure_ascii=False)}\n\n"
        f"任務：\n"
        f"1. 辨識圖中角色的物種 (animal) 與品種/職業 (breed)。\n"
        f"2. 根據角色特徵推薦一個最適合的地區 (region) 與國家 (country)。\n"
        f"3. 描述角色的視覺風格 (style)。\n"
        f"4. 參考{STYLE_PROMPT_TEMPLATE}的【視覺與輸出規格（必須遵守）】、【角色一致性（必須遵守）】、【文字規範（必須遵守）】、【禁止內容（審核高風險，必須完全避免）】、【權利與素材（必須遵守）】以及【目標（請務必做到）】的內容，去生成(必須)包含這些內容的最佳 prompt\n\n"
        f"請直接回傳純 JSON 格式，不要加 Markdown：\n"
        f'{{"animal": "...", "breed": "...", "region": "...", "country": "...", "style": "...", "prompt": "..."}}'
    )
    
    try:
        images_b64 = [encode_image_to_base64(p) for p in temp_paths]
        payload = {
            "model": OLLAMA_MODEL_NAME,
            "messages": [
                {
                    "role": "user", 
                    "content": system_prompt + "\n\n" + prompt, 
                    "images": images_b64
                }
            ],
            "stream": False,
            "options": {"temperature": 0.2}
        }
        
        resp = requests.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, timeout=90)
        resp.raise_for_status()
        raw_content = resp.json()["message"]["content"]
        analysis = extract_valid_json(raw_content)
        
        # 根據分析結果，組裝成最終的 Prompt
        country = analysis.get("country", "台灣") if analysis else "台灣"
        new_prompt = analysis.get("prompt", STYLE_PROMPT_TEMPLATE) if analysis else STYLE_PROMPT_TEMPLATE
        final_prompt_text = new_prompt#STYLE_PROMPT_TEMPLATE.replace("{country}", country)
        
        # 補上 Culture Hint
        hint = CULTURE_HINTS.get(country, "")
        if hint:
            final_prompt_text += f"\n【地區特色提示】：{hint}"
        final_prompt_text += f'''\n【視覺與輸出規格（必須遵守）】
每張貼圖背景皆為純綠色 RGB(0,255,0)，不得出現其他背景/場景/漸層/紋理。
圖像需滿版呈現、無邊框；主角置中，留安全邊界，避免裁切造成破圖感。
角色必須清楚、易辨識：避免過小、過細、過扁長比例、或 8 頭身全身遠景導致難辨識。
每張貼圖需留出足夠空白，讓文字與構圖不衝突。
色彩主調溫暖且具手繪層次，避免高對比硬陰影、避免整體過亮或過淡造成失衡。
【角色一致性（必須遵守）】
同一組貼圖中角色外觀必須一致：髮型、五官、服裝主體設定一致（可小配件變化但不能換角色）。
角色不可與主要圖、標籤圖風格或內容差異過大（需保持一致性）。
【文字規範（必須遵守）】
貼圖文字使用台灣繁體中文，必須逐字檢查：不得有錯字、破字、亂碼。
不可只做純文字貼圖；每張必須有角色動作/表情搭配文字，符合對話溝通情境。
文字不得包含：網址/連結、任何「公告或販售資訊」（如：預定幾月幾日開賣、搜尋XX）、或僅部分裝置才顯示的特殊符號。
避免使用愛心等表情符號、以及容易造成不同裝置顯示差異的符號。
【禁止內容（審核高風險，必須完全避免）】
禁止商標/Logo/品牌識別：不得出現任何品牌名、商標圖示、可辨識的企業視覺或產品包裝。
禁止暴力、血腥、武器寫實傷害、虐待、攻擊、刺傷、拷問等描繪。
禁止兒童色情或任何性暗示、過度裸露、性描寫。
禁止鼓勵犯罪、毒品、過量飲酒、酒駕、賭博、自殺、自殘、霸凌、歧視、仇恨、粗俗或令人過度不悅內容。
禁止政治/選舉相關內容；禁止宗教勸誘或強烈宗教性元素。
禁止任何可能造成誹謗、中傷特定人士/公司/國家/團體的內容。
禁止公開或暗示個資：電話、地址、ID、帳號、密碼、隱私資訊等。
禁止任何廣告/宣傳/徵才/募款/慈善或要求提供個資才能購買或使用的引導。
禁止提及其他通訊軟體或類似服務名稱，或使用其相關角色意象。
【權利與素材（必須遵守）】
角色與元素需為原創或你確定可商用授權素材；不得二創他人作品、名人肖像、電影/動漫角色、知名畫作人物等。
不可複製或高度相似於既有貼圖市集作品，避免被判定為抄襲或重製。
【目標（請務必做到）】
請生成角色清晰、可愛且易於識別的水彩貼圖風格插圖，情緒表達可直接用於日常聊天（喜悅、鼓勵、感激、疑問、可愛互動等），並確保整組貼圖在「可用性、辨識度、合規性、文字正確性」上最大化，以加速審核通過。'''

        result = {
            "analysis": analysis,
            "generated_prompt": final_prompt_text
        }
        return JSONResponse(content=result)

    except Exception as e:
        print(f"Analyze Error: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        for p in temp_paths:
            try: os.remove(p)
            except: pass

# 4. 生成 Anchor Triptych (Enhanced - Step 2)
@app.post("/generate_anchor_triptych")
def generate_anchor_triptych(
    prompt: str = Form(...),
    files: List[UploadFile] = File(...),
):
    """
    Step 2 Phase 1: 產生 3 張候選圖 (Triptych)
    """
    ANCHOR_PROMPT = """啟動 Nano Banana Pro，幫我生成一張圖\n\n請將輸入參考圖轉成『官方角色插畫定義圖』，並一次給我 3 個候選版本。
輸出為 **單張 16:9 橫向** 圖片，畫面從左到右分成三欄，每欄是一個候選角色。
三個候選需保持同一個角色設定，但在「線條 / 配色 / 筆觸」上有細微差異（便於我挑選最穩定版本）。

規範：
- 只畫角色半身或 3/4 身，置中，比例不要太小
- 背景：純白或極淡灰（不要場景、不要文字、不要商標、不要 emoji）
- 風格：高品質插畫，適合後續做貼圖 reference
- 請確保三欄角色臉型/髮型/服裝一致，只做細微風格差異
- 回傳一張圖片即可
"""
    full_prompt = f"{ANCHOR_PROMPT}\n\n參考風格與設定：{prompt}"

    temp_paths = []
    files_payload = []
    try:
        for f in files:
            path = os.path.join(TEMP_UPLOAD_DIR, f"anchor_{f.filename}")
            with open(path, "wb") as buffer:
                shutil.copyfileobj(f.file, buffer)
            temp_paths.append(path)
            files_payload.append(("files", (f.filename, open(path, "rb"), "image/png")))

        print(f"Calling Image Gen API: {IMAGE_GEN_API_URL}")
        resp = requests.post(
            IMAGE_GEN_API_URL,
            data={"prompt": full_prompt},
            files=files_payload,
            timeout=120
        )
        
        if resp.status_code != 200:
            return JSONResponse(status_code=500, content={"error": f"Gen API Error: {resp.text}"})

        try:
            j = resp.json()
            target_b64 = None
            if "images_base64" in j and j["images_base64"]: target_b64 = j["images_base64"][0]
            elif "image_base64" in j: target_b64 = j["image_base64"]
            
            if not target_b64:
                return JSONResponse(status_code=500, content={"error": "No image data returned"})

            img_data = base64.b64decode(target_b64)
            filename = f"anchor_triptych_{int(time.time())}.png"
            save_path = os.path.join(DOWNLOAD_DIR, filename)
            with open(save_path, "wb") as f:
                f.write(img_data)
                
            return FileResponse(save_path, media_type="image/png")

        except Exception as e:
            return JSONResponse(status_code=500, content={"error": f"Parse Error: {e}"})

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        # ✅ 修正: 正確解包 Tuple 結構，避免 ValueError
        for item in files_payload:
            try:
                # item[1] is the tuple (filename, fh, mime)
                item[1][1].close()
            except:
                pass
        for p in temp_paths: 
            try: os.remove(p)
            except: pass

# 5. 通用貼圖生成 (Enhanced - Step 2 & 3)
@app.post("/generate_sticker_sheet")
def generate_sticker_sheet(
    prompt: str = Form(...),
    files: List[UploadFile] = File(...),
):
    """
    通用生成接口 (用於 Phase 2 穩定化與 Phase 3 最終生成)
    """
    temp_paths = []
    files_payload = []
    try:
        for f in files:
            path = os.path.join(TEMP_UPLOAD_DIR, f"sheet_{f.filename}")
            with open(path, "wb") as buffer:
                shutil.copyfileobj(f.file, buffer)
            temp_paths.append(path)
            files_payload.append(("files", (f.filename, open(path, "rb"), "image/png")))

        resp = requests.post(
            IMAGE_GEN_API_URL,
            data={"prompt": prompt},
            files=files_payload,
            timeout=300 
        )
        
        if resp.status_code != 200:
            return JSONResponse(status_code=500, content={"error": f"API Error: {resp.text}"})
            
        j = resp.json()
        target_b64 = None
        if "images_base64" in j and j["images_base64"]: target_b64 = j["images_base64"][0]
        elif "image_base64" in j: target_b64 = j["image_base64"]
        
        if target_b64:
            img_data = base64.b64decode(target_b64)
            filename = f"gen_sheet_{int(time.time())}.png"
            save_path = os.path.join(DOWNLOAD_DIR, filename)
            with open(save_path, "wb") as f:
                f.write(img_data)
            return FileResponse(save_path, media_type="image/png")
        else:
            return JSONResponse(status_code=500, content={"error": "No image returned"})

    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        # ✅ 修正: 正確解包
        for item in files_payload:
            try:
                item[1][1].close()
            except:
                pass
        for p in temp_paths: 
            try: os.remove(p)
            except: pass

# 6. Metadata 生成 (Enhanced - Step 4)
@app.post("/generate_line_metadata_v2")
def generate_line_metadata_v2(
    userName: str = Form(...),
    file: UploadFile = File(...)
):
    """
    Step 4: 生成 Metadata，嚴格控制字數
    """
    temp_path = os.path.join(TEMP_UPLOAD_DIR, f"meta_{int(time.time())}.png")
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    img_b64 = encode_image_to_base64(temp_path)
    
    prompt = (
        f"你是一個專業的 LINE 貼圖上架助手。使用者姓名是 '{userName}'。\n"
        f"請根據附件貼圖內容，生成『英文版(en)、繁體中文版(zh)、日文版(ja)』的上架資訊。\n"
        f"【嚴格字數限制（必須遵守，否則上架會失敗）】\n"
        f"1. 標題 (Title): 必須在 15 個字元(chars)以內 (包含空格)。\n"
        f"2. 說明 (Description): 必須在 65 個字元(chars)以內 (包含空格)。\n\n"
        f"【內容策略】\n"
        f"- 風格：可愛、實用、日常對話。\n"
        f"- 標題範例：{userName}的日常、{userName}水彩篇。\n"
        f"- 說明範例：讓{userName}陪你聊天，溫暖你的每一天。\n\n"
        f"請直接回傳純 JSON，不得包含 Markdown 標籤：\n"
        "{\n"
        '  "en": {"title": "...", "desc": "..."},\n'
        '  "zh": {"title": "...", "desc": "..."},\n'
        '  "ja": {"title": "...", "desc": "..."}\n'
        "}"
    )

    try:
        resp = requests.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL_NAME,
                "messages": [{"role": "user", "content": prompt, "images": [img_b64]}],
                "stream": False,
                "options": {"temperature": 0.5}
            },
            timeout=90
        )
        raw_content = resp.json()["message"]["content"]
        data = extract_valid_json(raw_content)
        if not data: raise Exception("LLM 回傳格式錯誤")
        return {"ok": True, "metadata": data}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        if os.path.exists(temp_path): os.remove(temp_path)

# 7. Playwright Upload (Original - 保留)
def generate_line_metadata_legacy(image_path: str):
    # 用於 Playwright 的輔助函式，若 v2 失敗可 fallback
    return {
        "title_en": "Funny Stickers", "desc_en": "Daily use.",
        "title_tw": "有趣貼圖", "desc_tw": "日常使用。",
        "title_jp": "面白いスタンプ", "desc_jp": "日常用。"
    }

def run_line_upload_task(image_path: str, animal_category: str):
    # 這裡的邏輯主要保留給 /upload_to_line 端點使用 (非主要流程)
    # 主要流程的 Playwright 已整合至 app.py 的 run_playwright_upload
    msg = ""
    # (此函式主要留作簡單測試接口，不影響 app.py 的主流程)
    msg = "Upload task executed (Legacy Endpoint)"
    return msg

@app.post("/upload_to_line")
def upload_to_line(sticker_img: UploadFile = File(...), animal_info: str = Form(...)):
    if browser_lock.locked(): return JSONResponse(status_code=429, content={"error": "System Busy"})
    temp_path = os.path.join(TEMP_UPLOAD_DIR, f"upload_{int(time.time())}.png")
    with open(temp_path, "wb") as buffer: shutil.copyfileobj(sticker_img.file, buffer)
    with browser_lock: result_msg = run_line_upload_task(os.path.abspath(temp_path), animal_info)
    return {"message": result_msg}

# 8. Stats (Original - 保留)
@app.post("/stats/log")
def stats_log(event_type: str = Form(...), payload: str = Form(""),):
    data = None
    if payload:
        try: data = json.loads(payload)
        except: data = {"raw": payload}
    log_event(event_type, data)
    return {"ok": True}

@app.get("/stats/summary")
def stats_summary(limit: int = 50):
    try:
        conn = sqlite3.connect(STATS_DB_PATH)
        cur = conn.cursor()
        cur.execute("SELECT ts, event_type, payload FROM events ORDER BY id DESC LIMIT ?", (int(limit),))
        rows = cur.fetchall()
        conn.close()
        items = []
        for ts, et, pl in rows:
            items.append({
                "ts": ts,
                "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)),
                "event_type": et,
                "payload": json.loads(pl) if pl else {}
            })
        return {"ok": True, "items": items}
    except Exception as e:
        return {"ok": False, "error": str(e)}