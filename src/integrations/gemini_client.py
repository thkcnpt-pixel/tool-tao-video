"""Gemini API (Free) với 8 model dự phòng + Fallback Template chống lỗi 503 tuyệt đối + 8 loại cảnh + Slot-Aware CTA + Smart Pinned Question."""
import json
import os
import re
import time
import xml.etree.ElementTree as ET

import requests

# Chuỗi 8 model Free của Google AI Studio để khi 1-2 model bị 503 High Demand sẽ sang ngay model rảnh
MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-omni-1.2-flash",
    "gemini-flash-lite-latest",
]
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
THEMES = [
    "clean_light", "brutal_dark", "cyber_blue", "paper_cream",
    "emerald_tech", "warm_editorial", "neon_purple", "sunset_amber",
]
THEME_VISUAL_PROFILE = {
    "clean_light":    dict(visual_style="editorial_light", mascot=False, hook_layout="center_impact"),
    "paper_cream":    dict(visual_style="editorial_light", mascot=False, hook_layout="card_banner"),
    "brutal_dark":    dict(visual_style="neo_brutal",      mascot=False, hook_layout="card_banner"),
    "emerald_tech":   dict(visual_style="terminal_pro",    mascot=False, hook_layout="left_stack"),
    "warm_editorial": dict(visual_style="cinema_clean",    mascot=False, hook_layout="center_impact"),
    "sunset_amber":   dict(visual_style="cinema_clean",    mascot=False, hook_layout="left_stack"),
    "cyber_blue":     dict(visual_style="glass_neon",      mascot=True,  hook_layout="left_stack"),
    "neon_purple":    dict(visual_style="glass_neon",      mascot=True,  hook_layout="card_banner"),
}

TIKTOK_SAFE_REPLACEMENTS = [
    ("mua ngay", "trải nghiệm ngay"),
    ("bán tài khoản", "hỗ trợ nâng cấp"),
    ("mua tài khoản", "nâng cấp tài khoản"),
    ("giá rẻ", "tối ưu chi phí"),
    ("inbox giá", "xem ở hồ sơ kênh"),
    ("chuyển khoản", "đăng ký"),
    ("thanh toán", "kích hoạt"),
    ("bán gói", "chia sẻ gói"),
]


def sanitize_tiktok_text(text):
    if not isinstance(text, str):
        return text
    out = text
    for bad, good in TIKTOK_SAFE_REPLACEMENTS:
        out = out.replace(bad, good).replace(bad.capitalize(), good.capitalize())
    return out


SCENE_TYPES = {
    "chat_demo", "comparison", "stat_card", "bullet_steps",
    "prompt_card", "myth_vs_fact", "checklist_card", "ranking_card",
    "quiz_poll", "before_after",
}

SLOT_HINT = {
    "SANG": "Ca sáng: tin tức AI/công nghệ nhanh. Ưu tiên quiz_poll, stat_card hoặc ranking_card.",
    "TRUA": "Ca trưa: so sánh tính năng/chia sẻ giá trị, tối ưu chi phí thông minh. Ưu tiên quiz_poll, before_after hoặc comparison.",
    "CHIEU": "Ca chiều tan tầm: giải cứu việc văn phòng cuối ngày (Excel, PDF, Báo cáo, Email nhanh). Ưu tiên before_after, bullet_steps hoặc prompt_card.",
    "TOI": "Ca tối: câu lệnh Prompt thực chiến / quy trình tự động hóa sâu. Ưu tiên prompt_card, quiz_poll hoặc bullet_steps.",
}

SLOT_VOICE = {
    "SANG": "vi-VN-HoaiMyNeural",
    "TRUA": "vi-VN-NamMinhNeural",
    "CHIEU": "vi-VN-HoaiMyNeural",
    "TOI": "vi-VN-NamMinhNeural",
}

# Nút CTA biến thiên thông minh theo từng ca phát sóng (Slot-Aware Conversion CTA)

HOOK_ARCHETYPES = [
    "CÔNG THỨC HOOK 1 (Cảnh báo sai lầm): Mở đầu bằng 'Đừng...' hoặc chỉ ra sai lầm 90% người dùng đang mắc phải khiến mất thời gian.",
    "CÔNG THỨC HOOK 2 (Con số & Tốc độ gây sốc): Mở đầu bằng con số đối lập mạnh (VD: '100 trang trong 10 giây', '3 tiếng còn 5 phút').",
    "CÔNG THỨC HOOK 3 (Bí mật thực chiến): Mở đầu kích thích tò mò ('Ít ai biết tính năng ẩn này...', 'Câu lệnh giúp mình tiết kiệm 2 giờ mỗi ngày').",
    "CÔNG THỨC HOOK 4 (Thử thách chọn A/B): Mở đầu thách đố người xem chọn nhanh ('Nếu gặp file 500 dòng, bạn chọn cách A hay B?').",
]

SLOT_CTA_BUTTON = {
    "SANG": "👇 Lấy câu lệnh mẫu ở Bình luận đầu",
    "TRUA": "📋 Copy trọn bộ Prompt dưới Bình luận",
    "CHIEU": "⚡ Lưu ngay & Copy mẫu ở Bình luận",
    "TOI": "👇 Mở Bình luận lấy mẫu dùng ngay",
}

SERIES_RULES = [
    (r"excel|sheet|bảng tính|công thức|csv", "GIẢI CỨU EXCEL"),
    (r"pdf|word|tài liệu|hợp đồng|báo cáo|slide", "TỐI ƯU TÀI LIỆU"),
    (r"email|gmail|thư|họp|biên bản", "AI DÂN VĂN PHÒNG"),
    (r"code|lập trình|python|web|script|tự động", "TỰ ĐỘNG HÓA 30S"),
    (r"sai lầm|đừng|phí tiền|hiểu sai", "SAI LẦM DÙNG AI"),
    (r"prompt|câu lệnh", "PROMPT THỰC CHIẾN"),
]


def _suggest_series_badge(topic, ep_num):
    low = str(topic or "").lower()
    for pat, label in SERIES_RULES:
        if re.search(pat, low):
            return f"{label} #{ep_num}"
    pool = ("MẸO AI VĂN PHÒNG", "PROMPT THỰC CHIẾN", "AI FREE MÀ MẠNH", "TỰ ĐỘNG HÓA 30S")
    return f"{pool[ep_num % len(pool)]} #{ep_num}"


RSS_URLS = [
    "https://news.google.com/rss/search?q=AI+OR+Gemini+OR+ChatGPT+when:2d&hl=vi&gl=VN&ceid=VN:vi",
    "https://vnexpress.net/rss/so-hoa.rss",
]

SCHEMA_EXAMPLE = {
    "badge": "GIẢI CỨU EXCEL #12",
    "youtube_title": "Sửa lỗi file Excel 1.000 dòng chỉ trong 15 giây bằng AI",
    "youtube_title_alt": "Đừng dò tay nữa! Câu lệnh AI bắt sạch lỗi Excel trong 15 giây",
    "bg_theme": "cyber_blue",
    "mascot": True,
    "voice": "vi-VN-HoaiMyNeural",
    "voice_rate": "+12%",
    "hook": {"headline": ["Dòng 1", "Dòng 2", "Dòng nhấn mạnh!"], "voiceover": "..."},
    "scenes": [
        {"type": "quiz_poll", "title": "Bạn đang dùng cách nào?", "option_a": "Hỏi AI câu ngắn 5 chữ",
         "option_b": "Giao vai trò + bảng mẫu", "winner": "B", "vote_split": "84%", "voiceover": "..."},
        {"type": "before_after", "title": "Khác biệt sau 1 câu lệnh", "before_text": "Lọc tay 2 tiếng dễ nhầm số",
         "after_text": "15 giây xuất bảng chuẩn 100%", "speedup": "10X NHANH HƠN", "voiceover": "..."},
        {"type": "chat_demo", "title": "...", "user_prompt": "...", "ai_reply": "...", "voiceover": "..."},
        {"type": "prompt_card", "title": "Câu lệnh mẫu thực chiến", "prompt_text": "Hãy đóng vai chuyên gia...",
         "result_note": "Rút ngắn 80% thời gian", "voiceover": "..."},
        {"type": "myth_vs_fact", "title": "90% người dùng hiểu sai", "myth": "Hỏi AI câu ngắn cụt lủn",
         "fact": "Giao vai trò + bối cảnh + định dạng đầu ra rõ ràng", "voiceover": "..."},
        {"type": "checklist_card", "title": "4 dấu hiệu cần nâng cấp AI",
         "items": ["Thường đọc PDF > 30 trang", "Cần lập bảng dữ liệu chuẩn", "Bị giới hạn lượt hỏi giữa chừng"], "voiceover": "..."},
        {"type": "ranking_card", "title": "Top 3 mẹo AI tiết kiệm giờ làm",
         "ranks": ["Hạng 3: Tóm tắt email dài", "Hạng 2: Tự kiểm tra lỗi Excel", "Hạng 1: Giao việc bằng Prompt mẫu"], "voiceover": "..."},
        {"type": "comparison", "title": "...", "left_title": "...", "left_items": ["..", "..", ".."],
         "right_title": "...", "right_items": ["..", "..", ".."], "voiceover": "..."},
        {"type": "stat_card", "title": "...", "metric": "10X", "summary": "...", "bullets": ["..", ".."], "voiceover": "..."},
        {"type": "bullet_steps", "title": "...", "steps": ["..", "..", ".."], "voiceover": "..."},
    ],
    "cta": {"highlight_metric": "70%", "summary": "Mẫu câu lệnh đầy đủ để sẵn dưới bình luận", "button_text": "📋 Copy trọn bộ Prompt dưới Bình luận", "voiceover": "..."},
    "caption": "Mô tả ngắn 1-2 câu súc tích #meoai #aithucchien #congnghe #shorts",
    "full_prompt": "Hãy đóng vai chuyên gia [lĩnh vực], phân tích [dữ liệu/tài liệu đính kèm], chỉ ra 3 vấn đề quan trọng nhất và xuất kết quả thành bảng gồm: Nguyên nhân, Cách khắc phục, Công thức chuẩn.",
    "pinned_question": "Bạn chọn Cách A hay Cách B? Gõ nhanh 1 chữ dưới bình luận nhé!",
}


def fetch_tech_headlines(limit=8):
    items = []
    for url in RSS_URLS:
        try:
            r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code != 200:
                continue
            root = ET.fromstring(r.content)
            for it in root.findall(".//item/title")[:limit]:
                if it.text and len(it.text.strip()) > 15:
                    items.append(it.text.strip())
        except Exception:
            continue
    return items[:limit]


def _is_debate_or_news_topic(topic):
    low = str(topic or "").lower()
    return bool(re.search(r"cảnh báo|pháp lý|khởi tố|so sánh|tranh cãi|sai lầm|sự thật|tin nóng|nên dùng|hay chọn|vs\b", low))


def build_prompt(topic, slot, recent, theme=None, top_hooks=()):
    avoid = "\n".join(f"- {t}" for t in recent) or "(chưa có)"
    seed_idx = sum(ord(c) for c in f"{topic}|{recent[-1] if recent else ''}")
    chosen_theme = theme if theme in THEMES else THEMES[seed_idx % len(THEMES)]
    prof = THEME_VISUAL_PROFILE[chosen_theme]
    voice = ("vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural")[seed_idx % 2]
    is_debate = _is_debate_or_news_topic(topic)
    cta_btn = (
        "👇 Bạn chọn A hay B? Comment ngay!"
        if is_debate
        else SLOT_CTA_BUTTON.get(slot, "📋 Copy trọn bộ Prompt dưới Bình luận")
    )
    cta_voice_rule = (
        "Trong `cta.voiceover`, đặt 1 câu hỏi ngắn (8-12 từ) mời khán giả chọn phe hoặc nêu quan điểm dưới bình luận; KHÔNG nhắc đến câu lệnh mẫu nếu bài không có Prompt."
        if is_debate
        else "Trong `cta.voiceover`, nhắc cực gọn (8-12 từ) rằng trọn bộ câu lệnh mẫu đã để sẵn dưới phần bình luận để lưu về dùng ngay."
    )
    series_badge = _suggest_series_badge(topic, (seed_idx % 18) + 1)
    hooks_txt = "\n".join("- " + h for h in top_hooks) if top_hooks else "(đang thu thập dữ liệu)"
    return f"""Bạn là biên tập viên YouTube Shorts siêu giữ chân cho kênh 'Thiện AI Thực Chiến' (thời lượng CHUẨN 14-18 giây để kéo tỷ lệ xem hết > 100%).
Chủ đề: {topic}
{SLOT_HINT.get(slot, '')}
Dùng bg_theme = "{chosen_theme}".

Các chủ đề đã làm gần đây (KHÔNG lặp lại góc nhìn/nội dung):
{avoid}

Các video hiệu quả nhất của kênh để học phong cách giật tít Hook:
{hooks_txt}

Yêu cầu BẮT BUỘC (tối ưu tỷ lệ giữ chân 2 giây đầu & APV > 100%):
- Chỉ trả về MỘT đối tượng JSON hợp lệ, đúng cấu trúc mẫu dưới đây, không markdown.
- Tiếng Việt đời thường, tự nhiên như người bạn rành công nghệ chia sẻ; TUYỆT ĐỐI KHÔNG dùng văn phong học thuật khô khan, không mua bán, không số điện thoại/Zalo.
- badge: đặt đúng là "{series_badge}".
- youtube_title: tiêu đề số 1 giật tít tò mò + con số cụ thể (35-56 ký tự), KHÔNG chứa dấu #.
- youtube_title_alt: tiêu đề dự phòng A/B Testing (35-56 ký tự) viết theo góc CẢNH BÁO SAI LẦM hoặc CÂU HỎI GÂY TÒ MÒ khác hẳn youtube_title, KHÔNG chứa dấu #.
- HOOK 2 GIÂY ĐẦU (QUAN TRỌNG SỐ 1 — QUYẾT ĐỊNH 80% LƯỢT XEM):
  + `hook.voiceover` PHẢI là MỘT CÂU TIẾNG VIỆT HOÀN CHỈNH, CÓ ĐỦ CHỦ NGỮ, ĐỘC LẬP 100%, dài 8-12 từ, đánh thẳng vào nỗi đau đời thường hoặc con số gây sốc ngay giây 0:00 (VD: "Đừng tốn 500 nghìn mua ChatGPT Plus trước khi biết mẹo này!").
  + TUYỆT ĐỐI CẤM viết câu cụt đầu, câu bắt đầu bằng chữ thường, hoặc câu bỏ lửng kiểu "và lý do chính là vì...".
  + `hook.headline`: đúng 3 dòng, mỗi dòng tối đa 16 ký tự; dòng cuối là dòng nhấn mạnh. Áp dụng: {HOOK_ARCHETYPES[seed_idx % len(HOOK_ARCHETYPES)]}
- NHỊP ĐỘ SIÊU TỐC 14-18 GIÂY:
  + `scenes`: CHỈ CHỌN ĐÚNG 2 CẢNH đắt giá nhất trong 10 loại: quiz_poll, before_after, chat_demo, prompt_card, myth_vs_fact, checklist_card, ranking_card, comparison, stat_card, bullet_steps (2 cảnh khác loại nhau; ưu tiên có 1 cảnh tương tác `quiz_poll` hoặc `before_after` để kích thích bình luận).
  + Chữ trên màn hình CỰC NGẮN (3-6 từ/mục) để đọc lướt trong 1 giây trên điện thoại.
  + Mỗi `voiceover` dài 10-16 từ; TỔNG TOÀN VIDEO chỉ 42-62 từ để video gói gọn trong 14-18 giây!
- quiz_poll: option_a và option_b mỗi mục tối đa 30 ký tự; winner là "A" hoặc "B"; vote_split dạng "84%".
- before_after: before_text và after_text mỗi mục tối đa 34 ký tự; speedup tối đa 18 ký tự (VD: "10X NHANH HƠN").
- checklist_card: 3 mục ngắn (<= 30 ký tự). ranking_card: 3 mục từ Hạng 3 -> Hạng 2 -> Hạng 1 (<= 30 ký tự).
- prompt_card: prompt_text 10-16 từ dễ đọc; result_note <= 38 ký tự.
- myth_vs_fact: myth và fact mỗi mục <= 38 ký tự.
- comparison: left_items & right_items cùng 3 mục (<= 26 ký tự). bullet_steps: đúng 3 bước (<= 36 ký tự).
- stat_card & cta: metric / highlight_metric bắt đầu bằng con số (vd 10X, 70%, 500K, 15S).
- cta.button_text: đặt đúng là "{cta_btn}". {cta_voice_rule}
- TUYỆT ĐỐI KHÔNG gắn các cụm câu nối lặp lại kiểu "và lý do chính là vì..." ở cuối `cta.voiceover`. Kết câu dứt khoát, tự nhiên!
- full_prompt: trọn bộ câu lệnh Prompt mẫu ĐẦY ĐỦ, CHI TIẾT (30-55 từ, có ngoặc vuông [như thế này]) để ghim dưới bình luận (nếu bài tin tức/tranh luận không cần prompt thì để chuỗi rỗng "").
- pinned_question: 1 câu hỏi cực dễ trả lời bằng 1 từ hoặc chọn A/B dưới bình luận để kéo tương tác.
- mascot={str(prof["mascot"]).lower()}, voice="{voice}", voice_rate="+12%".

Cấu trúc mẫu (CHỈ CHỌN ĐÚNG 2 CẢNH trong scenes):
{json.dumps(SCHEMA_EXAMPLE, ensure_ascii=False, indent=1)}"""


_TRAILING_LOOP_RE = re.compile(
    r"(?:,?\s*(?:và lý do chính là(?: vì)?|bởi vì sự thật là|và điều ít ai để ý là|"
    r"nhưng hãy nhớ một điều là|và bí quyết cốt lõi nằm ở chỗ|bởi ngay lúc này|"
    r"và để hiểu tại sao thì|và thực tế đáng kinh ngạc là|và điều tuyệt vời nhất là|"
    r"và đã bao giờ bạn tự hỏi|nhưng trước hết))+\s*[.,?!…]*$",
    flags=re.I,
)


def _enforce_seamless_loop(hook_obj, cta_obj, topic):
    """Làm sạch triệt để câu Hook giây 0:00 và câu CTA cuối bài:
    - Xóa sạch các đuôi nối lặp bắp còn sót.
    - Đảm bảo Hook luôn viết hoa đầu câu và không bị cụt lửng.
    - Đảm bảo CTA kết thúc dứt khoát, tự nhiên, không bao giờ lặp 2 cụm nối.
    """
    h_vo = _TRAILING_LOOP_RE.sub("", str(hook_obj.get("voiceover", "")).strip()).strip(" ,;:-")
    if h_vo and h_vo[0].islower():
        h_vo = h_vo[0].upper() + h_vo[1:]
    if h_vo and h_vo[-1] not in ".?!":
        h_vo += "!"
    if len(h_vo) < 12:
        h_vo = f"Đừng bỏ qua mẹo {topic} siêu nhanh này!"
    hook_obj["voiceover"] = h_vo

    c_vo = _TRAILING_LOOP_RE.sub("", str(cta_obj.get("voiceover", "")).strip()).strip(" ,;:-")
    if not c_vo or c_vo.lower() == h_vo.lower() or len(c_vo) < 12:
        c_vo = "Lưu ngay mẹo này lại và comment ý kiến của bạn bên dưới nhé!"
    elif c_vo[-1] not in ".?!":
        c_vo += "!"
    cta_obj["voiceover"] = c_vo

def validate(s, slot=""):
    def need(cond, msg):
        if not cond:
            raise ValueError(msg)
    str_list = lambda v, n=1: isinstance(v, list) and len(v) >= n and all(isinstance(x, str) and x.strip() for x in v)
    need(isinstance(s, dict), "không phải object")
    if s.get("bg_theme") not in THEMES:
        s["bg_theme"] = THEMES[0]
    prof = THEME_VISUAL_PROFILE[s["bg_theme"]]
    s["visual_style"] = prof["visual_style"]
    s["hook_layout"] = prof["hook_layout"]
    s["mascot"] = prof["mascot"]
    s.setdefault("badge", "THIỆN AI THỰC CHIẾN")
    if s.get("voice") not in ("vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"):
        s["voice"] = SLOT_VOICE.get(slot, "vi-VN-HoaiMyNeural")
    s.setdefault("voice_rate", "+12%")
    h = s.get("hook")
    need(isinstance(h, dict) and str_list(h.get("headline"), 1) and h.get("voiceover"), "hook sai")
    h["headline"] = [str(x).strip()[:28] for x in h["headline"][:3]]
    need(isinstance(s.get("scenes"), list) and 1 <= len(s["scenes"]) <= 5, "scenes sai")
    for sc in s["scenes"]:
        t = sc.get("type")
        need(t in SCENE_TYPES and sc.get("voiceover") and sc.get("title"), f"scene sai: {t}")
        sc["title"] = str(sc["title"]).strip()[:46]
        if t == "chat_demo":
            need(sc.get("user_prompt") and sc.get("ai_reply"), "chat_demo thiếu trường")
        elif t == "prompt_card":
            need(sc.get("prompt_text"), "prompt_card thiếu prompt_text")
            sc.setdefault("result_note", "Chuẩn xác & tiết kiệm thời gian")
        elif t == "myth_vs_fact":
            need(sc.get("myth") and sc.get("fact"), "myth_vs_fact thiếu myth/fact")
        elif t == "checklist_card":
            need(str_list(sc.get("items"), 2), "checklist_card thiếu items")
            sc["items"] = [str(x).strip()[:52] for x in sc["items"][:4]]
        elif t == "ranking_card":
            need(str_list(sc.get("ranks"), 2), "ranking_card thiếu ranks")
            sc["ranks"] = [str(x).strip()[:52] for x in sc["ranks"][:3]]
        elif t == "comparison":
            need(sc.get("left_title") and sc.get("right_title") and str_list(sc.get("left_items"), 2)
                 and str_list(sc.get("right_items"), 2), "comparison thiếu trường")
            n = min(len(sc["left_items"]), len(sc["right_items"]), 3)
            sc["left_items"] = [str(x).strip()[:36] for x in sc["left_items"][:n]]
            sc["right_items"] = [str(x).strip()[:36] for x in sc["right_items"][:n]]
        elif t == "stat_card":
            need(sc.get("metric") and sc.get("summary"), "stat_card thiếu trường")
            sc["bullets"] = [str(b).strip()[:55] for b in sc.get("bullets", []) if isinstance(b, str)][:3]
        elif t == "bullet_steps":
            need(str_list(sc.get("steps"), 2), "bullet_steps thiếu steps")
            sc["steps"] = [str(x).strip()[:75] for x in sc["steps"][:4]]
        elif t == "quiz_poll":
            need(sc.get("option_a") and sc.get("option_b"), "quiz_poll thiếu option_a/option_b")
            sc["option_a"] = str(sc["option_a"]).strip()[:42]
            sc["option_b"] = str(sc["option_b"]).strip()[:42]
            sc["winner"] = "A" if str(sc.get("winner", "B")).strip().upper() == "A" else "B"
            sc["vote_split"] = str(sc.get("vote_split") or "84%").strip()[:8]
        elif t == "before_after":
            need(sc.get("before_text") and sc.get("after_text"), "before_after thiếu before_text/after_text")
            sc["before_text"] = str(sc["before_text"]).strip()[:46]
            sc["after_text"] = str(sc["after_text"]).strip()[:46]
            sc["speedup"] = str(sc.get("speedup") or "10X NHANH HƠN").strip()[:22]
    c = s.get("cta")
    need(isinstance(c, dict) and c.get("highlight_metric") and c.get("summary") and c.get("voiceover"), "cta sai")
    c["button_text"] = SLOT_CTA_BUTTON.get(slot) or c.get("button_text") or "📋 Copy trọn bộ Prompt dưới Bình luận"
    need(isinstance(s.get("caption"), str) and s["caption"].strip(), "thiếu caption")

    yt_title = re.sub(r"#\S+", "", str(s.get("youtube_title") or "")).strip(" -–—.|")
    if not yt_title:
        clean_cap = re.sub(r"#\S+", "", s["caption"]).strip()
        yt_title = re.split(r"[.!?\n]", clean_cap)[0].strip()
    s["youtube_title"] = sanitize_tiktok_text(yt_title[:70])

    yt_alt = re.sub(r"#\S+", "", str(s.get("youtube_title_alt") or "")).strip(" -–—.|")
    if not yt_alt or yt_alt == s["youtube_title"]:
        yt_alt = f"90% làm sai bước này! {s['youtube_title'][:48]}"
    s["youtube_title_alt"] = sanitize_tiktok_text(yt_alt[:72])

    full_pr = str(s.get("full_prompt") or "").strip()
    if not full_pr:
        for sc in s["scenes"]:
            if sc.get("prompt_text"):
                full_pr = str(sc["prompt_text"]).strip()
                break
    s["full_prompt"] = full_pr[:420]
    s.setdefault("pinned_question", "Bạn chọn Cách A hay Cách B? Gõ nhanh 1 chữ dưới bình luận nhé!")

    all_vo = [h["voiceover"]] + [sc["voiceover"] for sc in s["scenes"]] + [c["voiceover"]]
    total_words = sum(len(str(v).split()) for v in all_vo)
    need(38 <= total_words <= 180, f"tổng số từ voiceover không hợp lý ({total_words} từ)")

    h["voiceover"] = sanitize_tiktok_text(h["voiceover"])
    for sc in s["scenes"]:
        sc["voiceover"] = sanitize_tiktok_text(sc["voiceover"])
    c["voiceover"] = sanitize_tiktok_text(c["voiceover"])
    s["caption"] = sanitize_tiktok_text(s["caption"])
    _enforce_seamless_loop(h, c, s.get("caption", ""))
    return s


def _fallback_script(topic, slot, theme):
    """Kịch bản dự phòng thông minh từ chủ đề nếu toàn bộ 8 model Google AI Studio bị sập 503 cùng lúc."""
    words = topic.split()
    l1 = " ".join(words[:4])[:18] or "Mẹo AI thực chiến"
    l2 = " ".join(words[4:8])[:18] or "giúp tiết kiệm giờ"
    return validate({
        "badge": _suggest_series_badge(topic, 1),
        "youtube_title": f"{topic[:52]} chỉ trong 15 giây",
        "youtube_title_alt": f"Đừng làm tay nữa! Mẹo {topic[:42]} cực nhanh",
        "bg_theme": theme if theme in THEMES else "clean_light",
        "mascot": False,
        "voice": SLOT_VOICE.get(slot, "vi-VN-HoaiMyNeural"),
        "voice_rate": "+12%",
        "hook": {
            "headline": [l1, l2, "Áp dụng ngay!"],
            "voiceover": f"Đừng làm thủ công nữa, mẹo {topic} này rút ngắn hàng giờ làm việc.",
        },
        "scenes": [
            {
                "type": "myth_vs_fact",
                "title": "Cách tiếp cận đúng",
                "myth": "Hỏi AI câu ngắn cụt lủn thiếu ngữ cảnh",
                "fact": "Giao rõ vai trò, dữ liệu và bảng kết quả",
                "voiceover": "Thay vì hỏi chung chung tốn hàng giờ chỉnh sửa, hãy giao rõ vai trò và định dạng bảng đầu ra.",
            },
            {
                "type": "bullet_steps",
                "title": "3 bước thực hiện chuẩn",
                "steps": [
                    "Đính kèm dữ liệu hoặc nội dung gốc",
                    "Dán câu lệnh mẫu kèm yêu cầu xuất bảng",
                    "Đối chiếu nhanh các con số quan trọng",
                ],
                "voiceover": "Chỉ cần tải tài liệu lên, dán câu lệnh mẫu rồi kiểm tra nhanh các con số quan trọng nhất.",
            },
            {
                "type": "stat_card",
                "title": "Hiệu quả thực tế",
                "metric": "5X",
                "summary": "Tăng tốc xử lý việc lặp lại mỗi ngày",
                "bullets": ["Giảm sai sót thủ công", "Áp dụng ngay trong 15 giây"],
                "voiceover": "Quy trình gọn nhẹ này giúp tăng gấp năm lần tốc độ xử lý và giảm hẳn sai sót.",
            },
        ],
        "cta": {
            "highlight_metric": "70%",
            "summary": "Câu lệnh đầy đủ để sẵn dưới bình luận",
            "button_text": SLOT_CTA_BUTTON.get(slot, "📋 Copy trọn bộ Prompt dưới Bình luận"),
            "voiceover": "Trọn bộ câu lệnh mẫu mình ghim sẵn dưới phần bình luận, và lý do bạn nên lưu ngay là vì",
        },
        "caption": f"{topic} cực dễ áp dụng trong 20 giây! #meoai #aithucchien #congnghe #shorts",
        "full_prompt": f"Hãy đóng vai chuyên gia xử lý {topic}, phân tích dữ liệu [đính kèm tại đây], chỉ ra 3 điểm cốt lõi nhất và trình bày kết quả dưới dạng bảng hành động chi tiết để áp dụng ngay.",
        "pinned_question": f"Bạn đã thử dùng AI cho '{topic}' chưa? Để lại bình luận bên dưới nhé!",
    }, slot=slot)


def get_api_keys(explicit_key=None):
    """Lấy danh sách các Gemini API Key dự phòng theo thứ tự: GEMINI_API_KEY, GEMINI_API_KEY_2, GEMINI_API_KEY_3."""
    if explicit_key:
        return [explicit_key]
    keys = []
    for name in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        val = os.environ.get(name, "").strip()
        if val and val not in keys:
            keys.append(val)
    if not keys:
        raise RuntimeError("Thiếu GEMINI_API_KEY")
    return keys


DEAD_KEYS = set()


def _call_with_rotation(model, prompt, keys, parts=None):
    """Thử gọi qua từng API Key; tự động cách ly Key lỗi 403 trong suốt phiên chạy để không tốn lượt gọi thừa."""
    last_err = None
    active_keys = [k for k in keys if k not in DEAD_KEYS] or keys
    for idx, k in enumerate(active_keys):
        try:
            return _call(model, prompt, k, parts=parts), idx + 1
        except Exception as ex:
            last_err = ex
            msg = str(ex)
            if "HTTP 403" in msg:
                DEAD_KEYS.add(k)
                print("[gemini] Key trả HTTP 403 -> tự động cách ly trong phiên chạy, chuyển sang Key sống")
                continue
            if any(code in msg for code in ("HTTP 429", "HTTP 503", "quota", "RESOURCE_EXHAUSTED", "Read timed out", "HTTPSConnectionPool")):
                print(f"[gemini] Key#{idx + 1} ({model}) bận/hết quota -> xoay sang Key kế tiếp")
                continue
            raise
    raise last_err

def _call(model, prompt, key, parts=None):
    req_parts = parts if parts is not None else [{"text": prompt}]
    body = {"contents": [{"parts": req_parts}],
            "generationConfig": {"response_mime_type": "application/json", "temperature": 0.9}}
    r = requests.post(ENDPOINT.format(model=model), headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                      json=body, timeout=55)
    if r.status_code != 200:
        raise RuntimeError(f"{model} HTTP {r.status_code}: {r.text[:180]}")
    data = r.json()
    parts = data["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    return json.loads(text)


def generate_script(topic, slot="", recent=(), theme=None, api_key=None, retries=1, top_hooks=()):
    """Thử lần lượt 8 model x 3 API Key dự phòng; nếu tất cả quá tải thì dùng Fallback Script."""
    keys = get_api_keys(api_key)
    prompt = build_prompt(topic, slot, list(recent), theme, top_hooks=top_hooks)
    for model in MODELS:
        for attempt in range(retries + 1):
            try:
                raw, key_idx = _call_with_rotation(model, prompt, keys)
                if isinstance(raw, dict) and theme in THEMES:
                    raw["bg_theme"] = theme
                script = validate(raw, slot=slot)
                print(f"[gemini] OK model={model} key=#{key_idx} theme={script['bg_theme']} voice={script['voice']} scenes={[x['type'] for x in script['scenes']]}")
                return script
            except Exception as ex:
                msg = str(ex)
                print(f"[gemini] {model} lần {attempt + 1} lỗi: {msg[:150]}")
                if "HTTP 404" in msg or "HTTP 400" in msg:
                    break
                time.sleep(3 * (attempt + 1))
    print("[gemini] CẢNH BÁO: Toàn bộ 8 model Gemini đang quá tải 503 -> kích hoạt Fallback Script để ca phát sóng không bị gián đoạn!")
    return _fallback_script(topic, slot, theme)


def fetch_yt_autocomplete(seeds=("cách dùng ai", "mẹo chatgpt", "dùng ai làm excel", "gemini ai")):
    """Lấy gợi ý tìm kiếm thực tế của người dùng YouTube Việt Nam (không cần API key)."""
    found = []
    for q in seeds:
        try:
            r = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "ds": "yt", "hl": "vi", "gl": "VN", "q": q},
                timeout=6,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if r.status_code == 200:
                arr = r.json()
                if isinstance(arr, list) and len(arr) > 1 and isinstance(arr[1], list):
                    for item in arr[1][:4]:
                        s = str(item).strip()
                        if s and s not in found:
                            found.append(s)
        except Exception:
            continue
    return found[:12]


def _format_insights_block(insights=None):
    if not insights:
        return ""
    parts = []
    if insights.get("comments"):
        parts.append("Câu hỏi / Bình luận thật từ khán giả (ƯU TIÊN làm video trả lời trực tiếp):\n" + "\n".join(f"- {c}" for c in insights["comments"][:5]))
    if insights.get("winners"):
        parts.append("Các chủ đề ĐANG ĐƯỢC XEM & GIỮ CHÂN TỐT NHẤT (hãy đào sâu thêm góc mới thuộc nhóm này):\n" + "\n".join(f"- {w}" for w in insights["winners"][:3]))
    if insights.get("losers"):
        parts.append("Các chủ đề ÍT NGƯỜI XEM (tránh lặp lại kiểu tiếp cận này):\n" + "\n".join(f"- {l}" for l in insights["losers"][:3]))
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


def _pick_fresh_theme(seed_str, offset=0):
    """Xoay vòng đa dạng 8 giao diện theo thời gian + nội dung chủ đề, không bao giờ bị kẹt cứng 1 màu."""
    import zlib
    day_seed = int(time.time() // 3600)
    h = zlib.crc32(str(seed_str or "").encode("utf-8"))
    return THEMES[(day_seed + h + offset) % len(THEMES)]


def generate_topic(slot, recent=(), api_key=None, insights=None):
    keys = get_api_keys(api_key)
    avoid = "\n".join(f"- {t}" for t in recent) or "(chưa có)"
    news_block = ""
    if slot == "SANG":
        headlines = fetch_tech_headlines()
        if headlines:
            news_block = "\nTin tức công nghệ/AI mới nhất hôm nay:\n" + "\n".join(f"- {h}" for h in headlines)
    trends = fetch_yt_autocomplete()
    trend_block = ("\nTừ khóa người Việt ĐANG TÌM NHIỀU trên YouTube:\n" + "\n".join(f"- {x}" for x in trends[:8])) if trends else ""
    ins_block = _format_insights_block(insights)
    prompt = f"""Bạn là biên tập viên YouTube Shorts cho kênh 'Thiện AI Thực Chiến'.
Ca phát sóng: {slot} — {SLOT_HINT.get(slot, '')}{news_block}{trend_block}{ins_block}

Yêu cầu ĐẠI CHÚNG (kéo lượt xem từ người dùng phổ thông — sinh viên, dân văn phòng, người kinh doanh nhỏ):
- Chọn 1 chủ đề CỰC ĐỜI THƯỜNG, có con số/tình huống cụ thể khiến người lướt phải dừng lại ngay (VD: "3 web AI miễn phí thay ChatGPT Plus 500k/tháng", "Sửa file Excel nghìn dòng trong 10 giây bằng 1 câu lệnh").
- TUYỆT ĐỐI CẤM văn phong báo cáo doanh nghiệp khô khan (cấm các cụm kiểu "hạ tầng dữ liệu", "quản trị doanh nghiệp", "ngân sách doanh nghiệp", "dịch thuật chuyên ngành").

Các chủ đề đã làm gần đây (TUYỆT ĐỐI KHÔNG TRÙNG LẶP):
{avoid}

Trả về JSON: {{"topic": "Tên chủ đề đời thường, tò mò 10-16 từ", "bg_theme": "{'|'.join(THEMES)}"}}"""
    for model in MODELS[:5]:
        try:
            res, _ = _call_with_rotation(model, prompt, keys)
            topic = str(res.get("topic", "")).strip()
            if topic:
                return topic, _pick_fresh_theme(topic)
        except Exception:
            time.sleep(2)
    fallback_tp = f"3 mẹo dùng AI miễn phí tiết kiệm 2 giờ mỗi ngày ca {slot}"
    return fallback_tp, _pick_fresh_theme(fallback_tp)


def generate_batch_topics(recent=(), days=3, api_key=None):
    keys = get_api_keys(api_key)
    avoid = "\n".join(f"- {t}" for t in recent) or "(chưa có)"
    headlines = fetch_tech_headlines()
    news_block = "\nTin tức AI/công nghệ mới nhất:\n" + "\n".join(f"- {h}" for h in headlines) if headlines else ""
    slots = ("TRUA", "TOI")
    count = days * len(slots)
    prompt = f"""Bạn là giám đốc nội dung YouTube Shorts kênh 'Thiện AI Thực Chiến'.
Hãy lập kế hoạch {count} chủ đề video ngắn cực đời thường, dễ viral (chia đều TRUA và TOI cho {days} ngày tới).
{news_block}
Các chủ đề đã làm (KHÔNG TRÙNG LẶP):
{avoid}

Trả về JSON: {{"items": [{{"slot": "TRUA", "bg_theme": "clean_light", "topic": "..."}}, ...]}}"""
    for model in MODELS[:5]:
        try:
            res, _ = _call_with_rotation(model, prompt, keys)
            items = res if isinstance(res, list) else res.get("items", [])
            out = []
            for idx, it in enumerate(items[:count]):
                sl = it.get("slot") if it.get("slot") in slots else slots[idx % len(slots)]
                tp = str(it.get("topic", "")).strip()
                if tp:
                    out.append((sl, _pick_fresh_theme(tp, offset=idx), tp))
            if len(out) >= 2:
                return out
        except Exception:
            time.sleep(2)
    return []


def generate_evergreen_topics(slot, count=6, recent=(), api_key=None, insights=None):
    """Sinh danh sách chủ đề EVERGREEN ĐẠI CHÚNG, gây tò mò ngay giây 0:00 cho 2 ca vàng TRUA (11:45) & TOI (20:00)."""
    keys = get_api_keys(api_key)
    avoid = "\n".join(f"- {t}" for t in recent[-35:]) or "(chưa có)"
    focus_map = {
        "TRUA": (
            "Góc giải trí + bất ngờ giờ nghỉ trưa: 3 công cụ AI miễn phí mạnh ngang bản trả phí 500k/tháng, "
            "sai lầm 90% người mới mắc phải khiến ChatGPT/Gemini trả lời dở tệ, so sánh gây tranh cãi (ChatGPT vs Gemini vs NotebookLM), "
            "mẹo dùng AI ngay trên điện thoại ai cũng áp dụng được trong 10 giây"
        ),
        "TOI": (
            "Góc thực chiến đáng lưu lại buổi tối: giải cứu Excel/Word/PDF/PowerPoint trong 15 giây, "
            "câu lệnh Prompt mẫu copy dùng ngay cho dân văn phòng & sinh viên (viết CV, học tiếng Anh, tóm tắt sách/PDF 100 trang, làm slide), "
            "tính năng ẩn cực mạnh trên ChatGPT/Gemini ít người biết"
        ),
    }
    focus = focus_map.get(slot, focus_map["TOI"])
    trends = fetch_yt_autocomplete()
    trend_block = ("\nTừ khóa người Việt ĐANG TÌM KIẾM NHIỀU NHẤT trên YouTube:\n" + "\n".join(f"- {x}" for x in trends[:10])) if trends else ""
    ins_block = _format_insights_block(insights)
    prompt = f"""Bạn là giám đốc nội dung YouTube Shorts chuyên kéo view tự nhiên cho kênh 'Thiện AI Thực Chiến'.
Hãy đề xuất {count} chủ đề video ngắn EVERGREEN (giá trị bền vững, KHÔNG gắn ngày tháng) cho ca {slot}:
Định hướng ca {slot}: {focus}.{trend_block}{ins_block}

Quy tắc VÀNG để người lướt YouTube Shorts dừng lại xem ngay:
- Viết cực ĐỜI THƯỜNG, sát sườn với sinh viên, nhân viên văn phòng, người bán hàng online — có con số cụ thể (10 giây, 500k, 100 trang, 3 web miễn phí...).
- TUYỆT ĐỐI CẤM văn phong học thuật / báo cáo doanh nghiệp B2B (cấm các cụm: "ngân sách doanh nghiệp", "quản trị nhân sự", "hạ tầng dữ liệu", "tài liệu chuyên ngành", "phân tích tài chính doanh nghiệp").
- Dành 60% chủ đề bám sát từ khóa người Việt đang tìm nhiều trên YouTube; nếu có câu hỏi từ khán giả thì biến thành 1 chủ đề trả lời trực tiếp.

Các chủ đề đã có (TUYỆT ĐỐI KHÔNG TRÙNG Ý TƯỞNG):
{avoid}

Trả về JSON đúng định dạng:
{{"items": [{{"bg_theme": "{'|'.join(THEMES)}", "topic": "Tên chủ đề đời thường, hút mắt 10-16 từ"}}, ...]}}"""
    offset = {"TRUA": 1, "TOI": 5}.get(slot, 3)
    for model in MODELS[:5]:
        try:
            res, _ = _call_with_rotation(model, prompt, keys)
            raw_items = res if isinstance(res, list) else res.get("items", [])
            out = []
            for idx, it in enumerate(raw_items[:count]):
                if not isinstance(it, dict):
                    continue
                tp = str(it.get("topic", "")).strip()
                if tp:
                    th = THEMES[(int(time.time() // 60) + offset + idx) % len(THEMES)]
                    out.append((slot, th, tp))
            if out:
                print(f"[gemini] đã sinh {len(out)} chủ đề Evergreen đại chúng cho ca {slot}")
                return out
        except Exception as ex:
            print(f"[gemini] generate_evergreen_topics ({model}) lỗi: {str(ex)[:100]}")
            time.sleep(2)
    return [(slot, THEMES[(offset + int(time.time())) % len(THEMES)], f"3 mẹo dùng AI miễn phí rút ngắn 2 giờ làm việc mỗi ngày ({slot})")]


def generate_comment_reply(video_topic, viewer_comment, api_key=None):
    """Sinh câu trả lời thân thiện, hữu ích và gợi mở thảo luận tiếp (15-32 từ) cho bình luận của khán giả trên YouTube Shorts."""
    keys = get_api_keys(api_key)
    prompt = f"""Bạn là chủ kênh 'Thiện AI Thực Chiến' (chia sẻ mẹo AI & tự động hóa tiếng Việt).
Video có chủ đề: "{video_topic}"
Khán giả vừa bình luận: "{viewer_comment}"

Hãy viết 1 câu trả lời ngắn gọn (14-30 từ), thân thiện, tự nhiên như người thật, giải đáp hoặc cảm ơn đúng trọng tâm và hỏi thêm 1 ý nhỏ để khán giả hào hứng tương tác tiếp. Tuyệt đối không bán hàng, không gắn số điện thoại.
Trả về JSON: {{"reply": "Nội dung câu trả lời"}}"""
    for model in MODELS[:4]:
        try:
            res, _ = _call_with_rotation(model, prompt, keys)
            rep = str(res.get("reply", "")).strip()
            if len(rep) >= 6:
                return rep[:220]
        except Exception:
            continue
    return "Cảm ơn bạn đã chia sẻ nhé! Bạn đang muốn áp dụng mẹo AI này vào công việc cụ thể nào để mình lên tiếp phần sau? 🙌"
