from __future__ import annotations

import cv2
import numpy as np
from PIL import Image
import os


# 為了相容 app.py 的 import，保留此變數
REMBG_MODELS = ["VFX-ChromaKey"] 

def vfx_chroma_key(img_np):
    """
    【核心演算法】VFX 級綠幕去背 - 處理大圖的 RGB(0,255,0)
    """
    img_float = img_np.astype(np.float32) / 255.0
    b, g, r = cv2.split(img_float)

    # --- 步驟 1: Despill (去溢色) ---
    rb_avg = (r + b) / 2.0
    g_despill = np.minimum(g, rb_avg) 
    img_despilled = cv2.merge((b, g_despill, r))

    # --- 步驟 2: 計算 Alpha Mask (Keying) ---
    key_color_dist = g - np.maximum(r, b)
    key_start = 0.05  
    key_end = 0.15
    mask = (key_color_dist - key_start) / (key_end - key_start)
    alpha = 1.0 - np.clip(mask, 0, 1)

    # --- 步驟 3: 邊緣修飾 ---
    alpha = cv2.GaussianBlur(alpha, (3, 3), 0)
    
    alpha_uint8 = (alpha * 255).astype(np.uint8)
    img_despilled_uint8 = (img_despilled * 255).astype(np.uint8)

    b_d, g_d, r_d = cv2.split(img_despilled_uint8)
    output_bgra = cv2.merge((b_d, g_d, r_d, alpha_uint8))
    
    return output_bgra, alpha_uint8

def remove_white_bg_strategy(img_bgra):
    """
    【新增策略】分析小圖背景：
    1. 如果偵測 (1,1) 是透明 (Alpha=0)，則略過。
    2. 如果偵測 (1,1) 是純白 (RGB 255)，則執行外圍泛洪去背 (FloodFill)。
    """
    h, w = img_bgra.shape[:2]
    if h < 2 or w < 2: return img_bgra

    # 取得座標 (1,1) 的像素 (順序是 BGRA)
    pixel = img_bgra[1, 1]
    b, g, r, a = int(pixel[0]), int(pixel[1]), int(pixel[2]), int(pixel[3])

    # 策略 2: 如果已經是透明，則略過不處理
    if a == 0:
        return img_bgra

    # 策略 1: 如果是純白 (容許小誤差，設定 > 250)
    if r >= 250 and g >= 250 and b >= 250:
        # 使用 FloodFill (泛洪填充) 來抓取「與邊緣相連」的白色區域
        # 這樣可以避免誤刪角色內部的白色 (如眼白、白色衣服)
        flood_mask = np.zeros((h + 2, w + 2), np.uint8)
        img_bgr = img_bgra[:, :, :3].copy()
        
        # 從四個角落作為種子點進行填充
        seeds = [(0, 0), (w-1, 0), (0, h-1), (w-1, h-1)]
        for seed in seeds:
            cv2.floodFill(img_bgr, flood_mask, seed, (0, 0, 0), 
                          (5, 5, 5), (5, 5, 5), 
                          flags=8 | cv2.FLOODFILL_MASK_ONLY | (255 << 8))
        
        # 取得填充區域的遮罩
        background_mask = flood_mask[1:-1, 1:-1]
        
        # 將外圍白色區域的 Alpha 設為 0
        res_bgra = img_bgra.copy()
        res_bgra[background_mask == 255, 3] = 0
        return res_bgra

    return img_bgra

def sort_contours_grid(cnts, threshold_factor=0.5):
    """智慧排序：由上到下，左到右"""
    bounding_boxes = [cv2.boundingRect(c) for c in cnts]
    if not bounding_boxes: return []
    
    cnts_boxes = sorted(zip(cnts, bounding_boxes), key=lambda b: b[1][1])
    
    rows = []
    current_row = []
    last_y = cnts_boxes[0][1][1]
    row_threshold = cnts_boxes[0][1][3] * threshold_factor

    for cnt, bbox in cnts_boxes:
        x, y, w, h = bbox
        if abs(y - last_y) > row_threshold:
            current_row.sort(key=lambda k: k[1][0])
            rows.extend([item[0] for item in current_row])
            current_row = []
            last_y = y
        current_row.append((cnt, bbox))
    
    current_row.sort(key=lambda k: k[1][0])
    rows.extend([item[0] for item in current_row])
    return rows

def smart_auto_crop(img_bgr, target_count=12):
    """智慧裁切引擎"""
    full_bgra, alpha_mask = vfx_chroma_key(img_bgr)
    
    kernel_trials = [5, 9, 13, 17, 21, 25, 35, 45, 55]
    trial_results = {}
    
    for k_size in kernel_trials:
        kernel = np.ones((k_size, k_size), np.uint8)
        dilated_mask = cv2.dilate(alpha_mask, kernel, iterations=2)
        contours, _ = cv2.findContours(dilated_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        img_area = img_bgr.shape[0] * img_bgr.shape[1]
        min_area = img_area * 0.001
        valid_contours = [c for c in contours if cv2.contourArea(c) > min_area]
        
        count = len(valid_contours)
        trial_results[k_size] = {'count': count, 'cnts': valid_contours}
        if count == target_count and k_size > 5: break
            
    best_k = None
    min_diff = 999
    for k, res in trial_results.items():
        diff = abs(target_count - res['count'])
        if diff < min_diff:
            min_diff = diff
            best_k = k
        elif diff == min_diff:
            if best_k is None or k < best_k: best_k = k

    if best_k is None: return [], full_bgra

    final_cnts = trial_results[best_k]['cnts']
    sorted_cnts = sort_contours_grid(final_cnts)
    return sorted_cnts, full_bgra

def slice_grid_3x3(image_path, output_dir, session_id):
    """
    專門用於 Phase 2：將 3x3 的穩定化參考圖切割成 9 張小圖
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
        
    img = Image.open(image_path).convert("RGBA")
    w, h = img.size
    
    # 假設是 3x3 均分
    cols, rows = 3, 3
    cell_w = w // cols
    cell_h = h // rows
    
    saved_paths = []
    
    for r in range(rows):
        for c in range(cols):
            left = c * cell_w
            upper = r * cell_h
            right = left + cell_w
            lower = upper + cell_h
            
            # 簡單防呆
            if right > w: right = w
            if lower > h: lower = h
            
            crop = img.crop((left, upper, right, lower))
            
            # 稍微內縮一點避免切到格線 (Optional, 這裡設 5px)
            inset = 5
            if crop.width > inset*2 and crop.height > inset*2:
                crop = crop.crop((inset, inset, crop.width-inset, crop.height-inset))
            
            idx = r * cols + c + 1
            filename = f"{session_id}_ref_{idx}.png"
            out_path = os.path.join(output_dir, filename)
            crop.save(out_path)
            saved_paths.append(out_path)
            
    return saved_paths

def process_sticker_sheet(image_path, output_dir, session_id, rembg_model=None):
    """
    主入口函式：整合綠幕去背與白色背景偵測去背策略
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    print(f"Processing: {image_path}")
    img_bgr = cv2.imread(image_path)
    if img_bgr is None: return []

    # 第一階段：智慧裁切與綠幕去背 (這部分維持您原有的核心功能)
    sorted_cnts, full_bgra = smart_auto_crop(img_bgr, target_count=12)

    saved_paths = []
    TARGET_WIDTH = 370
    TARGET_HEIGHT = 320
    
    for i, contour in enumerate(sorted_cnts):
        x, y, w, h = cv2.boundingRect(contour)
        
        # 適度擴張裁切範圍
        pad = 10
        x_p = max(0, x - pad)
        y_p = max(0, y - pad)
        w_p = min(img_bgr.shape[1] - x_p, w + 2*pad)
        h_p = min(img_bgr.shape[0] - y_p, h + 2*pad)
        
        # 取得初步去完綠幕的貼圖 (BGRA 格式)
        crop_roi = full_bgra[y_p:y_p+h_p, x_p:x_p+w_p]

        # --- 新增策略：白色背景偵測與去背 ---
        h_roi, w_roi = crop_roi.shape[:2]
        
        # 採樣四個角落的畫素 [B, G, R, A]
        corners = [
            crop_roi[0, 0], 
            crop_roi[0, w_roi-1], 
            crop_roi[h_roi-1, 0], 
            crop_roi[h_roi-1, w_roi-1]
        ]
        
        need_white_removal = False
        for p in corners:
            # 策略 1: 偵測背景畫素是否為純白 RGB(255,255,255) 且 Alpha 頻道大於 0 (表示非透明)
            if p[0] == 255 and p[1] == 255 and p[2] == 255 and p[3] > 0:
                need_white_removal = True
                break
            # 策略 2: 如果偵測到 Alpha 為 0，則視為已去背，維持 False 略過不處理
        
        if need_white_removal:
            # 執行純白去背：分離頻道並建立純白遮罩
            b, g, r, a = cv2.split(crop_roi)
            # 找出所有 RGB 均為 255 的位置
            white_mask = (b == 255) & (g == 255) & (r == 255)
            # 將這些位置的 Alpha 設為 0 (透明)
            a[white_mask] = 0
            crop_roi = cv2.merge((b, g, r, a))
        # --- 策略處理結束 ---

        # 轉換為 PIL 影像進行標準化縮放
        pil_img = Image.fromarray(cv2.cvtColor(crop_roi, cv2.COLOR_BGRA2RGBA))
        
        w_ratio = TARGET_WIDTH / pil_img.width
        h_ratio = TARGET_HEIGHT / pil_img.height
        scale = min(w_ratio, h_ratio)
        
        new_w = int(pil_img.width * scale)
        new_h = int(pil_img.height * scale)
        
        if new_w <= 0 or new_h <= 0: continue

        resized_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
        
        # 建立最終透明畫布並置中
        final_canvas = Image.new("RGBA", (TARGET_WIDTH, TARGET_HEIGHT), (0, 0, 0, 0))
        paste_x = (TARGET_WIDTH - new_w) // 2
        paste_y = (TARGET_HEIGHT - new_h) // 2
        final_canvas.paste(resized_img, (paste_x, paste_y))
        
        filename = f"{session_id}_sticker_{i+1:02d}.png"
        save_path = os.path.join(output_dir, filename)
        final_canvas.save(save_path, "PNG")
        saved_paths.append(save_path)

    return saved_paths


def validate_sticker_image(
    image_path: str,
    expected_size=(370, 320),
    max_bytes: int = 1024 * 1024,
    require_transparency: bool = True,
    min_safe_margin_px: int = 5,
    max_green_ratio: float = 0.003,
):
    """
    回傳 (ok: bool, issues: List[str], stats: dict)
    - expected_size: 370x320
    - max_bytes: 預設 1MB（可在上層調整）
    - require_transparency: 需有透明背景（alpha != 255 的像素）
    - min_safe_margin_px: 角色非透明像素距離邊界至少 N px，避免裁切破圖感
    - max_green_ratio: 殘留綠幕像素比例上限（只計 alpha>0 區域）
    """
    issues = []
    stats = {}
    if not os.path.exists(image_path):
        return False, [f"missing:{image_path}"], stats

    try:
        file_bytes = os.path.getsize(image_path)
        stats["file_bytes"] = file_bytes
        if file_bytes > max_bytes:
            issues.append(f"file_too_large>{max_bytes}B")

        im = Image.open(image_path).convert("RGBA")
        w, h = im.size
        stats["size"] = [w, h]
        if (w, h) != tuple(expected_size):
            issues.append(f"size_mismatch:{w}x{h}")

        arr = np.array(im)
        alpha = arr[:, :, 3]
        non_transparent = alpha > 0
        non_transparent_count = int(non_transparent.sum())
        stats["non_transparent_px"] = non_transparent_count

        if require_transparency:
            # 要求至少有一些透明像素
            transparent_ratio = float((alpha < 255).sum()) / float(alpha.size)
            stats["transparent_ratio"] = transparent_ratio
            if transparent_ratio < 0.01:
                issues.append("no_transparency_or_too_low")

        # Safe margin: bounding box of non-transparent pixels
        ys, xs = np.where(non_transparent)
        if len(xs) == 0 or len(ys) == 0:
            issues.append("empty_alpha")
        else:
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            stats["bbox"] = [x0, y0, x1, y1]
            if x0 < min_safe_margin_px or y0 < min_safe_margin_px or (w - 1 - x1) < min_safe_margin_px or (h - 1 - y1) < min_safe_margin_px:
                issues.append(f"bbox_too_close_to_edge<{min_safe_margin_px}px")

        # Green residue ratio
        rgb = arr[:, :, :3]
        # approximate green screen: G high, R/B low
        g = rgb[:, :, 1]
        r = rgb[:, :, 0]
        b = rgb[:, :, 2]
        green_mask = (g > 240) & (r < 30) & (b < 30) & non_transparent
        green_ratio = float(green_mask.sum()) / float(max(non_transparent_count, 1))
        stats["green_ratio"] = green_ratio
        if green_ratio > max_green_ratio:
            issues.append(f"green_residue_ratio>{max_green_ratio}")
    except Exception as e:
        issues.append(f"error:{e}")

    return (len(issues) == 0), issues, stats
