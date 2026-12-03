"""Upload YouTube Shorts + Tự động lên lịch Công khai đúng khung giờ vàng (05:00/11:30/18:00 VN) + Tự đăng Top Comment + Đọc View Analytics."""
import datetime
import json
import os
import re

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

YT_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.readonly",
]
VN = datetime.timezone(datetime.timedelta(hours=7))

# Giờ vàng phát sóng 4 ca/ngày (giờ, phút) theo giờ Việt Nam UTC+7 (cách đều 4-5 tiếng)
SLOT_SCHEDULE_VN = {
    "SANG": (7, 0),     # đi làm/đi học, lướt điện thoại buổi sáng
    "TRUA": (12, 0),    # nghỉ trưa
    "CHIEU": (16, 30),  # tan tầm / giải cứu việc văn phòng cuối ngày
    "TOI": (20, 30),    # khung vàng giải trí buổi tối
}


_RESOLVED_CLIENT = None


def _candidate_clients():
    pairs = []
    raw = os.environ.get("YOUTUBE_CLIENT_SECRET_JSON", "").strip()
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
            box = data.get("installed") or data.get("web") or data
            if box.get("client_id") and box.get("client_secret"):
                pairs.append((box["client_id"], box["client_secret"]))
        except Exception:
            pass
    d_cid = os.environ.get("DRIVE_OAUTH_CLIENT_ID", "").strip()
    d_sec = os.environ.get("DRIVE_OAUTH_CLIENT_SECRET", "").strip()
    if d_cid and d_sec and (d_cid, d_sec) not in pairs:
        pairs.append((d_cid, d_sec))
    if not pairs:
        raise RuntimeError("Thiếu YOUTUBE_CLIENT_SECRET_JSON / DRIVE_OAUTH_CLIENT_ID")
    return pairs


def _build_credentials(scopes=None):
    global _RESOLVED_CLIENT
    from google.auth.transport.requests import Request as GoogleAuthRequest

    rt = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not rt:
        raise RuntimeError("Thiếu YOUTUBE_REFRESH_TOKEN")

    candidates = [_RESOLVED_CLIENT] if _RESOLVED_CLIENT else _candidate_clients()
    last_err = None
    for cid, csec in candidates:
        try:
            creds = Credentials(
                token=None,
                refresh_token=rt,
                client_id=cid,
                client_secret=csec,
                token_uri="https://oauth2.googleapis.com/token",
                scopes=scopes or YT_SCOPES,
            )
            creds.refresh(GoogleAuthRequest())
            _RESOLVED_CLIENT = (cid, csec)
            return creds
        except Exception as ex:
            last_err = ex
            if "unauthorized_client" in str(ex) or "invalid_client" in str(ex):
                continue
            raise
    raise last_err


def _parse_client_secret():
    if _RESOLVED_CLIENT:
        return _RESOLVED_CLIENT
    return _candidate_clients()[0]


def get_youtube_service(scopes=None):
    creds = _build_credentials(scopes=scopes or YT_SCOPES)
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def next_golden_publish_at(slot=""):
    """Tính mốc giờ vàng sắp tới (ISO 8601 UTC).
    - Nếu thời điểm upload cách giờ vàng của ca đó trong khoảng [10 phút .. 11 tiếng] -> lên lịch (Scheduled Public) đúng giờ vàng.
    - Xử lý qua nửa đêm (VD: upload lúc 23:30 VN cho Ca Sáng 07:00 VN hôm sau).
    - Nếu đã qua giờ vàng của ca đó (hoặc sát dưới 10 phút) -> trả None để đăng Công khai (Public) ngay lập tức!
    """
    now_vn = datetime.datetime.now(VN)
    hm = SLOT_SCHEDULE_VN.get(str(slot).upper())
    if not hm:
        return None
    target_vn = now_vn.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    diff_min = (target_vn - now_vn).total_seconds() / 60.0
    if diff_min < -720:
        target_vn += datetime.timedelta(days=1)
        diff_min = (target_vn - now_vn).total_seconds() / 60.0
    if 10 <= diff_min <= 660:
        utc_dt = target_vn.astimezone(datetime.timezone.utc)
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


_PLAYLIST_CACHE = None

SERIES_PLAYLIST_MAP = {
    "GIẢI CỨU EXCEL": (
        "Giải Cứu Excel & Google Sheets Bằng AI",
        "Trọn bộ mẹo xử lý bảng tính, hàm Excel và làm sạch dữ liệu siêu tốc bằng AI tiếng Việt.",
    ),
    "TỐI ƯU TÀI LIỆU": (
        "Tối Ưu Tài Liệu Word, PDF & Slide Bằng AI",
        "Cách tóm tắt PDF dài, soạn báo cáo, hợp đồng và làm slide thuyết trình nhanh gấp 10 lần.",
    ),
    "AI DÂN VĂN PHÒNG": (
        "AI Thực Chiến Cho Dân Văn Phòng",
        "Tự động hóa email, biên bản họp và quy trình làm việc hàng ngày cho dân văn phòng.",
    ),
    "TỰ ĐỘNG HÓA 30S": (
        "Tự Động Hóa Công Việc Trong 30 Giây",
        "Các quy trình tự động hóa không cần biết lập trình giúp tiết kiệm hàng giờ làm việc mỗi ngày.",
    ),
    "SAI LẦM DÙNG AI": (
        "Sai Lầm Khi Dùng AI & Cách Khắc Phục",
        "Những lỗi phổ biến khiến AI trả lời sai hoặc chung chung và cách sửa ngay lập tức.",
    ),
    "PROMPT THỰC CHIẾN": (
        "Kho Câu Lệnh Prompt AI Thực Chiến",
        "Tổng hợp các mẫu câu lệnh Prompt tiếng Việt chuẩn xác, copy dùng ngay cho ChatGPT & Gemini.",
    ),
}


def _resolve_series_info(series_badge="", topic=""):
    clean_badge = re.sub(r"\s*#\d+.*$", "", str(series_badge or "")).strip().upper()
    if clean_badge in SERIES_PLAYLIST_MAP:
        return SERIES_PLAYLIST_MAP[clean_badge]
    low = str(topic or "").lower()
    if re.search(r"excel|sheet|bảng tính|công thức|csv", low):
        return SERIES_PLAYLIST_MAP["GIẢI CỨU EXCEL"]
    if re.search(r"pdf|word|tài liệu|hợp đồng|báo cáo|slide", low):
        return SERIES_PLAYLIST_MAP["TỐI ƯU TÀI LIỆU"]
    if re.search(r"email|gmail|thư|họp|biên bản", low):
        return SERIES_PLAYLIST_MAP["AI DÂN VĂN PHÒNG"]
    if re.search(r"code|lập trình|python|web|script|tự động", low):
        return SERIES_PLAYLIST_MAP["TỰ ĐỘNG HÓA 30S"]
    if re.search(r"sai lầm|đừng|phí tiền|hiểu sai", low):
        return SERIES_PLAYLIST_MAP["SAI LẦM DÙNG AI"]
    return SERIES_PLAYLIST_MAP["PROMPT THỰC CHIẾN"]


def ensure_series_playlist(series_badge="", topic=""):
    """Tìm hoặc tự động tạo Danh sách phát (Playlist) theo Series trên kênh YouTube để kéo xem chuỗi liên hoàn."""
    global _PLAYLIST_CACHE
    pl_title, pl_desc = _resolve_series_info(series_badge, topic)
    try:
        yt_rw = get_youtube_service(["https://www.googleapis.com/auth/youtube.force-ssl"])
        if _PLAYLIST_CACHE is None:
            _PLAYLIST_CACHE = {}
            res = yt_rw.playlists().list(part="snippet", mine=True, maxResults=50).execute()
            for it in res.get("items", []):
                t = str(it.get("snippet", {}).get("title") or "").strip()
                if t:
                    _PLAYLIST_CACHE[t] = it["id"]
        if pl_title in _PLAYLIST_CACHE:
            return _PLAYLIST_CACHE[pl_title], pl_title, yt_rw
        created = yt_rw.playlists().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": pl_title,
                    "description": pl_desc,
                    "defaultLanguage": "vi",
                },
                "status": {"privacyStatus": "public"},
            },
        ).execute()
        pl_id = created["id"]
        _PLAYLIST_CACHE[pl_title] = pl_id
        print(f"[youtube] đã tạo mới Series Playlist: {pl_title!r} ({pl_id})")
        return pl_id, pl_title, yt_rw
    except Exception as ex:
        print(f"[youtube] bỏ qua chuẩn bị Playlist ({ex!r})")
        return "", pl_title, None


def add_video_to_playlist(yt_rw, playlist_id, video_id):
    if not yt_rw or not playlist_id or not video_id:
        return False
    try:
        yt_rw.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }
            },
        ).execute()
        print(f"[youtube] đã gắn video {video_id} vào Series Playlist {playlist_id}")
        return True
    except Exception as ex:
        print(f"[youtube] bỏ qua gắn video vào Playlist ({ex!r})")
        return False


def _split_caption(caption, topic, youtube_title="", full_prompt="", playlist_url="", playlist_title=""):
    tags = re.findall(r"#\S+", caption)
    clean = re.sub(r"#\S+", "", caption).strip()
    raw_title = re.sub(r"#\S+", "", str(youtube_title or "")).strip(" -–—.|")
    if not raw_title:
        raw_title = re.split(r"[.!?\n]", clean)[0].strip() or topic or "Mẹo AI Thực Chiến"
    title = raw_title[:95].strip()

    prompt_block = (
        f"📌 MẪU CÂU LỆNH ĐẦY ĐỦ (Copy dùng ngay):\n“{full_prompt.strip()}”\n\n"
        if full_prompt and full_prompt.strip()
        else ""
    )
    pl_block = (
        f"📂 Xem trọn bộ Series “{playlist_title}”:\n👉 {playlist_url}\n\n"
        if playlist_url
        else ""
    )
    kw_tags = list(dict.fromkeys(["#Shorts", "#MeoAI", "#AIThucChien", "#ThuThuatAI", "#TuDongHoa"] + tags))[:8]
    desc = (
        f"{prompt_block}"
        f"{clean}\n\n"
        f"{pl_block}"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🤖 Thiện AI Thực Chiến (@thiennguyen_ai)\n"
        "⚡ Mẹo AI, ChatGPT, Gemini & Tự động hóa thực chiến tiếng Việt mỗi ngày (07:00 • 12:00 • 16:30 • 20:30).\n"
        "🔔 Bấm Đăng ký kênh để không bỏ lỡ tập tiếp theo trong Series!\n\n"
        + " ".join(kw_tags)
    )
    return title[:100], desc.strip()


def post_top_comment(video_id, comment_text, yt_service=None):
    """Tự động đăng 1 bình luận đầu tiên dưới video YouTube Shorts (dùng scope youtube.force-ssl)."""
    try:
        yt_cmt = yt_service or get_youtube_service(["https://www.googleapis.com/auth/youtube.force-ssl"])
        yt_cmt.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {"snippet": {"textOriginal": comment_text}},
                }
            },
        ).execute()
        print(f"[youtube] đã tự động đăng bình luận Prompt mẫu trên video {video_id}")
        return True
    except Exception as ex:
        print(f"[youtube] bỏ qua đăng bình luận (Prompt đã gắn ở đầu Mô tả: {ex!r})")
        return False


def fetch_retention_analytics(video_ids):
    """Đọc Tỷ lệ giữ chân trung bình (averageViewPercentage %) từ YouTube Analytics API (scope: yt-analytics.readonly)."""
    if not video_ids:
        return {}
    try:
        yta = build(
            "youtubeAnalytics", "v2",
            credentials=_build_credentials(["https://www.googleapis.com/auth/yt-analytics.readonly"]),
            cache_discovery=False,
        )
        today = datetime.datetime.now(VN).date()
        start = (today - datetime.timedelta(days=60)).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")
        res = yta.reports().query(
            ids="channel==MINE",
            startDate=start,
            endDate=end,
            metrics="views,averageViewPercentage,likes,comments",
            dimensions="video",
            filters=f"video=={','.join(video_ids[:40])}",
        ).execute()
        out = {}
        for row in res.get("rows", []):
            vid, v, apv = row[0], int(row[1]), float(row[2])
            out[vid] = {"views": v, "apv": round(apv, 1)}
        return out
    except Exception:
        return {}


def fetch_audience_comments(video_ids, limit=8):
    """Đọc các bình luận/câu hỏi thực tế của người xem dưới các video đã đăng để AI tự tạo nội dung trả lời đúng nhu cầu.
    Lưu ý: YouTube Data API v3 yêu cầu scope `youtube.force-ssl` cho `commentThreads.list`.
    """
    if not video_ids:
        return []
    comments = []
    try:
        yt = get_youtube_service(["https://www.googleapis.com/auth/youtube.force-ssl"])
        for vid in list(reversed(video_ids))[:6]:
            try:
                res = yt.commentThreads().list(
                    part="snippet", videoId=vid, maxResults=5, order="relevance", textFormat="plainText"
                ).execute()
                for it in res.get("items", []):
                    top = it.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
                    txt = str(top.get("textDisplay") or "").strip()
                    if not txt or "MẪU CÂU LỆNH ĐẦY ĐỦ" in txt or "Comment ý kiến của bạn" in txt:
                        continue
                    if len(txt) >= 8:
                        comments.append(txt[:140])
            except Exception:
                continue
    except Exception:
        pass
    return comments[:limit]


def fetch_video_metrics(video_ids):
    """Đọc lượt xem + lượt thích + bình luận + % giữ chân (APV) thực tế và tính điểm chất lượng (Engagement & Retention Score)."""
    if not video_ids:
        return {}
    try:
        yt = get_youtube_service(["https://www.googleapis.com/auth/youtube.readonly"])
        res = yt.videos().list(part="statistics", id=",".join(video_ids[:50])).execute()
        ret_map = fetch_retention_analytics(video_ids)
        out = {}
        for it in res.get("items", []):
            vid = it["id"]
            st = it.get("statistics", {})
            v = int(st.get("viewCount", 0))
            lk = int(st.get("likeCount", 0))
            cm = int(st.get("commentCount", 0))
            apv = ret_map.get(vid, {}).get("apv", 0.0)
            # Trọng số học máy: Views + 35*Likes + 80*Comments + thưởng lớn cho video giữ chân APV > 70%
            apv_bonus = int(max(0.0, apv - 50.0) * 12) if apv else 0
            score = v + lk * 35 + cm * 80 + apv_bonus
            out[vid] = {"views": v, "likes": lk, "comments": cm, "apv": apv, "score": score}
        return out
    except Exception:
        return {}


def fetch_video_views(video_ids):
    """Đọc số lượt xem (viewCount) thực tế (tương thích ngược)."""
    metrics = fetch_video_metrics(video_ids)
    return {vid: m["views"] for vid, m in metrics.items()}


def upload_short(
    video_path, caption, topic="", slot="", auto_public=True,
    pinned_question="", youtube_title="", full_prompt="", series_badge=""
):
    """Upload video lên YouTube Shorts:
    - Tự động tạo/gắn vào Series Playlist trên kênh để tăng Session Watch Time.
    - Gắn trọn bộ Prompt mẫu đầy đủ + link Series Playlist ngay đầu Mô tả và Bình luận đầu tiên.
    """
    pl_id, pl_title, yt_rw = ensure_series_playlist(series_badge=series_badge, topic=topic)
    pl_url = f"https://www.youtube.com/playlist?list={pl_id}" if pl_id else ""

    yt = get_youtube_service(["https://www.googleapis.com/auth/youtube.upload"])
    title, desc = _split_caption(
        caption, topic, youtube_title=youtube_title, full_prompt=full_prompt,
        playlist_url=pl_url, playlist_title=pl_title,
    )
    publish_at = next_golden_publish_at(slot) if auto_public else None
    if not auto_public:
        privacy = "private"
    elif publish_at:
        privacy = "private"  # YouTube API yêu cầu privacyStatus="private" kèm publishAt để Scheduled Public
    else:
        privacy = "public"

    status_body = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at:
        status_body["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": title,
            "description": desc,
            "tags": list(dict.fromkeys([
                "Shorts", "MeoAI", "AIThucChien", "ThuThuatAI", "CongNgheAI",
                "TuDongHoa", "HocAI", "ChatGPT", "GeminiAI",
            ] + [t.lstrip("#") for t in re.findall(r"#\w+", caption)]))[:15],
            "categoryId": "28",
            "defaultLanguage": "vi",
            "defaultAudioLanguage": "vi",
        },
        "status": status_body,
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True, chunksize=4 * 1024 * 1024)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    mode_note = f"Scheduled Public ({publish_at})" if publish_at else privacy.upper()
    print(f"[youtube] upload OK id={vid} title={title!r} mode={mode_note}")

    if pl_id and yt_rw:
        add_video_to_playlist(yt_rw, pl_id, vid)

    comment = format_prompt_comment(full_prompt, pinned_question, playlist_url=pl_url, playlist_title=pl_title)
    if not publish_at and privacy == "public":
        post_top_comment(vid, comment, yt_service=yt_rw)

    return f"https://youtube.com/shorts/{vid}", mode_note


def format_prompt_comment(full_prompt="", pinned_question="", playlist_url="", playlist_title=""):
    q_line = (pinned_question or "").strip() or "Bạn đang tốn nhiều thời gian nhất cho việc nào mỗi ngày? Comment bên dưới nhé!"
    pl_line = f"\n📂 Xem trọn bộ Series “{playlist_title}”: {playlist_url}" if playlist_url else ""
    if full_prompt and str(full_prompt).strip():
        return (
            f"📌 MẪU CÂU LỆNH ĐẦY ĐỦ (Chạm giữ để Copy dùng ngay):\n"
            f"“{str(full_prompt).strip()}”\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"💬 {q_line}{pl_line}"
        )
    return f"💬 {q_line}\n👉 Comment ý kiến của bạn, mình trả lời từng bình luận nhé!{pl_line}"


def backfill_scheduled_comments(rows, check_latest=8):
    """Tối ưu hậu xuất bản 3-trong-1 trên 8 video gần nhất (dùng thống nhất scope youtube.force-ssl):
    1. Thả bù Bình luận đầu tiên (chứa Full Prompt) ngay khi video Scheduled chuyển sang Public.
    2. Tự động trả lời bình luận của khán giả thật bằng AI -> nhân đôi số comment & kéo khán giả quay lại xem lần 2 qua thông báo đẩy.
    3. Tự động đổi sang Tiêu đề dự phòng A/B (`youtube_title_alt`) nếu sau 12-48h video vẫn dưới 180 view để kích đợt đề xuất mới.
    """
    candidates = []
    for r in reversed(rows):
        if r.get("status") != "DA_DANG":
            continue
        ref = str(r.get("video_url_or_drive_id", ""))
        if "|" in ref:
            candidates.append((ref.split("|", 1)[1], r))
        if len(candidates) >= check_latest:
            break
    if not candidates:
        return 0
    try:
        yt_rw = get_youtube_service(["https://www.googleapis.com/auth/youtube.force-ssl"])
        vids = [c[0] for c in candidates]
        res = yt_rw.videos().list(part="snippet,status,statistics", id=",".join(vids)).execute()
        info = {it["id"]: it for it in res.get("items", [])}
    except Exception as ex:
        print(f"[youtube] bỏ qua backfill_scheduled_comments ({ex!r})")
        return 0

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    posted, replied, ab_swapped = 0, 0, 0

    for vid, row in candidates:
        it = info.get(vid)
        if not it:
            continue
        snip = it.get("snippet", {})
        priv = it.get("status", {}).get("privacyStatus")
        if priv != "public":
            continue

        stats = it.get("statistics", {})
        cmts = int(stats.get("commentCount", 0))
        views = int(stats.get("viewCount", 0))
        my_channel_id = snip.get("channelId", "")

        sc_obj = {}
        try:
            sc_obj = json.loads(row.get("script_json") or "{}")
        except Exception:
            pass

        # 1) Thả bù Bình luận đầu tiên chứa Full Prompt + link Series Playlist ngay khi video Scheduled mở Public
        if cmts == 0:
            pl_id, pl_title, _ = ensure_series_playlist(sc_obj.get("badge", ""), row.get("topic", ""))
            pl_url = f"https://www.youtube.com/playlist?list={pl_id}" if pl_id else ""
            cmt = format_prompt_comment(
                sc_obj.get("full_prompt", ""),
                sc_obj.get("pinned_question", ""),
                playlist_url=pl_url,
                playlist_title=pl_title,
            )
            if post_top_comment(vid, cmt, yt_service=yt_rw):
                posted += 1
            continue

        # 2) Tự động trả lời bình luận của khán giả thật (tối đa 3 lượt trả lời/đợt chạy)
        if replied < 3 and cmts >= 1:
            try:
                th_res = yt_rw.commentThreads().list(
                    part="snippet", videoId=vid, maxResults=8, textFormat="plainText"
                ).execute()
                for th in th_res.get("items", []):
                    if replied >= 3:
                        break
                    th_snip = th.get("snippet", {})
                    if int(th_snip.get("totalReplyCount", 0)) > 0 or not th_snip.get("canReply", True):
                        continue
                    top_c = th_snip.get("topLevelComment", {}).get("snippet", {})
                    author_ch = top_c.get("authorChannelId", {}).get("value", "")
                    txt = str(top_c.get("textDisplay") or "").strip()
                    if not txt or (my_channel_id and author_ch == my_channel_id):
                        continue
                    if "MẪU CÂU LỆNH ĐẦY ĐỦ" in txt:
                        continue
                    from gemini_client import generate_comment_reply
                    reply_txt = generate_comment_reply(row.get("topic", ""), txt)
                    yt_rw.comments().insert(
                        part="snippet",
                        body={"snippet": {"parentId": th["id"], "textOriginal": reply_txt}},
                    ).execute()
                    replied += 1
                    print(f"[youtube] đã tự động trả lời khán giả trên video {vid}: {reply_txt!r}")
            except Exception as ex:
                print(f"[youtube] bỏ qua auto-reply trên {vid} ({ex!r})")

        # 3) Tự động A/B Test đổi tiêu đề mới nếu sau 12-48h video vẫn dưới 180 view (tối đa 1 video/đợt)
        alt_title = str(sc_obj.get("youtube_title_alt") or "").strip()
        pub_str = snip.get("publishedAt", "")
        if ab_swapped < 1 and alt_title and views < 180 and pub_str:
            try:
                pub_dt = datetime.datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                age_hours = (now_utc - pub_dt).total_seconds() / 3600.0
                cur_title = str(snip.get("title") or "").strip()
                if 12.0 <= age_hours <= 48.0 and cur_title != alt_title[:95]:
                    upd_snip = {
                        "title": alt_title[:95],
                        "description": snip.get("description", ""),
                        "categoryId": snip.get("categoryId", "28"),
                        "defaultLanguage": snip.get("defaultLanguage", "vi"),
                        "defaultAudioLanguage": snip.get("defaultAudioLanguage", "vi"),
                    }
                    if snip.get("tags"):
                        upd_snip["tags"] = snip["tags"]
                    yt_rw.videos().update(part="snippet", body={"id": vid, "snippet": upd_snip}).execute()
                    ab_swapped += 1
                    print(f"[youtube] A/B Title Swap ({views} views sau {age_hours:.1f}h) trên {vid} -> {alt_title[:95]!r}")
            except Exception as ex:
                print(f"[youtube] bỏ qua A/B title trên {vid} ({ex!r})")

    return posted + replied + ab_swapped
