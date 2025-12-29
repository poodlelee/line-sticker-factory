import os
import re
import json
import time
import shutil
import zipfile
import threading
from typing import List

import requests
import gradio as gr
from dotenv import load_dotenv
from PIL import Image
from playwright.sync_api import sync_playwright

# 引入本地工具 (請確保 image_utils.py 存在且包含 slice_grid_3x3, process_sticker_sheet)
from image_utils import process_sticker_sheet, slice_grid_3x3

# ============================================================
# 1. Environment / Config
# ============================================================
load_dotenv()

API_BASE = os.getenv(
    "API_BASE",
    f"http://{os.getenv('BACKEND_HOST', '127.0.0.1')}:{os.getenv('BACKEND_PORT', '8000')}"
)

TEMP_WORK_DIR = "./gradio_workspace"
os.makedirs(TEMP_WORK_DIR, exist_ok=True)

# LINE 登入資訊
LOGIN_EMAIL = os.environ.get("LINE_EMAIL", "").strip()
LOGIN_PASSWORD = os.environ.get("LINE_PASSWORD", "").strip()
COPYRIGHT_TEXT = "©DreamMaker Creative Studio"

# 選項常數
COUNT_CHOICES = ["12 張", "24 張", "36 張", "48 張", "60 張"]
PRICE_TIERS = [
    ("NT$ 30 (L1)", "1"),
    ("NT$ 60 (L2)", "2"),
    ("NT$ 90 (L3)", "3"),
    ("NT$ 120 (L4)", "4"),
    ("NT$ 150 (L5)", "5")
]

# 預設語句包
PRESET_PACKS = {
    # --- 原有設定 (保持不變) ---
    "日常用語篇": ["早安（精神飽滿微笑、輕輕揮手打招呼）", "晚安（雙手合十放胸前、溫柔微笑道晚安）", "謝謝（雙手捧臉、害羞感謝貌）（不要畫愛心）", "不客氣（單手揮揮、親切大方微笑）", "對不起（雙手合十微微低頭、誠懇道歉貌）", "沒問題（單手比 OK 手勢、自信微笑）", "好的（點頭微笑、雙手自然放胸前）", "收到了（單手比讚、表情安心可靠）", "拜託（雙手合十、眼神誠懇請求貌）", "辛苦了（單手輕拍肩膀安慰、溫柔關心）", "OK（雙手豎起大拇指、肯定笑容）", "等等（單手手掌向前示意、溫和提醒）"],
    "打招呼篇": ["Hello（開朗揮手、親切笑容）", "Hi（俏皮招手、輕快表情）", "早安（伸懶腰精神貌、迎接新的一天）", "午安（端著餐盤意象、溫馨微笑）", "晚安（輕揮手、放鬆溫柔表情）", "你好（雙手自然放前、親切微笑）", "吃飽沒（關心詢問貌、手指向餐桌意象）", "好久不見（驚喜微笑、雙手微張）", "初次見面（微微鞠躬、禮貌微笑）", "歡迎（雙手向外展開、熱情迎接）", "有空嗎（探頭構圖、好奇詢問表情）", "掰掰（開心揮手道別、依依不捨笑容）"],
    "節慶祝福篇": ["新年快樂（喜氣笑容、雙手抱拳祝賀）（不要中國風服裝）", "恭喜發財（開心祝賀貌、雙手捧紅包意象）", "生日快樂（蛋糕與蠟燭意象、溫馨祝福）", "聖誕快樂（聖誕氣氛、圍巾穿搭、溫暖微笑）", "情人節快樂（雙手比手指愛心、甜美祝福）", "中秋快樂（月亮與月餅意象、團圓笑容）", "母親節快樂（溫柔微笑、雙手抱花意象）", "父親節快樂（比讚致意、感謝祝福表情）", "端午安康（粽子與龍舟背景、健康祝福）", "萬聖節快樂（可愛南瓜意象、俏皮表情）", "Happy New Year（煙火背景、開心揮手）", "紅包拿來（俏皮伸手、可愛討紅包表情）"],
    "回應篇": ["真的假的（睜大眼睛、驚訝狐疑貌）", "笑死（摀嘴大笑、肩膀微抖）", "確?（歪頭皺眉、半信半疑表情）", "好喔（點頭微笑、隨和回應）", "??（頭上問號意象、困惑表情）", "!!!（驚嚇張口、雙手微張）", "無言（扶額嘆氣、無奈表情）", "傻眼（眼神呆住、嘴巴微張）", "厲害（雙手比讚、佩服表情）", "佩服（雙手合十、崇拜點頭）", "+1（單手舉起食指、認同表情）", "路過（輕快走過構圖、低調微笑）"],
    "即時回覆・聊天節奏篇": ["知道了（點頭微笑、表情可靠）", "等等我（小跑步姿勢、輕揮手示意）", "馬上來（舉手回應、動作俐落）", "在忙中（一手拿手機、一手比暫停手勢）", "晚點回你（溫柔提醒、手指時鐘意象）", "我看看（低頭專注滑手機、思考貌）", "先這樣（輕揮手、結束話題表情）", "收到啦（單手比讚、輕鬆笑容）", "再說再說（雙手擺擺、隨和表情）", "可以（肯定點頭、微笑）", "不急不急（雙手向下安撫、溫柔笑）", "慢慢來（手勢放慢、體貼關心貌）"],
    "情緒反應・氣氛用語篇": ["哈哈（開懷微笑、肩膀微抖）", "嘿嘿（偷笑表情、手遮嘴）", "唉呀（輕拍額頭、小失誤感）", "好吧（無奈但接受、攤手表情）", "也是啦（點頭認同、理解貌）", "真的耶（眼睛一亮、恍然大悟）", "好像是（歪頭思考、保留態度）", "我懂我懂（連續點頭、同理表情）", "好感動（雙手放胸前、溫柔感）", "太誇張（睜大眼睛、驚訝貌）", "嚇一跳（身體微後仰、吃驚表情）", "鬆一口氣（深呼吸、放鬆微笑）"],
    "關心叮嚀・貼心用語篇": ["還好嗎（關心眼神、微微前傾）", "記得吃飯（手指向餐桌、叮嚀笑容）", "別太累（溫柔安撫、輕拍肩膀）", "慢慢來就好（雙手向下、放鬆手勢）", "有需要跟我說（親切點頭、可靠感）", "我在（穩定站姿、安心微笑）", "別擔心（雙手安撫、溫柔眼神）", "先休息一下（指向椅子、體貼提醒）", "照顧好自己（單手比1、叮嚀貌）", "今天辛苦了（微彎身、感謝致意）", "加油喔（握拳小加油、鼓勵笑容）", "陪你一起（站在旁邊構圖、支持感）"],
    "可愛吐槽・輕鬆互動篇": ["你又來了（無奈笑、搖頭）", "真的很會（半佩服半吐槽表情）", "太扯了啦（睜大眼睛、誇張驚訝）", "我也是醉了（扶額苦笑）", "好啦好啦（安撫對方、敷衍式微笑）", "不要鬧（手掌向前、哭笑不得）", "給你一個讚（單手比讚、調侃笑）", "你說了算（攤手、隨你表情）", "算你厲害（指向對方、佩服貌）", "我不行了（笑到沒力、扶腰）", "快笑死（摀嘴大笑、身體前傾）", "路過圍觀（站在一旁探頭、吃瓜表情）"],
    "媽媽族群（溫馨叮嚀・照顧型）": ["早安喔（溫柔微笑、輕揮手）", "晚安囉（雙手合十、關心眼神）", "吃飽沒（關心詢問、手指餐桌意象）", "記得多喝水（手拿水杯提醒）（不出現保健品）", "天氣變冷了（抱著外套、貼心叮嚀）", "慢慢來沒關係（雙手向下安撫）", "辛苦你了（輕拍肩膀、感謝表情）", "別太累（心疼眼神、微微前傾）", "注意安全喔（關心叮嚀）（不要工地安全帽）", "有吃就好（安心微笑、體貼感）", "媽媽在（站在旁邊、可靠溫暖）", "乖乖喔（慈祥微笑、手指比1叮嚀）"],
    "可愛族群（撒嬌・療癒系）": ["早安呀（伸懶腰、元氣笑）", "晚安安（抱枕、瞇眼微笑）", "好喔～（點頭晃腦）", "等等我啦（小跑步、揮手）", "嘿嘿（偷笑、手遮嘴）", "哈哈哈（大笑、身體前傾）", "嗚嗚（委屈表情、眼睛水汪汪）", "耶～（雙手舉高、開心跳）", "不可以嗎（歪頭撒嬌貌）", "好累喔（攤在桌上、沒力感）", "我來啦（開心探頭構圖）", "抱一下（雙手張開）（不畫實體擁抱）"],
    "長輩族群（穩重・關懷型）": ["早安（站姿端正、親切微笑）", "晚安（合十道晚安、平靜表情）", "你好（點頭致意）", "吃飯了嗎（關心詢問、家常感）", "身體要顧好（叮嚀眼神）（不出現藥品）", "慢慢來（穩定手勢、不急）", "平安就好（雙手放胸前、祝福感）", "辛苦了（微彎身致意）", "多保重（關心叮嚀、溫和表情）", "謝謝你（誠懇微笑）", "不客氣（大方回應）", "改天再聊（輕揮手、從容道別）"],
    "年輕族群（聊天節奏・網路感）": ["早（懶洋洋揮手）", "晚安啦（滑手機、準備睡）", "OK（單手比 OK、俐落）", "好喔（隨和點頭）", "真的假的（睜大眼、吃驚）", "笑死（摀嘴大笑）", "??（滿臉問號）", "!!!（驚嚇表情）", "無言（扶額、翻白眼）", "傻眼（眼神呆住）", "+1（舉手認同）", "路過（低調走過、吃瓜感）"],
    "台式日常嘴砲篇（偏好笑）": ["熬早啦（揉眼睛打哈欠、勉強微笑）", "吃飽未（手摸肚子、關心探頭）", "稍等一下（手掌向前、表情無奈）", "耶袂睏喔（眼睛睜大、硬撐貌）", "作伙來去（招手向前、揪團表情）", "我請客啦（拍胸脯、豪氣貌）", "你是在衝啥（歪頭狐疑、皺眉）", "有影嘸（瞇眼懷疑、手遮眼）", "麥騙啦（手指左右搖、半笑半疑）", "叫我第一名（得意叉腰、鼻子微翹）", "好康逗相報（偷偷招手、小聲分享貌）", "誰放屁（摀鼻子、嫌棄又想笑）"],
    "台語情緒反應篇（聊天室超實用）": ["好膽麥走（指著對方、挑釁笑）", "你哪會按呢（扶額嘆氣、無奈）", "真正㗎古錐（雙手捧臉、被萌到）", "煙斗擱漂丿（歪嘴自信、帥氣姿勢）", "水啦水啦（連續比讚、佩服）", "水㗎哪一朵花（眼睛發亮、誇張讚嘆）", "地震喔!?（站不穩、驚嚇表情）", "緊來走（拉人動作、著急貌）", "笑一个啦（手比相機、鼓勵微笑）", "愛哭擱愛笑（一半哭一半笑、表情切換）", "我中獎啦（雙手舉高、超開心）", "阿彌陀佛（雙手合十、鬆一口氣）"],
    "台式揪團＋生活互動篇": ["緊來緊來（雙手快速招手、熱情）", "你欲去叨位（歪頭詢問、好奇）", "作伙吃啦（指向餐桌、開心邀請）", "我呼你請（笑咪咪、再度請客）", "你袂食啥（皺眉想菜單、貼心感）", "先等等我（小跑步、回頭揮手）", "我來處理（捲袖子、自信）", "交給我啦（拍胸口、可靠表情）", "你慢慢來（手勢放慢、安撫）", "有影啦（點頭肯定、認真臉）", "歹勢啦（抓頭不好意思）", "改天再講（揮手道別、輕鬆）"],
    "台語嘴賤可愛篇（年輕人愛）": ["你真白目（翻白眼、又氣又笑）", "靠夭喔（驚訝摀嘴）（不帶髒字語氣）", "真的假的啦（眼睛睜超大）", "是在哈囉（歪頭困惑）", "笑死我（笑到彎腰）", "我不行了（扶腰、沒力）", "不要鬧啦（手掌向前、哭笑不得）", "你很敢喔（挑眉、半佩服半嗆）", "母湯喔（手指搖、提醒）", "我先閃（轉身快步離開）", "路過一下（低調探頭）", "先這樣啦（揮手結尾、隨性）"],
    "台式吐槽・嘴邊肉篇（高頻好笑）": ["你是按怎（歪頭皺眉、滿臉問號）", "母湯啦（手指左右搖、提醒貌）", "是在衝三小（瞇眼狐疑、半笑半嗆）", "夭壽喔（雙手抱頭、誇張驚嚇）", "看不下去（遮住眼睛、偷看表情）", "你卡正經咧（叉腰說教、無奈）", "歹勢歹勢（連續點頭、抱歉貌）", "笑甲併軌（大笑彎腰、停不下來）", "忍不住啦（摀嘴偷笑）", "你敢講（挑眉、不可置信）", "我先吐血（扶牆、誇張虛弱）（不流血）", "先不要（雙手交叉、拒絕貌）"],
    "台語日常互動・生活感篇": ["熬早啊（揉眼睛、打招呼）", "吃飯未（探頭關心、指餐桌）", "等我一下（回頭揮手、小跑）", "欲去叨位（歪頭詢問、好奇）", "作伙啦（招手邀請、親切）", "我處理（捲袖子、可靠表情）", "你慢慢來（雙手向下、安撫）", "有影有影（連續點頭、肯定）", "免緊張（手勢放鬆、安慰）", "好啦好啦（敷衍式微笑、擺手）", "先這樣（揮手結尾）", "改天再約（翻行事曆意象、期待感）"],
    "台式情緒切換・反應包篇": ["蛤!?（嘴巴張大、震驚）", "真的假的啦（眼睛睜圓、懷疑）", "我懂啦（點頭、同理貌）", "好像是耶（歪頭思考）", "怪怪的（皺眉、左右看）", "太扯了吧（雙手一攤、傻眼）", "佩服佩服（雙手合十、點頭）", "厲害喔（比讚、佩服笑）", "無言以對（扶額、嘆氣）", "心累（肩膀下垂、疲憊）", "鬆一口氣（深呼吸、放鬆）", "算了算了（揮手放下）"],
    "台語揪團・氣氛帶動篇": ["緊來啦（雙手快速招手）", "衝一波（向前比衝刺、熱血）", "作伙嗨（雙手舉高、開心）", "我請我請（拍胸口、豪氣）", "吃好料（眼睛發亮、期待）", "開動啦（雙手合十、準備吃）", "再一輪（手指比 1、加碼）", "不要走啦（拉人衣角、挽留）", "時間到（指時鐘、提醒）", "散場囉（揮手道別）", "下次再來（比 OK、期待）", "有夠讚（雙手比讚、滿足）"],

    # --- 新增 25 組 ---
    # 1) 中國農曆節氣與相關祝福語
    "農曆節氣・春夏篇": ["立春（手拿春聯、生機勃勃）", "雨水（撐著小傘、溫柔微笑）", "驚蟄（被雷聲嚇一跳、可愛貌）", "春分（豎立雞蛋、專注表情）", "清明（吃潤餅、緬懷感恩）", "穀雨（喝茶品茗、悠閒貌）", "立夏（量體重、驚訝表情）", "小滿（看著麥穗、滿足微笑）", "芒種（忙碌擦汗、勤奮貌）", "夏至（吃涼麵、消暑表情）", "小暑（搧扇子、微汗）", "大暑（吃鳳梨/西瓜、大口咬下）"],
    "農曆節氣・秋冬篇": ["立秋（手捧南瓜、秋意濃）", "處暑（吃鴨肉、享受美食）", "白露（收集露水、清晨清新）", "秋分（賞桂花、陶醉貌）", "寒露（加件背心、保暖提醒）", "霜降（吃柿子、開心表情）", "立冬（吃火鍋/進補、溫暖滿足）", "小雪（圍圍巾、哈氣）", "大雪（堆雪人、發抖可愛貌）", "冬至（吃湯圓、團圓感）", "小寒（喝熱粥、暖手）", "大寒（準備過年、期待表情）"],

    # 2) 台灣俚語與相關祝福語
    "台灣俚語・日常篇": ["水啦（雙手比讚、稱讚貌）", "安啦（拍胸脯、讓人放心）", "好康（手遮嘴竊竊私語、分享秘密）", "古意（抓頭、靦腆害羞）", "緣投（撥頭髮、帥氣自信）", "歹勢（微微鞠躬、抱歉貌）", "多謝（雙手合十、感謝）", "勞力（擦汗、感謝辛勞）", "著急（原地轉圈、慌張貌）", "青菜（聳肩、隨意表情）", "龜毛（拿放大鏡檢查、挑惕貌）", "阿莎力（豪邁握手、乾脆貌）"],
    "台灣俚語・趣味篇": ["奧客（手比叉叉、拒絕貌）", "2266（東西掉滿地、零亂貌）", "三八（摀嘴笑、害羞又三八）", "裝肖維（翻白眼、受不了）", "這是啥（滿臉問號、困惑）", "好野人（手拿鈔票扇子、炫耀）", "魯蛇（趴在地上、無力感）", "溫拿（舉著獎盃、勝利者）", "凍蒜（握拳高舉、熱血支持）", "芭樂票（手拿彈跳支票、無奈）", "顧人怨（蹲在角落畫圈圈）", "白目（戳蜂窩、不知死活）"],

    # 3) 24孝與相關祝福語
    "24孝・現代演繹篇": [
    "百善孝為先（幫長輩過斑馬線，做英雄姿勢）",
    "親嘗湯藥（吹湯吹到自己烫嘴也要講幽默話）",
    "為親負重（提菜提到腿酸還裝猛男）",
    "戲彩娛親（穿搞怪衣跳舞讓長輩笑出來）",
    "扇枕溫衾（枕頭棉被蓋好好，順便比個 OK 手勢）",
    "湧泉獻趣（釣到大魚回家拍合照炫耀）",
    "陪你看雨（一起打開大傘，假裝開雨中演唱會）",
    "冷氣專員（調冷氣溫度，靠著遙控器裝專業）",
    "孝順最美（大大擁抱，全家發光）",
    "常回家看看（提著零食，門口比愛心）",
    "爸媽我愛你（手比超大愛心，旁邊飛小心心）",
    "陪你散步（比慢動作走路還慢，等長輩一起走）"],


    # 4) 36計與相關祝福語
    "36計・職場生存篇": ["走為上策（腳底抹油、快速逃跑）", "以逸待勞（喝咖啡看別人忙）", "聲東擊西（指左邊看右邊、調皮）", "無中生有（魔術師變出兔子）", "隔岸觀火（吃爆米花看戲）", "笑裡藏刀（微笑背後有殺氣）", "李代桃僵（推玩偶出來擋箭）", "順手牽羊（偷拿一塊餅乾）", "苦肉計（包著繃帶、裝可憐）", "空城計（座位空空、播音樂）", "美人計（眨眼放電、撒嬌）", "瞞天過海（偷偷溜過老闆背後）"],
    "36計・生活幽默篇": ["金蟬脫殼（留下衣服人跑了）", "拋磚引玉（拿小糖果換大禮物）", "擒賊擒王（抓住重點、指著目標）", "趁火打劫（趁亂拿走最後一塊肉）", "關門捉賊（堵住門口、壞笑）", "混水摸魚（在混亂中摸魚、偷懶）", "打草驚蛇（敲鑼打鼓、嚇到人）", "調虎離山（用食物引開寵物）", "欲擒故縱（假裝不理、偷偷看）", "暗度陳倉（偷偷把零食藏起來）", "指桑罵槐（指著樹罵人、含沙射影）", "反客為主（坐上主位、霸氣）"],

    # 5) 論語常用語句與相關祝福語
    "論語・學習勵志篇": ["學而時習之（拿著書本閱讀）", "溫故知新（複習筆記、點頭）", "有朋自遠方來（張開雙手歡迎）", "不亦樂乎（開心跳舞）", "三人行必有我師（拿筆記本紀錄、虛心）", "見賢思齊（仰望偶像、眼中閃光）", "工欲善其事（磨鉛筆、準備工具）", "必先利其器（展示筆電/工具）", "學而不厭（書堆得很高、繼續讀）", "誨人不倦（拿著教鞭教學）", "後生可畏（年輕人展現肌肉/實力）", "當仁不讓（拍胸脯挺身而出）"],
    "論語・修身養性篇": ["吾日三省吾身（照鏡子反省）", "和為貴（握手言和、和平鴿）", "言必信行必果（打勾勾、承諾）", "己所不欲（推開不喜歡的東西）", "勿施於人（搖手拒絕）", "君子坦蕩蕩（走路有風、光明正大）", "小人長戚戚（躲在角落碎碎念）", "過則勿憚改（橡皮擦擦掉錯誤）", "道不同不相為謀（背對背走開）", "巧言令色（油嘴滑舌貌）", "鮮矣仁（搖手指、不認同）", "知之為知之（點頭表示懂了）"],

    # 6) 台灣閩南語 kuso 與祝福語
    "台語 KUSO・吐槽篇": ["是在哈囉（滿臉問號、手攤開）", "母湯喔（雙手打叉叉）", "跨謀（瞇著眼睛看）", "供蝦毀（手放在耳朵旁聽）", "阿捏甘丟（懷疑的眼神）", "歸剛欸（扶額頭、無奈）", "牙给（自找麻煩貌）", "假鬼假怪（做鬼臉）", "麥鬧啦（推開對方）", "哩來哩來（招手挑釁）", "看戲喔（拿板凳吃瓜）", "好膽麥造（追逐貌）"],
    "台語 KUSO・無奈篇": ["心累（趴在桌上、靈魂出竅）", "眼神死（翻白眼、無神）", "我就爛（比讚但身體融化）", "人生好難（嘆氣、背影滄桑）", "巴豆夭（摸肚子、餓了）", "愛睏（打哈欠、流眼淚）", "袂賽（搖頭說不行）", "好野（做夢夢到錢）", "月光族（錢包空空、飛出蒼蠅）", "吃土（拿湯匙挖土吃）", "想下班（盯著時鐘看）", "不想努力了（躺平模式）"],

    # 7) 台灣外來語與相關祝福語
    "台灣外來語・日式借詞篇": ["歐嗨喲（揮手道早安）", "阿哩嘎多（90度鞠躬道謝）", "莎喲娜拉（揮手帕道別）", "卡哇伊（雙手捧臉、裝可愛）", "一級棒（豎起大拇指）", "歐吉桑（穿吊嘎戴眼鏡）", "歐巴桑（捲捲頭穿花衣）", "乾巴爹（握拳加油）", "奇蒙子（摸著胸口、心情好）", "秀逗（腦袋冒火花）", "阿達（敲自己的頭）", "運將（握方向盤開車）"],
    "台灣外來語・英式混搭篇": ["很High（舉手跳躍、興奮）", "很Low（大拇指向下）", "很Man（展示二頭肌）", "有Fu（陶醉表情）", "NG（比出大叉叉）", "PK（戴拳擊手套）", "SOP（拿著檢查表打勾）", "CP值高（拿著天平量）", "Hold住（雙手下壓、穩住）", "GG（遊戲結束畫面、倒地）", "Show一下（聚光燈打在身上）", "Call我（手比電話手勢）"],

    # 8) 台灣習俗與相關祝福語
    "台灣民俗・拜拜祈福篇": ["有拜有保庇（雙手持香拜拜）", "平安符（掛著護身符）", "擲筊（拋出紅色的筊）", "聖杯（一正一反、吉利）", "笑杯（兩個平面向上、笑笑）", "沒杯（兩個凸面向上、重來）", "安太歲（寫名字在紅紙上）", "收驚（拿著艾草揮舞）", "發發發（拿著麻將發財）", "旺旺來（抱著鳳梨）", "神明保佑（背後有神光）", "心誠則靈（閉眼祈禱）"],
    "台灣民俗・節慶習俗篇": ["圍爐（一家人吃火鍋）", "領紅包（伸手討要、貪財臉）", "放鞭炮（摀住耳朵）", "吃湯圓（湯匙舀湯圓）", "賞月（抬頭看月亮吃月餅）", "吃粽子（拎著一串粽子）", "立蛋（端午節立雞蛋）", "普渡（擺滿供品）", "搶頭香（衝刺插香）", "迎財神（抱著金元寶）", "走春（提著禮盒拜訪）", "大掃除（拿著掃把打掃）"],

    # 9) 台灣婚禮祝福語
    "台灣婚禮・幸福祝賀篇": ["百年好合（新郎新娘牽手）", "早生貴子（抱著胖娃娃）", "永浴愛河（愛心泡泡飄浮）", "白頭偕老（老爺爺老奶奶依偎）", "雙喜臨門（大大的雙喜字）", "才子佳人（比讚稱讚新人）", "甜甜蜜蜜（吃喜糖、愛心眼）", "執子之手（緊握雙手特寫）", "與子偕老（並肩走向遠方）", "一定要幸福（感動擦眼淚）", "恭喜老爺賀喜夫人（古裝拱手道賀）", "新婚快樂（切結婚蛋糕）"],

    # 10) 台灣喜宴祝福語
    "台灣喜宴・辦桌文化篇": ["乎搭啦（舉啤酒杯乾杯）", "吃好料（夾起大雞腿）", "打包（拿塑膠袋裝菜）", "菜尾（提著一袋湯）", "敬酒（拿酒杯巡桌）", "開桌（服務生上菜）", "好呷（舔嘴唇、滿足）", "吃飽沒（摸著圓滾滾肚子）", "喜糖（拿著喜糖籃分享）", "紅包拿來（伸手要紅包）", "謝客（站在門口送客）", "流水席（搭棚子辦桌背景）"],

    # 11) 台灣做生意常用語
    "台灣生意・發財祝賀篇": ["恭喜發財（雙手捧金元寶）", "生意興隆（撥算盤、忙碌）", "財源廣進（錢幣像雨一樣下）", "大賺錢（眼睛變成錢幣符號）", "招財進寶（招財貓姿勢）", "開市大吉（放鞭炮慶祝）", "日進斗金（抱著裝滿金子的桶）", "金玉滿堂（滿屋子金銀財寶）", "發大財（撒錢動作）", "數錢數到手軟（一直在數鈔票）", "業績長紅（看著上升的圖表）", "奧客退散（灑鹽驅邪）"],
    "台灣生意・客套互動篇": ["感謝惠顧（90度鞠躬）", "歡迎光臨（站在門口招手）", "慢走（揮手送客）", "有空來坐（指著椅子邀請）", "算你便宜（眨眼、按計算機）", "打折給你（舉著%數牌子）", "買一送一（左右手各拿一個）", "跳樓大拍賣（拿大聲公喊）", "真心推薦（豎起大拇指）", "品質保證（蓋上印章）", "老主顧（握手寒暄）", "下次再來（微笑揮手）"],

    # 12) 台灣會議常用語
    "台灣會議・開會常用篇": ["開會囉（拿著筆記本進場）", "報告（敬禮、拿指揮棒）", "下一頁（按簡報筆）", "有問題嗎（頭上冒問號）", "沒意見（搖頭攤手）", "同意（舉起 O 的牌子）", "附議（舉起 +1 的牌子）", "紀錄（拼命寫字）", "重點是什麼（拿放大鏡看）", "腦力激盪（頭上燈泡亮起）", "散會（開心地跑走）", "結論是?（歪頭困惑）"],
    "台灣會議・專案管理篇": ["Deadline（指著時鐘、著急）", "進度如何（看手錶、盯人）", "趕工中（鍵盤冒火、打字）", "這案子會過（雙手合十祈禱）", "預算不足（翻空口袋）", "人力不足（一人分飾多角）", "請款（遞出帳單）", "報銷（拿著發票）", "簽名（拿筆簽文件）", "蓋章（用力蓋章）", "退件（把文件丟回去）", "核准（蓋上 OK 章）"],

    # 13) 台灣上班族同事互動常用語
    "辦公室・團購午茶篇": ["訂飲料（拿著珍奶菜單）", "雞排（咬一口雞排）", "要不要跟（揮舞訂購單）", "加一（舉手喊聲）", "半糖少冰（指著飲料杯）", "珍奶（吸著珍珠奶茶）", "下午茶（蛋糕配茶）", "便當來了（提著便當袋）", "湊免運（開卡車圖示）", "錢給你（遞出零錢）", "找錢（數銅板）", "好餓（流口水）"],
    "辦公室・社畜心聲篇": ["不想上班（抱著棉被不放）", "藍色星期一（臉色發藍、憂鬱）", "小週末（微微一笑）", "TGIF（戴派對帽慶祝）", "加班（掛著黑眼圈）", "爆肝（捧著肝臟圖示）", "薪水小偷（趴在桌上睡覺）", "等下班（盯著時鐘倒數）", "求加薪（拿著破碗乞討）", "年終呢（四處張望尋找）", "慣老闆（背後有老闆怒氣）", "社畜人生（戴著狗耳朵工作）"],
    "辦公室・摸魚閃人篇": ["去廁所（拿著衛生紙跑）", "外出開會（提公事包快閃）", "裝忙（亂敲鍵盤）", "網路慢（看著轉圈圈圖示）", "電腦當機（臉上出現藍屏）", "先走了（留下一團煙霧）", "請假（遞出假單）", "補休（戴眼罩睡覺）", "在家工作（上身西裝下身睡褲）", "訊號不好（舉高手機找訊號）", "在路上了（其實還在床上）", "塞車（前面一排車子）"],

    # 其他補充
    "台灣鄉土・長輩圖風格篇": ["早安（蓮花背景、佛光普照）", "平安（夕陽風景、寧靜）", "喜樂（花鳥圖、溫馨）", "順心（瀑布流水、清涼）", "認同請分享（比讚的圖示）", "美好的週末（一杯咖啡配風景）", "晚安（月亮倒映湖面）", "祝福你（雙手合十、閃亮亮）", "天天開心（太陽笑臉）", "身體健康（滿籃水果）", "萬事如意（金字招牌）", "知足常樂（竹林背景）"],
    "台灣常用・數字諧音篇": ["520（比愛心、我愛你）", "1314（無限符號、一生一世）", "881（揮手、掰掰）", "886（打電話手勢、掰掰囉）", "530（想著對方、我想你）", "9487（做鬼臉、就是白痴）", "168（走在發財路上、一路發）", "543（嘴巴講不停、講五四三）", "007（戴墨鏡裝神秘）", "9453（躺在沙灘椅、就是有鬆）", "666（比出6的手勢、厲害）", "3Q（鞠躬道謝、Thank You）"],
    "台灣常用・網路流行篇": ["修但幾勒（手掌向前、等一下）", "我就問（攤手、無奈）", "怕爆（發抖、躲起來）", "Duck不必（鴨子交叉手、大可不必）", "是在哈囉（手機傳訊 Hello）", "像極了愛情（粉紅濾鏡、浪漫）", "姨母笑（慈祥的微笑）", "求心理陰影面積（計算幾何圖形）", "人設崩壞（面具裂開）", "這我（指著自己、認同）", "別說了（摀住對方的嘴）", "這瓜真甜（吃西瓜看戲）"]
}

# ============================================================
# 2. Maps & Prompts Strategies (內建於前端以控制策略)
# ============================================================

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

# 用於 Step 1 分析的風格 Prompt 模板
STYLE_PROMPT_TEMPLATE = """請參考附件所有檔案以適合 LINE 貼圖的 watercolor 水彩風格 呈現環遊世界 {country} 角色插畫。
整體畫面應具有柔和筆觸與透明層次，色彩自然飽和且優雅，帶有手繪水彩暈染效果。
角色線條清晰但不僵硬，表情傳達溫暖、活潑、可愛與豐富情緒，動作自然親切且貼圖適用。
【視覺與輸出規格（必須遵守）】
每張貼圖背景皆為**純綠色** RGB(0,255,0)，不得出現其他背景/場景/漸層/紋理。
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
"""

# 用於 Step 2 Phase 1 的 Anchor 生成 Prompt
ANCHOR_PROMPT_TEMPLATE = """請將輸入參考圖轉成『官方角色插畫定義圖』，並一次給我 3 個候選版本。
輸出為 **單張 16:9 橫向** 圖片，畫面從左到右分成三欄，每欄是一個候選角色。
三個候選需保持同一個角色設定，但在「線條 / 配色 / 筆觸」上有細微差異（便於我挑選最穩定版本）。

規範：
- 只畫角色半身或 3/4 身，置中，比例不要太小
- 背景：純白或極淡灰（不要場景、不要文字、不要商標、不要 emoji）
- 風格：高品質插畫，適合後續做貼圖 reference
- 請確保三欄角色臉型/髮型/服裝一致，只做細微風格差異
- 回傳一張圖片即可
"""

STYLE_FUNNY_VALUE = "6"   # 有趣／搞笑
CHAR_FEMALE_VALUE = "8"   # 女性角色

# ============================================================
# 3. CSS (Japanese Minimalist Style)
# ============================================================
JAPANESE_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700&family=Noto+Sans+TC:wght@400;500;700&display=swap');

body, .gradio-container {
    font-family: 'Noto Sans TC', 'Noto Sans JP', sans-serif !important;
    background-color: #fcfcfc;
    color: #4a4a4a;
}

h1, h2, h3 {
    color: #2c3e50;
    font-weight: 700;
}

/* 步驟標題 - LINE Green 風格 */
.step-header {
    border-left: 5px solid #00B900; 
    padding-left: 15px;
    margin-top: 25px;
    margin-bottom: 15px;
    font-size: 1.3rem;
    font-weight: bold;
    color: #333;
    background: linear-gradient(90deg, #f0fdf0 0%, #ffffff 100%);
    padding-top: 8px;
    padding-bottom: 8px;
    border-radius: 4px;
}

/* 卡片式佈局 */
.gr-group, .gr-box {
    border: 1px solid #e0e0e0;
    border-radius: 12px;
    background: white;
    padding: 20px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.03);
    margin-bottom: 20px;
}

/* 按鈕風格 */
button.primary-btn {
    background-color: #00B900 !important;
    color: white !important;
    border: none;
    font-weight: 600;
    border-radius: 6px;
    transition: all 0.2s;
}
button.primary-btn:hover {
    background-color: #009900 !important;
    transform: translateY(-1px);
    box-shadow: 0 4px 8px rgba(0,185,0,0.3);
}
button.secondary-btn {
    background-color: #6c757d !important;
    color: white !important;
    border-radius: 6px;
}
button.disabled-btn {
    background-color: #ccc !important;
    cursor: not-allowed;
}

/* 狀態提示 */
.status-msg {
    font-size: 0.95rem;
    color: #555;
    margin-top: 10px;
    padding: 10px 15px;
    background: #f5f5f5;
    border-radius: 6px;
    border-left: 4px solid #ccc;
}
"""

# ============================================================
# 4. API Logic Helpers (與後端溝通)
# ============================================================

def api_analyze_character(file_paths, prompt_hint):
    """
    Step 1: 呼叫後端分析圖片。
    這裡會將我們定義的 STYLE_PROMPT_TEMPLATE 組裝邏輯放在後端或這裡皆可。
    為了確保邏輯一致，我們將 template 透過 backend 處理 (backend 已整合 maps)。
    """
    if not file_paths:
        return {}, "", "請先上傳圖片"
    
    url = f"{API_BASE}/analyze_character"
    files = [("files", open(p, "rb")) for p in file_paths]
    try:
        # prompt_hint 可以是使用者輸入的額外提示
        data = {"prompt": prompt_hint}
        res = requests.post(url, data=data, files=files, timeout=90)
        res.raise_for_status()
        json_data = res.json()
        analysis = json_data.get("analysis", {})
        # 後端會根據 Map 回傳組裝好的 prompt
        gen_prompt = json_data.get("generated_prompt", "") 
        return analysis, gen_prompt, "✅ AI 分析完成，已自動生成風格提示"
    except Exception as e:
        return {}, "", f"❌ 分析失敗: {e}"
    finally:
        for _, f in files: f.close()

def api_generate_anchor_triptych(file_paths, prompt_from_step1):
    """
    Step 2 Phase 1: 使用 16:9 Prompt 生成 3 張 Anchor 候選
    """
    url = f"{API_BASE}/generate_anchor_triptych"
    files = [("files", open(p, "rb")) for p in file_paths]
    
    # 組合 Prompt：Anchor 規範 + Step 1 分析出的風格
    full_prompt = f"{ANCHOR_PROMPT_TEMPLATE}\n\n【參考風格與設定】：{prompt_from_step1}"
    
    try:
        res = requests.post(url, data={"prompt": full_prompt}, files=files, timeout=180)
        if res.status_code == 200:
            # 儲存原始大圖
            tmp_path = os.path.join(TEMP_WORK_DIR, f"anchor_trip_{int(time.time())}.png")
            with open(tmp_path, "wb") as f:
                f.write(res.content)
            
            # 切割成 3 張 (假設後端回傳 16:9)
            img = Image.open(tmp_path)
            w, h = img.size
            w_one = w // 3
            anchors = []
            for i in range(3):
                # 簡單切割，不需複雜去背
                crop = img.crop((i * w_one, 0, (i+1) * w_one, h))
                p = os.path.join(TEMP_WORK_DIR, f"anchor_cand_{i}_{int(time.time())}.png")
                crop.save(p)
                anchors.append(p)
            return anchors, "✅ 已生成 3 張參考圖，請點選一張"
        return [], f"API Error: {res.status_code} - {res.text}"
    except Exception as e:
        return [], str(e)
    finally:
        for _, f in files: f.close()

def api_generate_stability_grid(anchor_path):
    """
    Step 2 Phase 2: 使用 Anchor 生成 3x3 穩定圖
    """
    url = f"{API_BASE}/generate_sticker_sheet"
    # 強制 3x3 Prompt
    prompt = "參考附件所有檔案,製作一張 3x3 的角色表情設定圖 (Character Sheet)，共 9 格。保持角色外觀完全一致，展示不同角度與表情 (喜怒哀樂)。背景**純綠** RGB(0,255,0)。"
    
    files = [("files", open(anchor_path, "rb"))]
    try:
        res = requests.post(url, data={"prompt": prompt}, files=files, timeout=240)
        if res.status_code == 200:
            path = os.path.join(TEMP_WORK_DIR, f"stability_grid_{int(time.time())}.png")
            with open(path, "wb") as f:
                f.write(res.content)
            
            # 使用 image_utils 的 slice_grid_3x3 切割
            refs = slice_grid_3x3(path, TEMP_WORK_DIR, f"stab_{int(time.time())}")
            return refs, "✅ 穩定化參考圖集生成完畢 (共9張)"
        return [], f"API Error: {res.status_code}"
    except Exception as e:
        return [], str(e)
    finally:
        for _, f in files: f.close()

def api_generate_final_sheets(ref_paths, prompt, count, texts):
    """
    Step 3: 生成最終貼圖組 (Phase 3)
    修正：每輪生成都重新讀取參考圖，避免檔案指標耗盡導致第二輪傳送空檔。
    """
    url = f"{API_BASE}/generate_sticker_sheet"
    sheets = []
    num_sheets = (count + 11) // 12
    
    # 注意：不要在這裡 open 檔案，移到迴圈內
    
    try:
        for i in range(num_sheets):
            start = i * 12
            end = start + 12
            batch_texts = texts[start:end]
            text_prompt = "、".join(batch_texts)
            
            # 最終生成 Prompt
            full_prompt = (
                f"{prompt}\n"
                f"【本次任務】：請參考附件所有參考圖檔，繪製一張包含 12 個貼圖的大圖 (3欄x4列)。\n"
                f"【動作與文字指導】：{text_prompt}。\n"
                f"【背景】：純綠色 RGB(0,255,0)，方便去背。\n\n"
                f"開始畫圖"
            )
            
            # === 關鍵修正開始 ===
            # 每一輪請求都 "重新開啟" 檔案，確保讀取到完整內容
            current_files = []
            for p in ref_paths:
                if os.path.exists(p):
                    f = open(p, "rb")
                    # 格式: (欄位名, (檔名, 檔案物件, MIME類型))
                    current_files.append(("files", (os.path.basename(p), f, "image/png")))
            
            try:
                print(f"正在生成第 {i+1}/{num_sheets} 組貼圖...")
                res = requests.post(url, data={"prompt": full_prompt}, files=current_files, timeout=300)
                
                if res.status_code == 200:
                    p = os.path.join(TEMP_WORK_DIR, f"final_sheet_{i}_{int(time.time())}.png")
                    with open(p, "wb") as f:
                        f.write(res.content)
                    sheets.append(p)
                else:
                    error_msg = f"Sheet {i+1} 生成失敗: {res.status_code} - {res.text}"
                    print(error_msg)
                    return sheets, f"❌ {error_msg}"
                    
            finally:
                # 請求結束後，務必關閉這一輪的檔案
                for _, file_tuple in current_files:
                    # file_tuple 結構是 (filename, f, mime)
                    file_tuple[1].close()
            # === 關鍵修正結束 ===

        return sheets, f"✅ 已生成 {len(sheets)} 張大圖"
        
    except Exception as e:
        print(f"Global Error: {e}")
        return [], str(e)

def local_cut_stickers(sheet_paths):
    """
    Step 3 後處理：切割與去背
    """
    all_stickers = []
    for p in sheet_paths:
        # 使用 image_utils 的 process_sticker_sheet (含綠幕去背)
        stickers = process_sticker_sheet(p, os.path.join(TEMP_WORK_DIR, "cut"), f"cut_{int(time.time())}")
        all_stickers.extend(stickers)
    return all_stickers, f"✅ 切割完成，共 {len(all_stickers)} 張"

# ============================================================
# 5. Playwright Logic (Integrated & Refined)
# ============================================================
# XPath 定義
XPATH_LOGIN_EMAIL = r"/html/body/div[1]/div/div/div/div/div[2]/div/form/fieldset/div[1]/input"
XPATH_LOGIN_PASSWORD = r"/html/body/div[1]/div/div/div/div/div[2]/div/form/fieldset/div[2]/input"
XPATH_LOGIN_SUBMIT = r"/html/body/div[1]/div/div/div/div/div[2]/div/form/fieldset/div[3]/button"
XPATH_ADD_NEW = r"/html/body/div[1]/div[1]/aside/div[1]/a"
XPATH_ADD_STICKER = r"/html/body/div/div[1]/main/div/div[2]/a[1]"
XPATH_LANG_SELECT = r"/html/body/div/div[1]/main/form/section[1]/div[1]/div[2]/table/tbody/tr[4]/td/div/span/span[1]/select"
XPATH_TITLE_EN = r"/html/body/div/div[1]/main/form/section[1]/div[1]/div[2]/table/tbody/tr[3]/td/table/tr[2]/td/div/div[2]/input"
XPATH_DESC_EN = r"/html/body/div/div[1]/main/form/section[1]/div[1]/div[2]/table/tbody/tr[3]/td/table/tr[3]/td/div/span/span[1]/textarea"
XPATH_TITLE_ZH = r"/html/body/div/div[1]/main/form/section[1]/div[1]/div[2]/table/tbody/tr[4]/td/table/tr[2]/td/div/div[2]/input"
XPATH_DESC_ZH = r"/html/body/div/div[1]/main/form/section[1]/div[1]/div[2]/table/tbody/tr[4]/td/table/tr[3]/td/div/span/span[1]/textarea"
XPATH_TITLE_JA = r"/html/body/div/div[1]/main/form/section[1]/div[1]/div[2]/table/tbody/tr[5]/td/table/tr[2]/td/div/div[2]/input"
XPATH_DESC_JA = r"/html/body/div/div[1]/main/form/section[1]/div[1]/div[2]/table/tbody/tr[5]/td/table/tr[3]/td/div/span/span[1]/textarea"
XPATH_COPYRIGHT = r"/html/body/div/div[1]/main/form/section[2]/div[1]/div[2]/table/tbody/tr[2]/td/div/div[2]/input"
XPATH_AI_NOT_USED = r"/html/body/div/div[1]/main/form/section[2]/div[1]/div[2]/table/tbody/tr[3]/td/div[2]/label/span[1]/input"
XPATH_STYLE_SELECT = r"/html/body/div/div[1]/main/form/section[2]/div[1]/div[2]/table/tbody/tr[4]/td/div/span/span/select"
XPATH_CHAR_SELECT = r"/html/body/div/div[1]/main/form/section[2]/div[1]/div[2]/table/tbody/tr[5]/td/div[1]/span/span/select"
XPATH_SAVE = r"/html/body/div/div[1]/main/form/div[2]/span[2]/label/input"
XPATH_STICKER_IMAGE_SECTION = r"/html/body/div/div[1]/main/div/div[1]/div[3]/div[1]/button[2]/h2"
XPATH_SELECT_IMAGE_AMOUNT = r"/html/body/div/div[1]/main/div[2]/div[1]/div[1]/select"

LANG_ZH_HANT_VALUE = "zh-Hant"
LANG_JA_VALUE = "ja"

def _normalize_meta(meta):
    if not isinstance(meta, dict): return {}
    out = {}
    out["TITLE_EN"] = meta.get("en", {}).get("title", "")
    out["DESC_EN"] = meta.get("en", {}).get("desc", "")
    out["TITLE_ZH"] = meta.get("zh", {}).get("title", "")
    out["DESC_ZH"] = meta.get("zh", {}).get("desc", "")
    out["TITLE_JA"] = meta.get("ja", {}).get("title", "")
    out["DESC_JA"] = meta.get("ja", {}).get("desc", "")
    out["char_value"] = CHAR_FEMALE_VALUE 
    return out

def run_playwright_upload(meta, zip_path, price_tier, used_ai):
    """Step 4: 執行 Playwright 上架 (修正版：解決按鈕點擊與語言新增問題)"""
    
    # 內部小工具：標準化 Meta 資料結構
    if not isinstance(meta, dict): meta = {}
    normalized_meta = {
        "TITLE_EN": (meta.get("en", {}).get("title") or meta.get("TITLE_EN") or "").strip(),
        "DESC_EN": (meta.get("en", {}).get("desc") or meta.get("DESC_EN") or "").strip(),
        "TITLE_ZH": (meta.get("zh", {}).get("title") or meta.get("TITLE_ZH") or "").strip(),
        "DESC_ZH": (meta.get("zh", {}).get("desc") or meta.get("DESC_ZH") or "").strip(),
        "TITLE_JA": (meta.get("ja", {}).get("title") or meta.get("TITLE_JA") or "").strip(),
        "DESC_JA": (meta.get("ja", {}).get("desc") or meta.get("DESC_JA") or "").strip(),
        "char_value": str(meta.get("char_value", "8")) # 預設女性角色
    }
    
    # 檢查 ZIP 內的圖片數量
    img_count = 24
    try:
        with zipfile.ZipFile(zip_path, 'r') as z:
            names = [n for n in z.namelist() if n.endswith('.png') and 'main' not in n and 'tab' not in n]
            img_count = len(names)
    except:
        pass
        
    allowed = [8, 16, 24, 32, 40]
    img_amount_val = str(max([x for x in allowed if x <= img_count], default=24))
    
    msg = [f"啟動瀏覽器... (目標: {img_amount_val}張, 價格Tier: {price_tier})"]
    
    try:
        with sync_playwright() as p:
            # 啟動瀏覽器 (設定 args 避免被偵測自動化)
            context = p.chromium.launch_persistent_context(
                user_data_dir=r"./playwright_line_profile",
                headless=False,
                viewport={"width": 1400, "height": 900},
                args=["--disable-blink-features=AutomationControlled"]
            )
            page = context.new_page()
            page.goto("https://creator.line.me/my", timeout=60000)
            
            # 1. 登入檢查 (如果出現登入框)
            try: 
                if page.locator("input[type='email']").count() > 0:
                    if not LOGIN_EMAIL: raise ValueError("請設定環境變數 LINE_EMAIL")
                    page.locator("input[type='email']").fill(LOGIN_EMAIL)
                    page.locator("input[type='password']").fill(LOGIN_PASSWORD)
                    page.locator("button:has-text('登入')").click()
                    page.wait_for_load_state("networkidle")
            except: 
                pass # 假設已登入或不需要登入
            
            # 2. 進入新增頁面
            try:
                # 點擊左側「新增」
                page.locator("aside a:has-text('新增')").first.click()
                page.wait_for_timeout(1000)
                # 點擊「貼圖」
                page.locator("main a:has-text('貼圖')").first.click()
            except:
                # 如果定位失敗，嘗試直接跳轉
                page.goto("https://creator.line.me/my/sticker/create")
                
            msg.append("✅ 進入新增頁面")
            page.wait_for_load_state("domcontentloaded")
            
            # 3. 新增語言 (Robust 方法)
            def add_lang_robust(val, label):
                # 尋找語言下拉選單 (通常有 data-test 屬性)
                sel = page.locator("select[data-test='select-language']")
                # 如果找不到，嘗試找一般的 select
                if sel.count() == 0: 
                    sel = page.locator("select").filter(has_text="Chinese").first
                
                if sel.count() > 0:
                    sel.select_option(value=val)
                    page.wait_for_timeout(500) # 等待 UI 反應
                    
                    # 尋找該下拉選單"旁邊"的按鈕
                    # 策略: 找包含 "新增" 或 "Add" 的按鈕
                    btn = page.locator("button").filter(has_text=re.compile(r"新增|Add")).first
                    
                    if btn.count() > 0 and btn.is_visible():
                        btn.click()
                        msg.append(f"   -> 新增語言: {label}")
                        # 等待表格出現該語言
                        page.wait_for_timeout(1000) 
                    else:
                        # 備用策略: 嘗試點擊下拉選單 DOM 結構附近的 button
                        try:
                            sel.locator("xpath=..//following-sibling::span//button").click()
                            msg.append(f"   -> (備用) 新增語言: {label}")
                            page.wait_for_timeout(1000)
                        except:
                            msg.append(f"   ⚠️ 無法點擊新增按鈕 ({label})")

            add_lang_robust("zh-Hant", "繁體中文")
            add_lang_robust("ja", "日文")
            
            # 4. 填寫 Meta (使用文字標籤定位，比絕對 XPath 穩)
            def fill_field(lang_label, title, desc):
                # 找到包含該語言文字的表格行 (tr)
                row = page.locator("tr").filter(has_text=lang_label).last
                if row.count() > 0:
                    row.locator("input[type='text']").fill(title)
                    row.locator("textarea").fill(desc)
                else:
                    # 如果找不到列，嘗試直接填寫英文 (通常是頁面最上方的預設欄位)
                    if "English" in lang_label:
                        page.locator("input[name='title']").fill(title)
                        page.locator("textarea[name='description']").fill(desc)

            fill_field("English", normalized_meta["TITLE_EN"], normalized_meta["DESC_EN"])
            fill_field("Chinese (Traditional)", normalized_meta["TITLE_ZH"], normalized_meta["DESC_ZH"])
            fill_field("Japanese", normalized_meta["TITLE_JA"], normalized_meta["DESC_JA"])
            msg.append("✅ 文案填寫完成")
            
            # 5. 填寫屬性
            page.locator("input[name='copyright']").fill("©DreamMaker Creative Studio")
            
            # AI 選項
            if not used_ai:
                # 點擊 "未使用"
                page.get_by_label("未使用", exact=False).first.click()
            else:
                # 點擊 "使用AI生成的圖片"
                page.get_by_text("使用AI生成的圖片", exact=False).first.click()

            # 風格與角色 (嘗試選取)
            try:
                # 尋找包含 "風格" 文字附近的 select
                page.locator("th:has-text('風格') + td select").select_option(value="6") # 6=有趣
                # 尋找包含 "角色" 文字附近的 select
                page.locator("th:has-text('角色') + td select").select_option(value=normalized_meta["char_value"])
            except: pass
            
            # --- 關鍵修正：點擊儲存按鈕 ---
            # 捲動到底部確保按鈕可見
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(500)
            
            # 優先點擊顯示 "儲存" 的可見元素 (button 或 label)
            # 避免點擊隱藏的 input[type='submit']
            save_btn = page.locator("button").filter(has_text="儲存").first
            if save_btn.count() == 0:
                save_btn = page.locator("label").filter(has_text="儲存").first
            
            if save_btn.count() > 0:
                save_btn.click()
            else:
                # 最後手段：執行 JS 點擊
                page.evaluate("document.querySelector('button[data-test=\"btn-save\"]').click()")
                
            # 處理確認對話框 (如果有)
            try:
                page.wait_for_selector("[data-test='dialog-btn-ok']", timeout=3000)
                page.locator("[data-test='dialog-btn-ok']").click()
            except: pass
            msg.append("✅ 基本資訊儲存")
            
            # 6. 上傳圖片
            # 點擊 "貼圖圖片" tab (根據文字)
            page.locator("li a").filter(has_text="貼圖圖片").click()
            page.wait_for_timeout(1000)
            
            # 點擊 "編輯"
            page.locator("a.mdBtn").filter(has_text="編輯").first.click()
            
            # 選擇張數
            # 嘗試多種 selector 以防萬一
            try:
                page.locator("select[data-test='select-image-amount']").select_option(value=img_amount_val)
            except:
                page.locator("select").first.select_option(value=img_amount_val)
            
            # 上傳 ZIP
            page.locator("input[type='file']").set_input_files(zip_path)
            
            # 等待上傳完成 (尋找 OK 按鈕出現，這步需要較長時間)
            try:
                # 等待直到 OK 按鈕出現且可點擊
                page.wait_for_selector("button.mdBtn:has-text('OK')", state="visible", timeout=60000)
                page.locator("button.mdBtn:has-text('OK')").click()
            except:
                msg.append("⚠️ 上傳等待逾時或未偵測到完成，請手動確認")

            # 點擊 "返回"
            page.locator("a.mdBtn").filter(has_text="返回").first.click()
            msg.append(f"✅ 圖片上傳 ({img_amount_val}張)")
            
            # 7. 價格設定
            # 點擊 "販售價格資訊" tab
            page.locator("li a").filter(has_text="販售價格資訊").click()
            page.wait_for_timeout(500)
            
            # 選擇價格
            price_sel = page.locator("select[data-test='select-price-tier']")
            if price_sel.count() > 0:
                price_sel.select_option(value=price_tier)
                # 儲存價格
                page.locator("button[data-test='button-save']").click()
                msg.append(f"✅ 價格設定 (Tier {price_tier})")
            
            # 8. 送出申請 (Submit)
            submit_btn = page.locator("a.mdBtn").filter(has_text="送出申請").first
            if submit_btn.count() > 0:
                submit_btn.click()
                
                # 同意條款 (勾選 checkbox)
                page.locator("input[type='checkbox']").check()
                
                # 確定送出
                try: 
                    page.locator("button.mdBtn:has-text('OK')").click()
                    msg.append("🎉 申請已送出！")
                except:
                    pass
            
            page.wait_for_timeout(3000)
            context.close()
            
    except Exception as e:
        msg.append(f"❌ 流程中斷: {str(e)}")
        print(f"Playwright Debug: {e}")
        
    return "\n".join(msg)


# ============================================================
# 6. Gradio UI Construction
# ============================================================

def create_ui():
    with gr.Blocks(css=JAPANESE_CSS, title="LINE Sticker AI Studio") as demo:
        
        # 狀態管理
        state_uploaded_files = gr.State([])
        state_anchor_candidates = gr.State([])
        state_selected_anchor = gr.State(None)
        state_stability_refs = gr.State([])
        state_final_sheets = gr.State([])
        state_cut_stickers = gr.State([])
        state_metadata = gr.State({})
        state_zip_path = gr.State(None)
        state_texts = gr.State([]) # 儲存最終決定使用的語句

        gr.Markdown("# LINE Sticker AI Studio (Auto-Agent)")
        
        # =================================================
        # Step 1: 資料準備與分析
        # =================================================
        with gr.Group():
            gr.Markdown("### Step 1: 資料準備與分析", elem_classes=["step-header"])
            with gr.Row():
                with gr.Column(scale=1):
                    img_input = gr.File(label="1) 上傳真人/參考照片", file_count="multiple", type="filepath")
                    count_input = gr.Dropdown(COUNT_CHOICES, label="2) 生成張數 (需與語句包數量匹配)", value="24 張")
                with gr.Column(scale=2):
                    prompt_input = gr.Textbox(label="5) AI 分析結果 (自動帶入)", lines=3, interactive=True)
                    with gr.Row():
                        # Map 內容僅供前端參考，實際 Prompt 組裝在後端
                        animal_dd = gr.Dropdown(label="物種", choices=list(ANIMAL_MAP.keys()))
                        region_dd = gr.Dropdown(label="地區", choices=list(REGION_COUNTRY_MAP.keys()))
                    btn_analyze = gr.Button("🔍 6) AI 分析照片 (條件滿足後啟用)", variant="primary", interactive=False)
            
            # 3) & 4) 語句設定 (Step 1 的一部分)
            gr.Markdown("**3) & 4) 貼圖語句設定 (請勾選足夠的語句包)**")
            preset_packs_chk = gr.CheckboxGroup(
                choices=list(PRESET_PACKS.keys()), 
                label="預設語句包 (每包12張)",
                value=[]
            )
            custom_text_area = gr.TextArea(
                label="或自訂語句 (補足數量)", 
                placeholder="一行一句...",
                lines=3
            )
            
            step1_status = gr.Markdown(value="請上傳圖片並選擇語句包...", elem_classes=["status-msg"])

            # 邏輯：嚴格檢查數量一致性
            def validate_step1(count_str, selected_packs, custom_text, files):
                if not files:
                    return gr.update(interactive=False), "❌ 請先上傳圖片"
                
                try: target_count = int(count_str.split(" ")[0])
                except: target_count = 24
                
                # 計算目前選取的語句數量
                pack_count = len(selected_packs) * 12
                custom_count = len([x for x in custom_text.split('\n') if x.strip()])
                total_text_count = pack_count + custom_count
                
                # 嚴格驗證：不能少於目標，允許稍微多一點(會截斷)
                if total_text_count < target_count:
                    missing = target_count - total_text_count
                    return gr.update(interactive=False), f"⚠️ 語句數量不足！目標 {target_count} 張，目前 {total_text_count} 張 (還少 {missing} 張)。請多勾選語句包或輸入自訂語句。"
                
                # 準備文字列表存入 State
                final_texts = []
                for p in selected_packs: final_texts.extend(PRESET_PACKS[p])
                if custom_text: final_texts.extend([x.strip() for x in custom_text.split('\n') if x.strip()])
                final_texts = final_texts[:target_count] # 截斷多餘的
                
                return gr.update(interactive=True), f"✅ 條件滿足！已準備 {len(final_texts)} 句文案。請按下分析按鈕。"

            # 綁定事件以觸發驗證
            check_inputs = [count_input, preset_packs_chk, custom_text_area, img_input]
            for inp in check_inputs:
                inp.change(validate_step1, inputs=check_inputs, outputs=[btn_analyze, step1_status])

            def on_analyze(files, count_str, selected_packs, custom_text):
                # 再次確認文字 (為了存入 State)
                try: target_count = int(count_str.split(" ")[0])
                except: target_count = 24
                final_texts = []
                for p in selected_packs: final_texts.extend(PRESET_PACKS[p])
                if custom_text: final_texts.extend([x.strip() for x in custom_text.split('\n') if x.strip()])
                final_texts = final_texts[:target_count]

                # 呼叫後端分析 (後端會套用 STYLE_PROMPT_TEMPLATE)
                analysis, prompt, msg = api_analyze_character(files, "分析這張圖的角色特徵以及考慮以下內容:\n{final_texts}\n")
                
                return prompt, analysis.get('animal'), analysis.get('region'), files, final_texts, msg

            btn_analyze.click(on_analyze, 
                              inputs=[img_input, count_input, preset_packs_chk, custom_text_area], 
                              outputs=[prompt_input, animal_dd, region_dd, state_uploaded_files, state_texts, step1_status])

        # =================================================
        # Step 2: 角色定錨與參考圖生成
        # =================================================
        with gr.Group():
            gr.Markdown("### Step 2: 角色定錨與穩定化", elem_classes=["step-header"])
            
            gr.Markdown("**Phase 1: 生成 3 張候選圖 (三選一)**")
            btn_gen_anchor = gr.Button("🎨 7) 生成參考圖候選", variant="primary")
            gallery_anchor = gr.Gallery(label="請選擇一張最喜歡的角色", columns=3, height="auto", object_fit="contain", allow_preview=True, interactive=True)
            
            gr.Markdown("**Phase 2: 生成穩定化參考圖集 (9張)**")
            btn_gen_stability = gr.Button("🧩 8) 確認選擇並生成穩定圖集", variant="primary")
            gallery_stability = gr.Gallery(label="穩定化參考圖 (Style Ref)", columns=3, height="auto", object_fit="contain", allow_preview=True, interactive=True)
            
            step2_status = gr.Markdown(elem_classes=["status-msg"])

            def on_gen_anchor(files, prompt):
                if not files: return [], [], "請先完成 Step 1"
                # 傳遞 Step 1 的 prompt，後端會結合 ANCHOR_PROMPT_TEMPLATE
                anchors, msg = api_generate_anchor_triptych(files, prompt)
                return anchors, anchors, msg

            btn_gen_anchor.click(on_gen_anchor, inputs=[state_uploaded_files, prompt_input], outputs=[gallery_anchor, state_anchor_candidates, step2_status])

            def on_select_anchor(evt: gr.SelectData, candidates):
                selected_path = candidates[evt.index]
                return selected_path, f"已選擇第 {evt.index+1} 張"

            gallery_anchor.select(on_select_anchor, inputs=[state_anchor_candidates], outputs=[state_selected_anchor, step2_status])

            def on_gen_stability(anchor_path):
                if not anchor_path: return [], [], "請先點選一張參考圖"
                # 後端使用 3x3 Prompt
                refs, msg = api_generate_stability_grid(anchor_path)
                return refs, refs, msg

            btn_gen_stability.click(on_gen_stability, inputs=[state_selected_anchor], outputs=[gallery_stability, state_stability_refs, step2_status])

        # =================================================
        # Step 3: 批量生成與切割
        # =================================================
        with gr.Group():
            gr.Markdown("### Step 3: 批量生成與切割", elem_classes=["step-header"])
            btn_gen_final = gr.Button("🚀 9) 生成所有貼圖組 (依 Step 1 張數)", variant="primary")
            gallery_sheets = gr.Gallery(label="生成的原始大圖", columns=4, height="auto", object_fit="contain", allow_preview=True, interactive=True)
            
            btn_cut_all = gr.Button("✂️ 10) 執行去背與切割", variant="secondary")
            
            gr.Markdown("**11) 貼圖挑選與設定**")
            checkbox_stickers = gr.CheckboxGroup(label="請勾選要上架的貼圖 (需符合 LINE 數量規範)", choices=[])
            with gr.Row():
                dd_main = gr.Dropdown(label="選擇 Main (主圖)", choices=[])
                dd_tab = gr.Dropdown(label="選擇 Tab (標籤圖)", choices=[])
            
            step3_status = gr.Markdown(elem_classes=["status-msg"])

            def on_gen_final(refs, prompt, count_str, texts):
                if not refs: return [], [], "請先完成 Step 2"
                try: count = int(count_str.split(" ")[0])
                except: count = 24
                
                # 使用 state_texts (Step 1 產生的)
                sheets, msg = api_generate_final_sheets(refs, prompt, count, texts)
                return sheets, sheets, msg

            btn_gen_final.click(on_gen_final, 
                                inputs=[state_stability_refs, prompt_input, count_input, state_texts], 
                                outputs=[gallery_sheets, state_final_sheets, step3_status])

            def on_cut(sheets):
                if not sheets: return [], [], [], [], [], "無大圖可切"
                stickers, msg = local_cut_stickers(sheets)
                choices = [f"Sticker {i+1}" for i in range(len(stickers))]
                # 預設全選
                return stickers, stickers, gr.update(choices=choices, value=choices), gr.update(choices=choices), gr.update(choices=choices), msg

            btn_cut_all.click(on_cut, inputs=[state_final_sheets], outputs=[gallery_sheets, state_cut_stickers, checkbox_stickers, dd_main, dd_tab, step3_status])

        # =================================================
        # Step 4: 上架準備與執行
        # =================================================
        with gr.Group():
            gr.Markdown("### Step 4: 上架與發布", elem_classes=["step-header"])
            
            with gr.Row():
                btn_pack = gr.Button("📦 12) 打包 ZIP", variant="secondary")
                btn_gen_meta = gr.Button("📝 13) 生成上架資訊 (嚴格字數限制)", variant="secondary")
            
            with gr.Row():
                zip_output = gr.File(label="貼圖包 ZIP")
                meta_json = gr.JSON(label="上架資訊預覽")
            
            gr.Markdown("---")
            with gr.Row():
                price_dd = gr.Dropdown(label="14) 選擇價格", choices=PRICE_TIERS, value="NT$ 90 (L3)")
                used_ai_chk = gr.Checkbox(label="使用 AI 生成?", value=True)
                user_name_input = gr.Textbox(label="創作者名稱", value="DreamMaker")
            
            btn_upload = gr.Button("☁️ 15) 執行 Playwright 上架", variant="primary")
            upload_log = gr.Textbox(label="上架日誌", lines=5)

            def on_pack(stickers, selection, main_sel, tab_sel):
                if not stickers or not selection: return None, None, "請先選擇貼圖"
                
                # LINE 數量檢查
                count = len(selection)
                if count not in [8, 16, 24, 32, 40]:
                    return None, None, f"❌ 選擇數量 {count} 不符合 LINE 規範 (8, 16, 24, 32, 40)"

                selected_paths = []
                for label in selection:
                    idx = int(label.split(" ")[1]) - 1
                    if idx < len(stickers): selected_paths.append(stickers[idx])

                zip_path = os.path.join(TEMP_WORK_DIR, "sticker_pack.zip")
                with zipfile.ZipFile(zip_path, 'w') as zf:
                    for i, s_path in enumerate(selected_paths):
                        zf.write(s_path, f"{i+1:02d}.png")
                    
                    if main_sel:
                        idx = int(main_sel.split(" ")[1]) - 1
                        m_img = Image.open(stickers[idx]).resize((240,240), Image.Resampling.LANCZOS)
                        m_path = os.path.join(TEMP_WORK_DIR, "main.png")
                        m_img.save(m_path)
                        zf.write(m_path, "main.png")
                    
                    if tab_sel:
                        idx = int(tab_sel.split(" ")[1]) - 1
                        t_img = Image.open(stickers[idx]).resize((96,74), Image.Resampling.LANCZOS)
                        t_path = os.path.join(TEMP_WORK_DIR, "tab.png")
                        t_img.save(t_path)
                        zf.write(t_path, "tab.png")
                        
                return zip_path, zip_path, f"✅ 打包完成 ({count}張)"

            btn_pack.click(on_pack, inputs=[state_cut_stickers, checkbox_stickers, dd_main, dd_tab], outputs=[zip_output, state_zip_path, upload_log])

            def on_gen_meta(name, ref_files):
                if not ref_files: return {}, "無參考圖"
                ref_file = ref_files[0]
                
                # 呼叫後端生成，後端會應用 15/65 字數限制的 prompt
                url = f"{API_BASE}/generate_line_metadata_v2"
                files = [("file", open(ref_file, "rb"))]
                try:
                    res = requests.post(url, data={"userName": name}, files=files, timeout=60)
                    if res.status_code == 200 and res.json().get("ok"):
                        return res.json()["metadata"], "✅ 文案生成成功 (Ollama)"
                    return {}, f"生成失敗: {res.text}"
                except Exception as e:
                    return {}, str(e)
                finally:
                    for _, f in files: f.close()
            
            btn_gen_meta.click(on_gen_meta, inputs=[user_name_input, state_uploaded_files], outputs=[meta_json, upload_log])

            def on_upload(meta, zip_p, price_val, ai_val):
                if not zip_p: return "無 ZIP 檔"
                # 解析價格 Tier ID (例如 "3")
                p_tier = [x[1] for x in PRICE_TIERS if x[0] == price_val]
                p_val = p_val[0] if p_tier else "3"
                msg = run_playwright_upload(meta, zip_p, p_val, ai_val)
                return msg

            btn_upload.click(on_upload, inputs=[state_metadata, state_zip_path, price_dd, used_ai_chk], outputs=[upload_log])

    return demo
demo = create_ui()
if __name__ == "__main__":

    demo.queue().launch(server_name="0.0.0.0", server_port=7860, share=True)