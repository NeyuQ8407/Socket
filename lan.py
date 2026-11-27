"""
=============================================================================
LAN MESSENGER P2P - PEACH CORAL REDESIGN (v3)
=============================================================================
- Mạng P2P: UDP Discovery + TCP Server & Client (giữ nguyên giao thức cũ,
  tương thích với bản trước)
    UDP : HELLO|Username|TCP_Port|Status|AvatarIndex
    TCP : JSON Lines (text, typing, reaction, file_meta/accept/data/cancel)
- Giao diện mới theo mẫu thiết kế:
    + Header có logo (vẽ lại từ file SVG bằng Pillow) + "Chat • Connect • Share ♥"
    + Sidebar: thẻ hồ sơ, ô tìm kiếm, tab All(số lượng)/Online/Unread,
      danh sách bạn bè có chấm online, huy hiệu chưa đọc
    + Chat: header (avatar, ● Online • ip:port, tìm kiếm / hồ sơ / menu ⋯),
      menu thả xuống, đường kẻ "Hôm nay", bong bóng có avatar mỗi tin,
      reaction, dấu ✓✓, thẻ file kiểu mới, chỉ báo "đang nhập..."
    + Footer: nút đính kèm / emoji tròn, ô nhập dạng pill, nút gửi coral
- Sửa lỗi: bố cục grid bị chồng, EmojiPicker tạo 2 lần, thẻ file mất nút
  khi chuyển hội thoại, trạng thái file không được lưu lại.
Yêu cầu: pip install customtkinter pillow
=============================================================================
"""

import os
import sys
import socket
import threading
import queue
import time
import random
import json
import uuid
import base64
import math
import tempfile
import subprocess
from datetime import datetime
import tkinter as tk
import tkinter.filedialog as fd
import tkinter.messagebox as mb
from PIL import Image, ImageDraw, ImageFont
import customtkinter as ctk

# =============================================================================
# 1. CẤU HÌNH GIAO DIỆN & BẢNG MÀU
# =============================================================================
ctk.set_appearance_mode("light")

C_BG          = "#FCEDE5"   # Nền cửa sổ (đào kem)
C_SIDEBAR     = "#FAE7DE"   # Nền sidebar
C_PROFILE     = "#FCF0EA"   # Thẻ hồ sơ / ô tìm kiếm
C_CHAT_BG     = "#FCF3EE"   # Nền khung chat
C_TEXT        = "#2D2622"
C_CORAL       = "#F8715C"
C_CORAL_DARK  = "#E0553F"
C_MINT        = "#2DB36F"
C_PEER_MSG    = "#EFE4DB"   # Bong bóng bạn bè
C_WHITE       = "#FFFFFF"
C_MY_MSG      = C_CORAL
C_GRAY        = "#8D7F78"
C_HOVER       = "#F6DDD3"
C_SELECTED    = "#F9CFC3"   # Thẻ bạn bè đang chọn
C_INPUT       = "#FBE5DC"   # Ô nhập tin nhắn
C_BTN_SOFT    = "#F5E5DC"   # Nút tròn đính kèm / emoji
C_BORDER      = "#F2D9CF"
C_FILE_BG     = "#FBE6DF"
C_FILE_BORDER = "#F3CDC2"
C_LAVENDER    = "#C5B4E3"
C_SKY         = "#87CEEB"
C_DANGER      = "#E5484D"

THEMES = {
    "Coral": C_CORAL,
    "Mint": C_MINT,
    "Lavender": C_LAVENDER,
    "Sky": C_SKY
}

AVATAR_FILE = "avt.jpg"
AVATAR_SIZE = 40
UDP_PORT = 5001
BROADCAST_IP = '<broadcast>'
DOWNLOADS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Downloads")
os.makedirs(DOWNLOADS_DIR, exist_ok=True)


# =============================================================================
# 2. HÀM TIỆN ÍCH
# =============================================================================
def format_size(size_in_bytes):
    if size_in_bytes < 1024:
        return f"{size_in_bytes} B"
    elif size_in_bytes < 1024 * 1024:
        return f"{size_in_bytes / 1024:.1f} KB"
    elif size_in_bytes < 1024 * 1024 * 1024:
        return f"{size_in_bytes / (1024 * 1024):.1f} MB"
    return f"{size_in_bytes / (1024 * 1024 * 1024):.1f} GB"


def get_file_icon(filename):
    ext = os.path.splitext(filename)[1].lower()
    if ext in ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.svg']:
        return "🖼️"
    elif ext in ['.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv']:
        return "🎬"
    elif ext in ['.mp3', '.wav', '.flac', '.aac', '.ogg', '.m4a']:
        return "🎵"
    elif ext in ['.pdf', '.doc', '.docx', '.txt', '.xls', '.xlsx', '.ppt', '.pptx', '.csv']:
        return "📄"
    elif ext in ['.zip', '.rar', '.7z', '.tar', '.gz']:
        return "📦"
    elif ext in ['.py', '.java', '.c', '.cpp', '.cs', '.js', '.html', '.css', '.json', '.xml']:
        return "💻"
    return "📁"


def _quad(p0, p1, p2, n=14):
    """Làm phẳng đường cong Bézier bậc 2 thành danh sách điểm"""
    pts = []
    for i in range(1, n + 1):
        t = i / n
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        pts.append((x, y))
    return pts


def _load_font(px, bold=True):
    names = (["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, px)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=px)
    except Exception:
        return ImageFont.load_default()


def open_path_in_os(path):
    """Mở thư mục / chọn file trong trình quản lý file (đa nền tảng)"""
    try:
        if sys.platform.startswith("win"):
            if path and os.path.isfile(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                os.startfile(DOWNLOADS_DIR)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", DOWNLOADS_DIR])
        else:
            subprocess.Popen(["xdg-open", DOWNLOADS_DIR])
    except Exception as e:
        print(f"Lỗi mở thư mục: {e}")


# =============================================================================
# 3. AVATAR & LOGO
# =============================================================================
GLOBAL_PIL_AVATARS = []
GLOBAL_PLACEHOLDER_AVATAR = None


def make_placeholder_outline_avatar(target_size=150):
    scale = 4
    s = target_size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((0, 0, s, s), fill="#EAE0D8")
    icon_color = "#7C7469"
    lw = int(3.5 * scale)
    cx = s / 2
    head_r = s * 0.14
    cy_head = s * 0.38
    draw.ellipse((cx - head_r, cy_head - head_r, cx + head_r, cy_head + head_r), outline=icon_color, width=lw)
    body_rx, body_ry, cy_body = s * 0.28, s * 0.22, s * 0.72
    draw.arc((cx - body_rx, cy_body - body_ry, cx + body_rx, cy_body + body_ry), start=180, end=0, fill=icon_color, width=lw)
    return img.resize((target_size, target_size), Image.LANCZOS)


def process_avatar_pil_images(image_path, target_size=150):
    """Cắt avt.jpg thành 4 avatar tròn"""
    global GLOBAL_PLACEHOLDER_AVATAR
    if GLOBAL_PLACEHOLDER_AVATAR is None:
        GLOBAL_PLACEHOLDER_AVATAR = make_placeholder_outline_avatar(target_size)

    if not os.path.exists(image_path):
        return [GLOBAL_PLACEHOLDER_AVATAR.copy() for _ in range(4)]

    try:
        img = Image.open(image_path).convert("RGBA")
        w, h = img.size
        boxes = [(0, 0, w // 2, h // 2), (w // 2, 0, w, h // 2),
                 (0, h // 2, w // 2, h), (w // 2, h // 2, w, h)]
        pil_avatars = []
        for box in boxes:
            cropped = img.crop(box).resize((target_size, target_size), Image.LANCZOS)
            mask = Image.new("L", (target_size, target_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, target_size, target_size), fill=255)
            circ = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
            circ.paste(cropped, (0, 0), mask=mask)
            pil_avatars.append(circ)
        return pil_avatars
    except Exception as e:
        print(f"Lỗi đọc file avatar: {e}")
        return [GLOBAL_PLACEHOLDER_AVATAR.copy() for _ in range(4)]


def process_avatars(image_path, target_size=150, display_size=AVATAR_SIZE):
    global GLOBAL_PIL_AVATARS
    GLOBAL_PIL_AVATARS = process_avatar_pil_images(image_path, target_size=target_size)
    return [ctk.CTkImage(p, size=(display_size, display_size)) for p in GLOBAL_PIL_AVATARS]


_AVATAR_CACHE = {}


def get_avatar_image(avatar_index, size=(AVATAR_SIZE, AVATAR_SIZE), is_online=False):
    """Avatar tròn; is_online=True vẽ chấm xanh mint viền trắng ở góc dưới phải"""
    global GLOBAL_PIL_AVATARS, GLOBAL_PLACEHOLDER_AVATAR
    key = (avatar_index, size[0], size[1], is_online)
    if key in _AVATAR_CACHE:
        return _AVATAR_CACHE[key]

    if GLOBAL_PLACEHOLDER_AVATAR is None:
        GLOBAL_PLACEHOLDER_AVATAR = make_placeholder_outline_avatar(150)
    if not GLOBAL_PIL_AVATARS:
        GLOBAL_PIL_AVATARS = process_avatar_pil_images(AVATAR_FILE, target_size=150)

    try:
        idx = int(avatar_index)
        base_pil = GLOBAL_PLACEHOLDER_AVATAR if idx < 0 else GLOBAL_PIL_AVATARS[idx % len(GLOBAL_PIL_AVATARS)]
    except Exception:
        base_pil = GLOBAL_PLACEHOLDER_AVATAR

    scale = 4
    sw, sh = size[0] * scale, size[1] * scale
    comp = base_pil.resize((sw, sh), Image.LANCZOS).convert("RGBA")

    if is_online:
        d = ImageDraw.Draw(comp)
        dot_r = sw * 0.15
        cx = sw - dot_r - 1 * scale
        cy = sh - dot_r - 1 * scale
        bw = max(2, int(scale * 1.6))
        d.ellipse((cx - dot_r - bw, cy - dot_r - bw, cx + dot_r + bw, cy + dot_r + bw), fill="#FFFFFF")
        d.ellipse((cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r), fill=C_MINT)

    res = comp.resize(size, Image.LANCZOS)
    ctk_img = ctk.CTkImage(light_image=res, dark_image=res, size=size)
    _AVATAR_CACHE[key] = ctk_img
    return ctk_img


# ---- LOGO: vẽ lại từ file SVG (viewBox 0 0 340 120) bằng Pillow -------------
def render_logo_pil(size=128):
    """Biểu tượng bong bóng chat + chấm sao vàng (khung cắt 8..104 x 4..100 của SVG)"""
    ss = 4
    S = size * ss
    k = S / 96.0

    def T(p):
        return ((p[0] - 8) * k, (p[1] - 4) * k)

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Nền tròn đào
    d.ellipse((*T((13, 12)), *T((99, 98))), fill="#FFE0D3")

    # Bong bóng chat coral
    bubble = [(25, 46)]
    bubble += _quad((25, 46), (25, 22), (51, 22))
    bubble += [(68, 22)]
    bubble += _quad((68, 22), (91, 22), (91, 46))
    bubble += [(91, 61)]
    bubble += _quad((91, 61), (91, 82), (68, 82))
    bubble += [(49, 82), (32, 94), (36, 77)]
    bubble += _quad((36, 77), (25, 69), (25, 46))
    d.polygon([T(p) for p in bubble], fill="#F36B57")

    # Khuôn mặt kem
    face = [(42, 47)]
    face += _quad((42, 47), (42, 38), (53, 38))
    face += [(67, 38)]
    face += _quad((67, 38), (78, 38), (78, 49))
    face += [(78, 57)]
    face += _quad((78, 57), (78, 68), (67, 68))
    face += [(54, 68)]
    face += _quad((54, 68), (42, 68), (42, 57))
    d.polygon([T(p) for p in face], fill="#FFF8F0")

    # Mắt
    for ex in (54, 66):
        cx, cy = T((ex, 52))
        d.ellipse((cx - 3 * k, cy - 3 * k, cx + 3 * k, cy + 3 * k), fill="#F36B57")

    # Miệng cười
    smile = [(53, 59)] + _quad((53, 59), (60, 65), (67, 59), 20)
    sp = [T(p) for p in smile]
    w = int(2.5 * k)
    d.line(sp, fill="#F36B57", width=w, joint="curve")
    for (x, y) in (sp[0], sp[-1]):
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill="#F36B57")

    # Chấm vàng + mũi tên nhỏ
    cx, cy = T((86, 20))
    d.ellipse((cx - 7 * k, cy - 7 * k, cx + 7 * k, cy + 7 * k), fill="#F6B65B")
    lw = max(2, int(2 * k))
    d.line([T((85, 7)), T((85, 15))], fill="#F6B65B", width=lw)
    d.line([T((79, 12)), T((85, 7)), T((91, 12))], fill="#F6B65B", width=lw, joint="curve")

    return img.resize((size, size), Image.LANCZOS)


_LOGO_CACHE = {}


def get_logo_image(size=56):
    if size not in _LOGO_CACHE:
        pil = render_logo_pil(max(size * 2, 64))
        _LOGO_CACHE[size] = ctk.CTkImage(light_image=pil, dark_image=pil, size=(size, size))
    return _LOGO_CACHE[size]


def set_window_icon(win):
    """Đặt icon cửa sổ từ logo (Windows .ico, nơi khác dùng iconphoto)"""
    try:
        ico_path = os.path.join(tempfile.gettempdir(), "lan_messenger_logo.ico")
        if not os.path.exists(ico_path):
            render_logo_pil(256).save(ico_path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])

        def apply():
            try:
                if sys.platform.startswith("win"):
                    win.iconbitmap(ico_path)
                else:
                    from PIL import ImageTk
                    win._icon_ref = ImageTk.PhotoImage(render_logo_pil(64))
                    win.iconphoto(True, win._icon_ref)
            except Exception:
                pass
        win.after(300, apply)
    except Exception:
        pass


# =============================================================================
# 3.1 ICON VECTOR (PIL -> CTkImage) - không phụ thuộc font
# =============================================================================
_ICON_CACHE = {}

_HEART_PTS = ([(286, 75)] + _quad((286, 75), (291, 65), (297, 75)) + _quad((297, 75), (303, 65), (308, 75))
              + _quad((308, 75), (303, 86), (297, 89)) + _quad((297, 89), (291, 86), (286, 75)))

_FILE_STYLES = {
    "PDF":  ("#F35A48", "#FBD8CF", ['.pdf']),
    "DOC":  ("#4A7BE8", "#DCE6FB", ['.doc', '.docx', '.rtf', '.odt']),
    "XLS":  ("#2FA66A", "#D6F0E2", ['.xls', '.xlsx', '.csv']),
    "PPT":  ("#F0883A", "#FBE3CF", ['.ppt', '.pptx']),
    "ZIP":  ("#9A6FD8", "#E8DEF7", ['.zip', '.rar', '.7z', '.tar', '.gz']),
    "IMG":  ("#E0679A", "#F9DCE8", ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.svg']),
    "MP3":  ("#3AA9C9", "#D6EEF6", ['.mp3', '.wav', '.flac', '.aac', '.ogg', '.m4a']),
    "MP4":  ("#D9534F", "#F8D9D8", ['.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv']),
    "CODE": ("#4A5568", "#E2E6EC", ['.py', '.java', '.c', '.cpp', '.cs', '.js', '.html', '.css', '.json', '.xml']),
    "TXT":  ("#7C7469", "#ECE7DF", ['.txt', '.md', '.log']),
}


def get_file_type_icon(filename, size=52):
    """Icon loại file bo góc (PDF đỏ coral, DOC xanh, ...) vẽ bằng Pillow"""
    ext = os.path.splitext(filename)[1].lower()
    key = ("filetype", ext, size)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]

    label, fg, bg = "FILE", "#8D7F78", "#EFE6E0"
    for lb, (f, b, exts) in _FILE_STYLES.items():
        if ext in exts:
            label, fg, bg = lb, f, b
            break

    ss = 4
    s = size * ss
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s, s), radius=int(s * 0.25), fill=bg)
    px0, py0, px1, py1 = s * 0.24, s * 0.15, s * 0.76, s * 0.85
    fold = s * 0.16
    d.polygon([(px0 + 6, py0), (px1 - fold, py0), (px1, py0 + fold), (px1, py1 - 6)], fill=fg)
    d.rounded_rectangle((px0, py0, px1, py1), radius=int(s * 0.06), fill=fg)
    d.polygon([(px1 - fold, py0), (px1, py0 + fold), (px1 - fold, py0 + fold)], fill=bg)
    font = _load_font(int(s * (0.15 if len(label) <= 3 else 0.12)))
    d.text(((px0 + px1) / 2, s * 0.58), label, fill="#FFFFFF", font=font, anchor="mm")

    res = img.resize((size, size), Image.LANCZOS)
    ci = ctk.CTkImage(light_image=res, dark_image=res, size=(size, size))
    _ICON_CACHE[key] = ci
    return ci


def get_app_icon(name, size=20, color=None):
    """Icon vector vẽ bằng Pillow, hiển thị sắc nét trên mọi máy"""
    key = (name, size, color)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]

    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lw = max(2, int(scale * 1.7))

    if name == "mascot":
        return get_logo_image(size)

    elif name == "search":
        col = color or "#7C7469"
        r = s * 0.30
        cx, cy = s * 0.42, s * 0.42
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=col, width=lw)
        d.line((cx + r * 0.707, cy + r * 0.707, s * 0.86, s * 0.86), fill=col, width=int(lw * 1.2))

    elif name == "dots":
        col = color or C_CORAL
        r = s * 0.075
        for cx in [s * 0.22, s * 0.5, s * 0.78]:
            d.ellipse((cx - r, s * 0.5 - r, cx + r, s * 0.5 + r), fill=col)

    elif name == "gear":
        col = color or "#6E625B"
        cx, cy = s / 2, s / 2
        r_outer, r_inner, r_hole = s * 0.44, s * 0.31, s * 0.15
        for i in range(8):
            a = i * (2 * math.pi / 8)
            d.line((cx + (r_inner - 2) * math.cos(a), cy + (r_inner - 2) * math.sin(a),
                    cx + r_outer * math.cos(a), cy + r_outer * math.sin(a)), fill=col, width=int(lw * 1.9))
        d.ellipse((cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner), outline=col, width=lw)
        d.ellipse((cx - r_hole, cy - r_hole, cx + r_hole, cy + r_hole), outline=col, width=lw)

    elif name == "user":      # biểu tượng hồ sơ: người trong vòng tròn
        col = color or "#6E625B"
        d.ellipse((lw, lw, s - lw, s - lw), outline=col, width=lw)
        r_h = s * 0.16
        cx, cy_h = s / 2, s * 0.40
        d.ellipse((cx - r_h, cy_h - r_h, cx + r_h, cy_h + r_h), outline=col, width=lw)
        d.arc((s * 0.24, s * 0.52, s * 0.76, s * 0.96), start=200, end=340, fill=col, width=lw)

    elif name == "person":    # người đơn giản (menu)
        col = color or "#6E625B"
        r_h = s * 0.17
        d.ellipse((s / 2 - r_h, s * 0.18, s / 2 + r_h, s * 0.18 + 2 * r_h), fill=col)
        d.pieslice((s * 0.2, s * 0.56, s * 0.8, s * 1.2), 180, 360, fill=col)

    elif name == "palette":
        col = color or "#6E625B"
        d.ellipse((s * 0.1, s * 0.1, s * 0.9, s * 0.9), outline=col, width=lw)
        for (px, py) in [(0.32, 0.40), (0.50, 0.28), (0.68, 0.40)]:
            r = s * 0.065
            d.ellipse((s * px - r, s * py - r, s * px + r, s * py + r), fill=col)
        r = s * 0.10
        d.ellipse((s * 0.60 - r, s * 0.70 - r, s * 0.60 + r, s * 0.70 + r), outline=col, width=lw)

    elif name == "trash":
        col = color or C_DANGER
        d.line((s * 0.18, s * 0.27, s * 0.82, s * 0.27), fill=col, width=lw)
        d.line([(s * 0.40, s * 0.27), (s * 0.40, s * 0.15), (s * 0.60, s * 0.15), (s * 0.60, s * 0.27)], fill=col, width=lw)
        d.line([(s * 0.27, s * 0.34), (s * 0.32, s * 0.86), (s * 0.68, s * 0.86), (s * 0.73, s * 0.34)], fill=col, width=lw, joint="curve")
        d.line((s * 0.42, s * 0.45, s * 0.42, s * 0.74), fill=col, width=lw)
        d.line((s * 0.58, s * 0.45, s * 0.58, s * 0.74), fill=col, width=lw)

    elif name == "eyeoff":
        col = color or "#6E625B"
        d.ellipse((s * 0.08, s * 0.28, s * 0.92, s * 0.72), outline=col, width=lw)
        r = s * 0.11
        d.ellipse((s / 2 - r, s / 2 - r, s / 2 + r, s / 2 + r), outline=col, width=lw)
        d.line((s * 0.16, s * 0.86, s * 0.86, s * 0.14), fill=col, width=int(lw * 1.2))

    elif name == "download":
        col = color or "#6E625B"
        cx = s / 2
        d.line((cx, s * 0.18, cx, s * 0.62), fill=col, width=lw)
        d.line([(cx - s * 0.18, s * 0.46), (cx, s * 0.64), (cx + s * 0.18, s * 0.46)], fill=col, width=lw, joint="curve")
        d.line([(s * 0.2, s * 0.68), (s * 0.2, s * 0.82), (s * 0.8, s * 0.82), (s * 0.8, s * 0.68)], fill=col, width=lw, joint="curve")

    elif name == "folder":
        col = color or "#6E625B"
        d.line([(s * 0.12, s * 0.30), (s * 0.12, s * 0.80), (s * 0.88, s * 0.80), (s * 0.88, s * 0.36),
                (s * 0.46, s * 0.36), (s * 0.38, s * 0.22), (s * 0.12, s * 0.22), (s * 0.12, s * 0.30)],
               fill=col, width=lw, joint="curve")

    elif name == "friends":
        col = color or "#3E3430"
        cx1, cy1, r1 = s * 0.40, s * 0.36, s * 0.15
        d.ellipse((cx1 - r1, cy1 - r1, cx1 + r1, cy1 + r1), outline=col, width=lw)
        d.arc((s * 0.14, s * 0.56, s * 0.66, s * 1.02), start=180, end=360, fill=col, width=lw)
        cx2, cy2, r2 = s * 0.70, s * 0.32, s * 0.12
        d.ellipse((cx2 - r2, cy2 - r2, cx2 + r2, cy2 + r2), outline=col, width=lw)
        d.arc((s * 0.52, s * 0.50, s * 0.90, s * 0.92), start=200, end=360, fill=col, width=lw)

    elif name == "send":
        col = color or "#FFFFFF"
        d.polygon([(s * 0.90, s * 0.10), (s * 0.10, s * 0.45), (s * 0.43, s * 0.56), (s * 0.55, s * 0.90)], fill=col)
        d.line([(s * 0.43, s * 0.56), (s * 0.90, s * 0.10)], fill="#E55C4C", width=max(1, int(scale * 0.8)))

    elif name == "clip":
        col = color or "#2D2622"
        d.arc((s*0.22, s*0.14, s*0.78, s*0.62), start=180, end=0, fill=col, width=lw)
        d.line((s*0.22, s*0.38, s*0.22, s*0.74), fill=col, width=lw)
        d.arc((s*0.22, s*0.50, s*0.68, s*0.88), start=0, end=180, fill=col, width=lw)
        d.line((s*0.68, s*0.36, s*0.68, s*0.69), fill=col, width=lw)
        d.arc((s*0.36, s*0.24, s*0.68, s*0.52), start=180, end=0, fill=col, width=lw)
        d.line((s*0.36, s*0.38, s*0.36, s*0.64), fill=col, width=lw)

    elif name == "smile":
        col = color or "#2D2622"
        cx, cy, r = s / 2, s / 2, s * 0.40
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=col, width=lw)
        er = s * 0.05
        for ex in (0.35, 0.65):
            d.ellipse((s*ex - er, s*0.38 - er, s*ex + er, s*0.38 + er), fill=col)
        d.arc((s*0.28, s*0.36, s*0.72, s*0.74), start=20, end=160, fill=col, width=lw)

    elif name == "close":
        col = color or "#888888"
        p = s * 0.28
        d.line((p, p, s - p, s - p), fill=col, width=lw)
        d.line((p, s - p, s - p, p), fill=col, width=lw)

    elif name == "reply":
        col = color or "#2D2622"
        d.line((s*0.2, s*0.38, s*0.6, s*0.38), fill=col, width=lw)
        d.line((s*0.2, s*0.38, s*0.38, s*0.2), fill=col, width=lw)
        d.line((s*0.2, s*0.38, s*0.38, s*0.56), fill=col, width=lw)
        d.arc((s*0.4, s*0.38, s*0.8, s*0.8), start=270, end=90, fill=col, width=lw)

    elif name == "copy":
        col = color or "#2D2622"
        d.rectangle((s*0.34, s*0.16, s*0.82, s*0.68), outline=col, width=lw)
        d.rectangle((s*0.18, s*0.32, s*0.66, s*0.84), outline=col, width=lw)

    elif name == "check2":    # dấu ✓✓ đã gửi
        col = color or "#B7A39A"
        d.line([(s*0.06, s*0.55), (s*0.26, s*0.74), (s*0.62, s*0.30)], fill=col, width=lw, joint="curve")
        d.line([(s*0.38, s*0.62), (s*0.48, s*0.74), (s*0.92, s*0.26)], fill=col, width=lw, joint="curve")

    elif name == "heart":
        col = color or C_CORAL
        pad = s * 0.08
        pts = [(pad + (x - 286) / 22 * (s - 2 * pad), pad + (y - 65) / 24 * (s - 2 * pad)) for x, y in _HEART_PTS]
        d.polygon(pts, fill=col)

    res_img = img.resize((size, size), Image.LANCZOS)
    ctk_img = ctk.CTkImage(light_image=res_img, dark_image=res_img, size=(size, size))
    _ICON_CACHE[key] = ctk_img
    return ctk_img


# =============================================================================
# 4. NETWORK MANAGER (UDP DISCOVERY + TCP SERVER & CLIENT + FILE P2P)
# =============================================================================
class NetworkManager:
    def __init__(self, username, tcp_port, avatar_index, gui_queue):
        self.username = username
        self.tcp_port = tcp_port
        self.avatar_index = avatar_index
        self.status = "Online"
        self.gui_queue = gui_queue
        self.running = True

        self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.udp_socket.bind(('', UDP_PORT))
        except Exception as e:
            print(f"UDP Bind cảnh báo: {e}")

        self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        for port_candidate in [self.tcp_port] + list(range(10000, 20000)):
            try:
                self.tcp_socket.bind(('', port_candidate))
                self.tcp_port = port_candidate
                break
            except Exception:
                continue
        self.tcp_socket.listen(10)

        self.incoming_files = {}
        self.cancelled_transfers = set()
        self.outgoing_files = {}

    def start(self):
        threading.Thread(target=self.broadcast_presence, daemon=True, name="UDP-Broadcaster").start()
        threading.Thread(target=self.listen_for_peers, daemon=True, name="UDP-Listener").start()
        threading.Thread(target=self.tcp_acceptor, daemon=True, name="TCP-Acceptor").start()

    def update_profile(self, new_username, new_status, new_avatar_index):
        self.username = new_username
        self.status = new_status
        self.avatar_index = new_avatar_index
        self.broadcast_now()

    def broadcast_now(self):
        msg = f"HELLO|{self.username}|{self.tcp_port}|{self.status}|{self.avatar_index}"
        try:
            self.udp_socket.sendto(msg.encode('utf-8'), (BROADCAST_IP, UDP_PORT))
        except Exception:
            try:
                self.udp_socket.sendto(msg.encode('utf-8'), ('255.255.255.255', UDP_PORT))
            except Exception:
                pass

    def broadcast_presence(self):
        while self.running:
            self.broadcast_now()
            time.sleep(3)

    def listen_for_peers(self):
        while self.running:
            try:
                data, addr = self.udp_socket.recvfrom(2048)
                parts = data.decode('utf-8', errors='ignore').split('|')
                if len(parts) >= 4 and parts[0] == "HELLO":
                    peer_tcp_port = int(parts[2])
                    peer_avatar = int(parts[4]) if len(parts) >= 5 and parts[4].lstrip('-').isdigit() else 0
                    if peer_tcp_port == self.tcp_port:
                        continue
                    self.gui_queue.put({
                        "action": "peer_heartbeat",
                        "ip": addr[0],
                        "port": peer_tcp_port,
                        "username": parts[1],
                        "status": parts[3],
                        "avatar_index": peer_avatar,
                        "timestamp": time.time()
                    })
            except Exception:
                if not self.running:
                    break

    def tcp_acceptor(self):
        while self.running:
            try:
                conn, addr = self.tcp_socket.accept()
                threading.Thread(target=self.handle_tcp_connection, args=(conn, addr), daemon=True).start()
            except Exception:
                if not self.running:
                    break

    def handle_tcp_connection(self, conn, addr):
        buffer = b""
        with conn:
            while self.running:
                try:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    buffer += chunk
                    while b'\n' in buffer:
                        line, buffer = buffer.split(b'\n', 1)
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            self.process_packet(json.loads(line.decode('utf-8', errors='ignore')), addr)
                        except Exception as json_err:
                            print(f"Lỗi giải mã JSON packet: {json_err}")
                except Exception:
                    break

    def process_packet(self, packet, addr):
        pkt_type = packet.get("type")
        sender = packet.get("sender", "Bạn bè")
        sender_port = packet.get("sender_port", 0)
        peer_id = f"{addr[0]}:{sender_port}" if sender_port else addr[0]
        base = {"peer_ip": addr[0], "peer_port": sender_port, "peer_id": peer_id, "sender": sender}

        if pkt_type == "text":
            self.gui_queue.put({**base,
                "action": "receive_msg",
                "msg_id": packet.get("msg_id", str(uuid.uuid4())),
                "content": packet.get("content", ""),
                "reply_to": packet.get("reply_to"),
                "timestamp": packet.get("timestamp", datetime.now().strftime("%H:%M")),
                "reactions": packet.get("reactions", {})
            })

        elif pkt_type == "typing":
            self.gui_queue.put({**base, "action": "receive_typing"})

        elif pkt_type == "stop_typing":
            self.gui_queue.put({**base, "action": "receive_stop_typing"})

        elif pkt_type == "reaction":
            self.gui_queue.put({**base,
                "action": "receive_reaction",
                "msg_id": packet.get("msg_id"),
                "emoji": packet.get("emoji")
            })

        elif pkt_type == "file_meta":
            self.gui_queue.put({**base,
                "action": "file_incoming_request",
                "file_id": packet.get("file_id"),
                "filename": packet.get("filename"),
                "filesize": packet.get("filesize", 0)
            })

        elif pkt_type == "file_accept":
            self.gui_queue.put({
                "action": "file_accepted_by_peer",
                "file_id": packet.get("file_id"),
                "peer_ip": addr[0],
                "peer_port": sender_port
            })

        elif pkt_type == "file_cancel":
            file_id = packet.get("file_id")
            self.cancelled_transfers.add(file_id)
            if file_id in self.incoming_files:
                try:
                    self.incoming_files[file_id]["file"].close()
                    if os.path.exists(self.incoming_files[file_id]["path"]):
                        os.remove(self.incoming_files[file_id]["path"])
                except Exception:
                    pass
                del self.incoming_files[file_id]
            self.gui_queue.put({
                "action": "file_cancelled",
                "file_id": file_id,
                "reason": packet.get("reason", "Đối phương đã hủy chuyển file.")
            })

        elif pkt_type == "file_data":
            file_id = packet.get("file_id")
            if file_id in self.cancelled_transfers:
                return
            if file_id in self.incoming_files:
                entry = self.incoming_files[file_id]
                chunk_b64 = packet.get("chunk", "")
                is_done = packet.get("done", False)

                if chunk_b64:
                    raw_data = base64.b64decode(chunk_b64.encode('ascii'))
                    entry["file"].write(raw_data)
                    entry["received"] += len(raw_data)

                filesize = entry["size"]
                received = entry["received"]
                progress = min(1.0, received / filesize) if filesize > 0 else 1.0

                if is_done or received >= filesize:
                    entry["file"].close()
                    save_path = entry["path"]
                    del self.incoming_files[file_id]
                    self.gui_queue.put({
                        "action": "file_progress_update",
                        "file_id": file_id,
                        "progress": 1.0,
                        "status": "Hoàn tất",
                        "is_complete": True,
                        "filepath": save_path
                    })
                else:
                    now = time.time()
                    # <--- CHỈ CẬP NHẬT GIAO DIỆN TỐI ĐA 10 LẦN/GIÂY
                    if now - entry.get("last_update", 0) > 0.1:
                        entry["last_update"] = now
                        self.gui_queue.put({
                            "action": "file_progress_update",
                            "file_id": file_id,
                            "progress": progress,
                            "status": f"Đang nhận {int(progress*100)}% ({format_size(received)}/{format_size(filesize)})",
                            "is_complete": False
                        })

    def send_tcp_packet(self, target_ip, target_port, packet_dict):
        packet_dict["sender_port"] = self.tcp_port
        packet_dict["sender"] = self.username

        def task():
            try:
                line = json.dumps(packet_dict, ensure_ascii=False) + "\n"
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(6)
                s.connect((target_ip, target_port))
                s.sendall(line.encode('utf-8'))
                s.close()
            except Exception:
                pass
        threading.Thread(target=task, daemon=True).start()

    def accept_incoming_file(self, file_id, filename, filesize, sender_ip, sender_port):
        base_name, ext = os.path.splitext(filename)
        save_path = os.path.join(DOWNLOADS_DIR, filename)
        counter = 1
        while os.path.exists(save_path):
            save_path = os.path.join(DOWNLOADS_DIR, f"{base_name}_{counter}{ext}")
            counter += 1
        try:
            fp = open(save_path, "wb")
            self.incoming_files[file_id] = {"file": fp, "path": save_path, "received": 0, "size": filesize}
            self.send_tcp_packet(sender_ip, sender_port, {"type": "file_accept", "file_id": file_id})
        except Exception as e:
            self.gui_queue.put({"action": "file_cancelled", "file_id": file_id,
                                "reason": f"Không thể tạo file lưu: {e}"})

    def decline_incoming_file(self, file_id, sender_ip, sender_port):
        self.cancelled_transfers.add(file_id)
        self.send_tcp_packet(sender_ip, sender_port, {
            "type": "file_cancel", "file_id": file_id, "reason": "Người nhận đã từ chối nhận file."
        })

    def cancel_transfer(self, file_id, target_ip=None, target_port=None):
        self.cancelled_transfers.add(file_id)
        if file_id in self.incoming_files:
            try:
                self.incoming_files[file_id]["file"].close()
                if os.path.exists(self.incoming_files[file_id]["path"]):
                    os.remove(self.incoming_files[file_id]["path"])
            except Exception:
                pass
            del self.incoming_files[file_id]
        if target_ip and target_port:
            self.send_tcp_packet(target_ip, target_port, {
                "type": "file_cancel", "file_id": file_id, "reason": "Người dùng đã hủy truyền file."
            })

    def send_file_stream(self, file_id, filepath, target_ip, target_port):
        """Đọc file, chia chunk 32KB, Base64 và stream qua TCP"""
        def task():
            if not os.path.exists(filepath):
                self.gui_queue.put({"action": "file_cancelled", "file_id": file_id, "reason": "Tệp tin không tồn tại!"})
                return

            filesize = os.path.getsize(filepath)
            sent = 0
            last_update = 0  # <--- BIẾN GIỚI HẠN TỐC ĐỘ CẬP NHẬT
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(10)
                s.connect((target_ip, target_port))

                with open(filepath, "rb") as f:
                    while self.running:
                        if file_id in self.cancelled_transfers:
                            s.sendall((json.dumps({
                                "type": "file_cancel", "file_id": file_id,
                                "sender_port": self.tcp_port, "reason": "Người gửi đã hủy"
                            }) + "\n").encode('utf-8'))
                            break

                        chunk = f.read(32768)
                        if not chunk:
                            s.sendall((json.dumps({
                                "type": "file_data", "file_id": file_id, "chunk": "",
                                "done": True, "sender_port": self.tcp_port
                            }) + "\n").encode('utf-8'))
                            self.gui_queue.put({
                                "action": "file_progress_update", "file_id": file_id,
                                "progress": 1.0, "status": "Hoàn tất", "is_complete": True
                            })
                            break

                        sent += len(chunk)
                        is_done = (sent >= filesize)
                        s.sendall((json.dumps({
                            "type": "file_data", "file_id": file_id,
                            "chunk": base64.b64encode(chunk).decode('ascii'),
                            "done": is_done, "sender_port": self.tcp_port
                        }) + "\n").encode('utf-8'))
                        
                        now = time.time()
                        # <--- CHỈ ĐẨY VÀO HÀNG ĐỢI NẾU ĐÃ QUA 0.1 GIÂY HOẶC ĐÃ XONG
                        if is_done or (now - last_update > 0.1):
                            last_update = now
                            progress = min(1.0, sent / filesize) if filesize > 0 else 1.0
                            self.gui_queue.put({
                                "action": "file_progress_update", "file_id": file_id, "progress": progress,
                                "status": ("Hoàn tất" if is_done else
                                           f"Đang gửi {int(progress*100)}% ({format_size(sent)}/{format_size(filesize)})"),
                                "is_complete": is_done
                            })
                            
                        if is_done:
                            break
                        time.sleep(0.005)
                s.close()
            except Exception as e:
                self.gui_queue.put({"action": "file_cancelled", "file_id": file_id,
                                    "reason": f"Lỗi gửi file: {e}"})
        threading.Thread(target=task, daemon=True, name="FileSenderStream").start()

    def stop(self):
        self.running = False
        for sock in (self.udp_socket, self.tcp_socket):
            try:
                sock.close()
            except Exception:
                pass

# =============================================================================
# 5. TOAST NOTIFICATION
# =============================================================================
class ToastNotification:
    def __init__(self, master):
        self.master = master
        self.container = ctk.CTkFrame(master, fg_color="transparent")
        # Đã xóa lệnh self.container.place(...) ở đây để khung không hiện tĩnh gây che nút Gửi

    def show(self, message, toast_type="info", duration=3000):
        icons = {"info": "ℹ️", "success": "✅", "error": "❌", "warning": "⚠️"}
        styles = {
            "info": (C_WHITE, C_CORAL, C_TEXT),
            "success": ("#E8F8F0", "#4CAF50", "#1B5E20"),
            "error": ("#FFEBEE", "#EF5350", "#B71C1C"),
            "warning": ("#FFF8E1", "#FFA726", "#E65100")
        }
        bg_col, border_col, txt_col = styles.get(toast_type, styles["info"])
        icon = icons.get(toast_type, "ℹ️")

        # Đưa container lên layout khi bắt đầu có thông báo
        self.container.place(relx=0.98, rely=0.96, anchor="se")
        self.container.lift()

        frame = ctk.CTkFrame(self.container, fg_color=bg_col, border_width=1,
                             border_color=border_col, corner_radius=14)
        frame.pack(fill="x", pady=4, padx=4, anchor="e")
        ctk.CTkLabel(frame, text=f"{icon}  {message}", font=("Arial", 11, "bold"),
                     text_color=txt_col, wraplength=300, justify="left").pack(padx=14, pady=8)

        def dismiss():
            try:
                if frame.winfo_exists():
                    frame.destroy()
                # Ẩn hẳn container nếu không còn thông báo nào bên trong
                if not self.container.winfo_children():
                    self.container.place_forget()
            except Exception:
                pass
                
        self.master.after(duration, dismiss)


# =============================================================================
# 6. EMOJI PICKER
# =============================================================================
class EmojiPicker(ctk.CTkFrame):
    """Bảng emoji nổi (dùng place nên không xung đột với grid của ChatWindow)"""
    def __init__(self, master, on_select_emoji, on_close=None):
        super().__init__(master, fg_color=C_WHITE, corner_radius=18, border_width=1, border_color=C_BORDER)
        self.on_select_emoji = on_select_emoji
        self.on_close = on_close

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(header, text="Biểu tượng cảm xúc", font=("Arial", 12, "bold"), text_color=C_TEXT).pack(side="left")
        ctk.CTkButton(header, image=get_app_icon("close", 12, C_GRAY), text="", width=24, height=24,
                      fg_color="transparent", hover_color=C_HOVER, command=self.hide).pack(side="right")

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent", width=320, height=160)
        scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        emojis = [
            "😀", "😃", "😄", "😁", "😆", "😅", "😂", "🤣", "😊", "😇", "🙂", "🙃", "😉", "😌", "😍", "🥰",
            "😘", "😗", "😙", "😚", "😋", "😛", "😜", "🤪", "😝", "🤑", "🤗", "🤭", "🤫", "🤔", "🫡", "🤨",
            "😐", "😑", "😶", "😏", "😒", "🙄", "😬", "😮‍💨", "😔", "😪", "🤤", "😴", "😷", "🤒", "🤕", "🤢",
            "🤮", "🤧", "🥵", "🥶", "🥴", "😵", "🤯", "🤠", "🥳", "😎", "🤓", "🧐", "😕", "😟", "🙁", "😮",
            "😯", "😲", "😳", "🥺", "😦", "😧", "😨", "😥", "😢", "😭", "😱", "😖", "😣", "😞", "😓", "😤",
            "😡", "😠", "🤬", "😈", "👿", "💀", "💩", "👻", "👋", "🤚", "🖐️", "✋", "👌", "🤌", "🤏", "✌️",
            "🤞", "🤟", "🤘", "🤙", "👈", "👉", "👆", "👇", "👍", "👎", "✊", "👊", "🤛", "🤜", "👏", "🙌",
            "🤝", "🙏", "✍️", "💪", "❤️", "🧡", "💛", "💚", "💙", "💜", "🖤", "🤍", "💔", "❣️", "💕", "💖",
            "🔥", "✨", "🎉", "⭐", "💯", "🚀", "☕", "🍕"
        ]
        for idx, emo in enumerate(emojis):
            ctk.CTkButton(
                scroll, text=emo, width=34, height=34, font=("Segoe UI Emoji", 14),
                fg_color="transparent", hover_color=C_HOVER, corner_radius=8,
                command=lambda e=emo: self.on_select_emoji(e)
            ).grid(row=idx // 8, column=idx % 8, padx=1, pady=1)

    def show(self):
        self.place(x=24, rely=1.0, y=-96, anchor="sw")
        self.lift()

    def hide(self):
        self.place_forget()
        if self.on_close:
            self.on_close()


# =============================================================================
# 7. MESSAGE BUBBLE
# =============================================================================
class MessageBubble(ctk.CTkFrame):
    """
    - Bạn bè: avatar bên trái, bong bóng be, giờ nằm bên phải bong bóng.
    - Mình  : bong bóng coral, bên dưới là giờ + dấu ✓✓.
    - Hover: hiện thanh React / Reply / Copy.  Reaction hiển thị dạng pill bên dưới.
    """
    def __init__(self, master, msg_data, is_mine, theme_color=C_CORAL,
                 on_reply=None, on_copy=None, on_react=None, peer_avatar_index=0):
        super().__init__(master, fg_color="transparent")
        self.msg_data = msg_data
        self.msg_id = msg_data.get("msg_id", "")
        self.is_mine = is_mine
        self.theme_color = theme_color
        self.on_reply = on_reply
        self.on_copy = on_copy
        self.on_react = on_react
        self.peer_avatar_index = peer_avatar_index
        self.reactions = msg_data.get("reactions", {})
        self._action_bar_visible = False
        self.build_ui()

    def build_ui(self):
        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="x", padx=(10, 22) if self.is_mine else (14, 10), pady=(2, 2))
        self._outer = outer

        raw_time = self.msg_data.get("timestamp", "")

        if not self.is_mine:
            self._avatar_lbl = ctk.CTkLabel(outer, text="", image=get_avatar_image(self.peer_avatar_index, (38, 38)))
            self._avatar_lbl.pack(side="left", anchor="n", padx=(0, 10))

        content_col = ctk.CTkFrame(outer, fg_color="transparent")
        content_col.pack(side="right" if self.is_mine else "left", anchor="n")

        if not self.is_mine:
            self._time_lbl = ctk.CTkLabel(outer, text=raw_time, font=("Arial", 10), text_color="#B7A39A")
            self._time_lbl.pack(side="left", anchor="s", padx=(10, 0), pady=(0, 6))

        # Thanh action (ẩn) – là con của outer để canh cạnh bong bóng
        self._action_bar = ctk.CTkFrame(outer, fg_color="transparent",width=0, height=0)
        self._build_action_bar()

        # Bong bóng
        bg_col = self.theme_color if self.is_mine else C_PEER_MSG
        self.bubble_frame = ctk.CTkFrame(content_col, fg_color=bg_col, corner_radius=20)
        self.bubble_frame.pack(anchor="e" if self.is_mine else "w")

        reply_to = self.msg_data.get("reply_to")
        if reply_to and isinstance(reply_to, dict):
            quote_bg = "#D9553F" if self.is_mine else "#E1D5CB"
            qf = ctk.CTkFrame(self.bubble_frame, fg_color=quote_bg, corner_radius=10)
            qf.pack(fill="x", padx=10, pady=(8, 2))
            ctk.CTkLabel(qf, text=f"↩ @{reply_to.get('sender', '')}", font=("Arial", 10, "bold"),
                         text_color=C_WHITE if self.is_mine else C_TEXT).pack(anchor="w", padx=8, pady=(4, 0))
            prev = reply_to.get("content", "")
            if len(prev) > 45:
                prev = prev[:45] + "..."
            ctk.CTkLabel(qf, text=prev, font=("Arial", 10, "italic"),
                         text_color=C_WHITE if self.is_mine else "#5E534D").pack(anchor="w", padx=8, pady=(0, 4))

        self.text_label = ctk.CTkLabel(
            self.bubble_frame, text=self.msg_data.get("content", ""),
            font=("Arial", 14), text_color=C_WHITE if self.is_mine else C_TEXT,
            wraplength=400, justify="left", anchor="w"
        )
        self.text_label.pack(padx=18, pady=(8 if reply_to else 12, 12), anchor="w")

        # Reaction
        self.reaction_badge_frame = ctk.CTkFrame(content_col, fg_color="transparent",width=0, height=0)
        self.reaction_badge_frame.pack(anchor="e" if self.is_mine else "w", padx=10, pady=(2, 0))
        self.render_reaction_badges()

        # Giờ + ✓✓ (tin của mình)
        if self.is_mine:
            meta = ctk.CTkFrame(content_col, fg_color="transparent")
            meta.pack(anchor="e", padx=4, pady=(2, 2))
            ctk.CTkLabel(meta, text="", image=get_app_icon("check2", 14, "#B7A39A")).pack(side="right", padx=(4, 0))
            ctk.CTkLabel(meta, text=raw_time, font=("Arial", 10), text_color="#B7A39A").pack(side="right")

        for w in (self.bubble_frame, self.text_label, outer, content_col):
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
        self.bubble_frame.bind("<Button-3>", self.show_context_menu)
        self.text_label.bind("<Button-3>", self.show_context_menu)

    def _build_action_bar(self):
        specs = [("smile", self._show_quick_react),
                 ("reply", lambda: self.on_reply(self.msg_data) if self.on_reply else None),
                 ("copy", lambda: self.on_copy(self.msg_data.get("content", "")) if self.on_copy else None)]
        for icon, cmd in specs:
            b = ctk.CTkButton(self._action_bar, image=get_app_icon(icon, 14, "#5E534D"), text="",
                              width=28, height=28, corner_radius=14, fg_color=C_WHITE,
                              hover_color=C_HOVER, command=cmd)
            b.pack(side="left", padx=1)
            b.bind("<Enter>", self._on_enter)
            b.bind("<Leave>", self._on_leave)
        self._action_bar.bind("<Enter>", self._on_enter)
        self._action_bar.bind("<Leave>", self._on_leave)

    def _on_enter(self, event=None):
        if not self._action_bar_visible:
            self._action_bar_visible = True
            self._action_bar.pack(side="right" if self.is_mine else "left", anchor="center", padx=6)

    def _on_leave(self, event=None):
        self.after(80, self._check_hide)

    def _check_hide(self):
        try:
            x, y = self.winfo_pointerxy()
            w = self.winfo_containing(x, y)
            while w is not None:
                if w is self:
                    return
                w = getattr(w, "master", None)
            if self._action_bar_visible:
                self._action_bar_visible = False
                self._action_bar.pack_forget()
        except Exception:
            pass

    def _show_quick_react(self):
        popup = ctk.CTkToplevel(self)
        popup.overrideredirect(True)
        popup.configure(fg_color=C_WHITE)
        popup.attributes("-topmost", True)
        frame = ctk.CTkFrame(popup, fg_color=C_WHITE, corner_radius=20, border_width=1, border_color=C_BORDER)
        frame.pack(padx=2, pady=2)
        for emo in ["❤️", "😂", "👍", "🥰", "😮", "😢"]:
            ctk.CTkButton(
                frame, text=emo, width=36, height=36, corner_radius=18, fg_color="transparent",
                hover_color=C_HOVER, font=("Segoe UI Emoji", 16),
                command=lambda e=emo: [self.on_react(self.msg_id, e) if self.on_react else None, popup.destroy()]
            ).pack(side="left", padx=3, pady=6)
        popup.update_idletasks()
        x = self.winfo_rootx() + (200 if not self.is_mine else 0)
        y = self.winfo_rooty() - popup.winfo_height() - 6
        popup.geometry(f"+{x}+{max(0, y)}")
        popup.bind("<FocusOut>", lambda e: popup.destroy())
        popup.focus_set()

    def show_context_menu(self, event):
        menu = tk.Menu(self, tearoff=0, bg=C_WHITE, fg=C_TEXT, activebackground=C_SIDEBAR,
                       activeforeground=C_TEXT, font=("Arial", 10))
        if self.on_reply:
            menu.add_command(label="↩  Trả lời", command=lambda: self.on_reply(self.msg_data))
        if self.on_copy:
            menu.add_command(label="📋  Sao chép", command=lambda: self.on_copy(self.msg_data.get("content", "")))
        if self.on_react:
            rm = tk.Menu(menu, tearoff=0, bg=C_WHITE, fg=C_TEXT, activebackground=C_SIDEBAR, activeforeground=C_TEXT)
            for emo in ["❤️", "😂", "👍", "🥰", "😮", "😢"]:
                rm.add_command(label=emo, command=lambda e=emo: self.on_react(self.msg_id, e))
            menu.add_cascade(label="Thả cảm xúc  ▸", menu=rm)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def render_reaction_badges(self):
        for w in self.reaction_badge_frame.winfo_children():
            w.destroy()
        if not self.reactions:
            return
        for emo, users in self.reactions.items():
            count = len(users) if isinstance(users, list) else int(users)
            if count > 0:
                pill = ctk.CTkFrame(self.reaction_badge_frame, fg_color="#FBF1EC", corner_radius=12,
                                    border_width=1, border_color=C_BORDER)
                pill.pack(side="left", padx=2)
                ctk.CTkLabel(pill, text=f"{emo} {count}", font=("Segoe UI Emoji", 11),
                             text_color=C_TEXT).pack(padx=8, pady=1)

    def update_reactions(self, reactions_dict):
        self.reactions = reactions_dict
        self.render_reaction_badges()

    def update_theme_color(self, new_color):
        if self.is_mine:
            self.theme_color = new_color
            self.bubble_frame.configure(fg_color=new_color)

    def set_highlight(self, highlighted=True):
        if highlighted:
            self.bubble_frame.configure(border_width=2, border_color="#FFB300")
        else:
            self.bubble_frame.configure(border_width=0)


# =============================================================================
# 8. FILE TRANSFER CARD
# =============================================================================
class FileTransferCard(ctk.CTkFrame):
    """Thẻ file: icon loại file, tên, dung lượng, thanh tiến trình, nút tải/hủy, giờ"""
    def __init__(self, master, file_data, is_mine, on_accept=None, on_decline=None,
                 on_cancel=None, on_open_folder=None):
        super().__init__(master, fg_color="transparent")
        self.file_data = file_data
        self.file_id = file_data.get("file_id", "")
        self.is_mine = is_mine
        self.filename = file_data.get("filename", "Tệp tin")
        self.filesize = file_data.get("filesize", 0)
        self.status = file_data.get("status", "Chờ xác nhận...")
        self.progress = file_data.get("progress", 0.0)
        self.filepath = file_data.get("filepath", "")
        self.timestamp = file_data.get("timestamp", "")
        self.on_accept = on_accept
        self.on_decline = on_decline
        self.on_cancel = on_cancel
        self.on_open_folder = on_open_folder
        self.build_ui()

    def _is_closed(self):
        s = self.status.lower()
        return s.startswith("đã hủy") or s.startswith("đã từ chối")

    def build_ui(self):
        wrapper = ctk.CTkFrame(self, fg_color="transparent")
        wrapper.pack(side="right" if self.is_mine else "left",
                     padx=(14, 22) if self.is_mine else (62, 14), pady=6)

        self.card = ctk.CTkFrame(wrapper, fg_color=C_FILE_BG, corner_radius=18,
                                 border_width=1, border_color=C_FILE_BORDER)
        self.card.pack()

        body = ctk.CTkFrame(self.card, fg_color="transparent")
        body.pack(fill="x", padx=16, pady=(14, 4))

        ctk.CTkLabel(body, text="", image=get_file_type_icon(self.filename, 54)).pack(side="left", padx=(0, 12))

        mid = ctk.CTkFrame(body, fg_color="transparent")
        mid.pack(side="left", fill="x", expand=True)

        display_name = self.filename
        if len(display_name) > 30:
            display_name = display_name[:15] + "..." + display_name[-12:]
        ctk.CTkLabel(mid, text=display_name, font=("Arial", 13, "bold"),
                     text_color=C_TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(mid, text=format_size(self.filesize), font=("Arial", 12),
                     text_color=C_GRAY, anchor="w").pack(anchor="w")

        pb_row = ctk.CTkFrame(mid, fg_color="transparent")
        pb_row.pack(anchor="w", pady=(6, 0))
        self.pb = ctk.CTkProgressBar(pb_row, width=230, height=6, corner_radius=3,
                                     fg_color="#F0D3CA", progress_color=C_CORAL)
        self.pb.pack(side="left")
        self.pb.set(self.progress)
        self.pct_lbl = ctk.CTkLabel(pb_row, text=f"{int(self.progress * 100)}%", font=("Arial", 10, "bold"),
                                    text_color=C_GRAY, width=40)
        self.pct_lbl.pack(side="left", padx=(6, 0))

        self.btn_frame = ctk.CTkFrame(body, fg_color="transparent", width=0, height=0)
        self.btn_frame.pack(side="right", padx=(14, 0))

        self.bottom_row = ctk.CTkFrame(self.card, fg_color="transparent")
        self.bottom_row.pack(fill="x", padx=16, pady=(0, 10))
        self.status_lbl = ctk.CTkLabel(self.bottom_row, text=self.status, font=("Arial", 10, "italic"),
                                       text_color=C_GRAY, anchor="w")
        self.status_lbl.pack(side="left")
        ctk.CTkLabel(self.bottom_row, text=self.timestamp, font=("Arial", 10),
                     text_color="#B7A39A").pack(side="right")

        self.render_action_buttons()

    def _icon_btn(self, icon, cmd, big=True, fg=C_WHITE, color="#5E534D"):
        sz = 40 if big else 28
        return ctk.CTkButton(self.btn_frame, image=get_app_icon(icon, 20 if big else 12, color), text="",
                             width=sz, height=sz, corner_radius=sz // 2, fg_color=fg,
                             hover_color=C_HOVER, command=cmd)

    def render_action_buttons(self):
        for w in self.btn_frame.winfo_children():
            w.destroy()
        s = self.status.lower()

        if "chờ xác nhận" in s or "yêu cầu" in s:
            if not self.is_mine:
                self._icon_btn("download", lambda: self.on_accept(self.file_id) if self.on_accept else None).pack(side="left", padx=2)
                self._icon_btn("close", lambda: self.on_decline(self.file_id) if self.on_decline else None,
                               big=False, fg="#F6D9D0", color="#7C6A62").pack(side="left", padx=2)
            else:
                self._icon_btn("close", lambda: self.on_cancel(self.file_id) if self.on_cancel else None,
                               big=False, fg="#F6D9D0", color="#7C6A62").pack(side="left", padx=2)

        elif "đang gửi" in s or "đang nhận" in s:
            self._icon_btn("close", lambda: self.on_cancel(self.file_id) if self.on_cancel else None,
                           big=False, fg="#F6D9D0", color="#7C6A62").pack(side="left", padx=2)

        elif "hoàn tất" in s or "hoàn thành" in s:
            if not self.is_mine:
                self._icon_btn("folder", lambda: self.on_open_folder(self.filepath) if self.on_open_folder else None).pack(side="left", padx=2)

    def update_progress(self, percent, status_text=None, filepath=None):
        if self._is_closed():
            return
            
        self.progress = max(0.0, min(1.0, percent))
        new_pct_int = int(self.progress * 100)
        
        needs_repack = False
        if status_text:
            old_status = self.status.lower()
            new_status = status_text.lower()
            
            self.status = status_text
            
            def state_level(s):
                if "chờ" in s or "yêu cầu" in s: return 1
                if "đang" in s: return 2
                return 3
                
            if state_level(old_status) != state_level(new_status):
                needs_repack = True
                
        if filepath:
            self.filepath = filepath
            
        # Throttling (Giảm tải GUI): Chỉ update giao diện khi % thực sự thay đổi hoặc cần vẽ lại nút
        if getattr(self, "_last_pct", -1) != new_pct_int or needs_repack or self.progress >= 1.0:
            self._last_pct = new_pct_int
            self.pb.set(self.progress)
            self.pct_lbl.configure(text=f"{new_pct_int}%")
            if status_text:
                self.status_lbl.configure(text=status_text)
                
        if needs_repack:
            self.render_action_buttons()

    def set_status(self, status_text):
        self.status = status_text
        self.status_lbl.configure(text=status_text)
        self.render_action_buttons()


# =============================================================================
# 9. CHAT WINDOW
# =============================================================================
class ChatWindow(ctk.CTkFrame):
    """
    Hàng grid: 0 header | 1 thanh tìm kiếm | 2 lịch sử chat | 3 typing | 4 reply | 5 footer
    """
    def __init__(self, master, avatars, on_send_message, on_send_file, on_typing_event,
                 on_reaction_event, on_theme_change=None, on_clear_chat=None,
                 on_hide_chat=None, file_callbacks=None):
        super().__init__(master, corner_radius=24, fg_color=C_CHAT_BG)
        self.avatars = avatars
        self.on_send_message = on_send_message
        self.on_send_file = on_send_file
        self.on_typing_event = on_typing_event
        self.on_reaction_event = on_reaction_event
        self.on_theme_change = on_theme_change
        self.on_clear_chat = on_clear_chat
        self.on_hide_chat = on_hide_chat
        self.file_callbacks = file_callbacks or (lambda item: {})

        self.current_peer = None
        self.current_reply = None
        self.my_msg_color = C_CORAL
        self.rendered_bubbles = {}
        self.rendered_file_cards = {}
        self._has_date_sep = False

        self.is_typing_active = False
        self.typing_dot_state = 0
        self.typing_after_id = None
        self.typing_name = ""

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.build_header()
        self.build_chat_area()
        self.build_reply_bar()
        self.build_footer()
        self.build_dropdown_menu()
        self.build_empty_state()
        self.set_active_peer(None)

        self.winfo_toplevel().bind("<Button-1>", self._on_global_click, add="+")

    # ---------------------------------------------------------------- header
    def build_header(self):
        self.header_frame = ctk.CTkFrame(self, height=88, corner_radius=0, fg_color="transparent")
        self.header_frame.grid(row=0, column=0, sticky="ew", padx=6, pady=(4, 0))
        self.header_frame.pack_propagate(False)

        self.header_info = ctk.CTkFrame(self.header_frame, fg_color="transparent")
        self.header_info.pack(side="left", padx=(18, 0), fill="y")

        self.header_avatar_lbl = ctk.CTkLabel(self.header_info, text="", image=get_avatar_image(-1, (56, 56)))
        self.header_avatar_lbl.pack(side="left", padx=(0, 12))

        text_box = ctk.CTkFrame(self.header_info, fg_color="transparent")
        text_box.pack(side="left", fill="y", pady=16)

        self.header_name_lbl = ctk.CTkLabel(text_box, text="Chọn bạn bè để trò chuyện",
                                            font=("Arial", 18, "bold"), text_color=C_TEXT, anchor="w")
        self.header_name_lbl.pack(anchor="w")

        st_row = ctk.CTkFrame(text_box, fg_color="transparent")
        st_row.pack(anchor="w")
        self.header_status_dot = ctk.CTkLabel(st_row, text="", font=("Arial", 11, "bold"), text_color=C_MINT)
        self.header_status_dot.pack(side="left")
        self.header_status_lbl = ctk.CTkLabel(st_row, text="", font=("Arial", 12), text_color=C_GRAY)
        self.header_status_lbl.pack(side="left", padx=(3, 0))

        tools = ctk.CTkFrame(self.header_frame, fg_color="transparent")
        tools.pack(side="right", padx=14, fill="y")

        def tool_btn(icon, cmd):
            b = ctk.CTkButton(tools, image=get_app_icon(icon, 22, "#4A403B"), text="", width=44, height=44,
                              corner_radius=22, fg_color="transparent", hover_color=C_HOVER, command=cmd)
            b.pack(side="left", padx=3, pady=22)
            return b

        self.search_btn = tool_btn("search", self.toggle_search_bar)
        self.profile_btn = tool_btn("user", self.show_peer_info_dialog)
        self.menu_btn = ctk.CTkButton(tools, image=get_app_icon("dots", 22, C_CORAL), text="", width=44, height=44,
                                      corner_radius=22, fg_color="transparent", hover_color="#FBE0D7",
                                      command=self.toggle_menu)
        self.menu_btn.pack(side="left", padx=3, pady=22)

        ctk.CTkFrame(self, height=1, fg_color="#F3E0D7").grid(row=0, column=0, sticky="sew", padx=24)

        # Thanh tìm kiếm (hàng 1, ẩn mặc định)
        self.search_bar_frame = ctk.CTkFrame(self, height=46, fg_color=C_SIDEBAR, corner_radius=14)
        self.search_entry = ctk.CTkEntry(self.search_bar_frame, placeholder_text="Tìm trong cuộc trò chuyện...",
                                         height=32, corner_radius=16, border_width=0, fg_color=C_WHITE)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(12, 10), pady=7)
        self.search_entry.bind("<KeyRelease>", self.on_search_query_change)
        self.search_count_lbl = ctk.CTkLabel(self.search_bar_frame, text="", font=("Arial", 11), text_color=C_GRAY)
        self.search_count_lbl.pack(side="left", padx=5)
        ctk.CTkButton(self.search_bar_frame, image=get_app_icon("close", 12, C_GRAY), text="", width=28, height=28,
                      corner_radius=14, fg_color="transparent", hover_color=C_HOVER,
                      command=self.toggle_search_bar).pack(side="right", padx=10)

    # --------------------------------------------------------- menu thả xuống
    def build_dropdown_menu(self):
        self.menu_frame = ctk.CTkFrame(self, fg_color=C_WHITE, corner_radius=16, border_width=1, border_color=C_BORDER)
        items = [
            ("person", "Xem thông tin bạn bè", self.show_peer_info_dialog, C_TEXT),
            ("palette", "Đổi chủ đề màu sắc", self.show_theme_dialog, C_TEXT),
            ("trash", "Xóa lịch sử trò chuyện", self.confirm_clear_chat, C_DANGER),
            None,
            ("eyeoff", "Ẩn cuộc trò chuyện", self.hide_conversation, C_TEXT),
        ]
        for it in items:
            if it is None:
                ctk.CTkFrame(self.menu_frame, height=1, fg_color="#F0E3DC").pack(fill="x", padx=14, pady=4)
                continue
            icon, label, fn, col = it
            ctk.CTkButton(
                self.menu_frame, image=get_app_icon(icon, 18, col), text="  " + label, compound="left",
                anchor="w", width=240, height=38, corner_radius=10, fg_color="transparent",
                hover_color=C_HOVER, text_color=col, font=("Arial", 13),
                command=lambda f=fn: (self.hide_menu(), f())
            ).pack(padx=8, pady=(8 if it is items[0] else 1, 8 if it is items[-1] else 1))

    def toggle_menu(self):
        if not self.current_peer:
            return
        if self.menu_frame.winfo_ismapped():
            self.hide_menu()
        else:
            self.menu_frame.place(relx=1.0, x=-24, y=76, anchor="ne")
            self.menu_frame.lift()
            self.menu_btn.configure(fg_color="#FBE0D7")

    def hide_menu(self):
        self.menu_frame.place_forget()
        self.menu_btn.configure(fg_color="transparent")

    def _on_global_click(self, event):
        if not self.menu_frame.winfo_ismapped():
            return
        w = event.widget
        while w is not None:
            if w is self.menu_frame or w is self.menu_btn:
                return
            w = getattr(w, "master", None)
        self.hide_menu()

    # ------------------------------------------------------------- khung chat
    def build_chat_area(self):
        self.chat_history = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.chat_history.grid(row=2, column=0, sticky="nsew", padx=(10, 6), pady=(4, 4))

        self.typing_frame = ctk.CTkFrame(self, fg_color="#F3E4DB", corner_radius=18)
        self.typing_dots_lbl = ctk.CTkLabel(self.typing_frame, text="●  ○  ○", font=("Arial", 8), text_color="#C7A99B")
        self.typing_dots_lbl.pack(side="left", padx=(14, 6), pady=6)
        self.typing_label = ctk.CTkLabel(self.typing_frame, text="", font=("Arial", 11), text_color="#5E534D")
        self.typing_label.pack(side="left", padx=(0, 14), pady=6)

    def build_reply_bar(self):
        self.reply_bar_frame = ctk.CTkFrame(self, height=42, fg_color=C_SIDEBAR, corner_radius=12)
        self.reply_indicator = ctk.CTkFrame(self.reply_bar_frame, width=4, fg_color=C_CORAL)
        self.reply_indicator.pack(side="left", fill="y", padx=(15, 10), pady=6)
        self.reply_text_lbl = ctk.CTkLabel(self.reply_bar_frame, text="", font=("Arial", 11), text_color=C_TEXT, anchor="w")
        self.reply_text_lbl.pack(side="left", fill="x", expand=True, pady=6)
        ctk.CTkButton(self.reply_bar_frame, image=get_app_icon("close", 11, C_GRAY), text="", width=26, height=26,
                      corner_radius=13, fg_color="transparent", hover_color=C_HOVER,
                      command=self.cancel_reply).pack(side="right", padx=15)

    def build_footer(self):
        self.footer_frame = ctk.CTkFrame(self, height=88, corner_radius=0, fg_color="transparent")
        self.footer_frame.grid(row=5, column=0, sticky="ew", padx=6, pady=(0, 6))
        self.footer_frame.pack_propagate(False)

        self.attach_btn = ctk.CTkButton(self.footer_frame, image=get_app_icon("clip", 24, "#2C2C2C"), text="",
                                        width=58, height=58, corner_radius=29, fg_color=C_BTN_SOFT,
                                        hover_color="#EFD3C8", command=self.on_send_file)
        self.attach_btn.pack(side="left", padx=(16, 8), pady=15)

        self.emoji_btn = ctk.CTkButton(self.footer_frame, image=get_app_icon("smile", 24, "#2C2C2C"), text="",
                                       width=58, height=58, corner_radius=29, fg_color=C_BTN_SOFT,
                                       hover_color="#EFD3C8", command=self.toggle_emoji_picker)
        self.emoji_btn.pack(side="left", padx=(0, 12), pady=15)

        self.msg_entry = ctk.CTkEntry(self.footer_frame, placeholder_text="Nhập tin nhắn...", height=54,
                                      corner_radius=27, border_width=0, fg_color=C_INPUT, text_color=C_TEXT,
                                      font=("Arial", 14), placeholder_text_color="#B79A8E")
        self.msg_entry.pack(side="left", fill="x", expand=True, pady=15)
        self.msg_entry.bind("<Return>", lambda e: self.trigger_send())
        self.msg_entry.bind("<Key>", lambda e: self.on_typing_event())

        self.send_btn = ctk.CTkButton(self.footer_frame, image=get_app_icon("send", 26, "#FFFFFF"), text="",
                                      width=96, height=58, corner_radius=29, fg_color=self.my_msg_color,
                                      hover_color=C_CORAL_DARK, command=self.trigger_send)
        self.send_btn.pack(side="left", padx=(12, 16), pady=15)

        self.emoji_picker = EmojiPicker(self, on_select_emoji=self.insert_emoji)

    def build_empty_state(self):
        self.empty_state_frame = ctk.CTkFrame(self, fg_color=C_CHAT_BG, corner_radius=24)
        box = ctk.CTkFrame(self.empty_state_frame, fg_color="transparent")
        box.place(relx=0.5, rely=0.45, anchor="center")
        ctk.CTkLabel(box, text="", image=get_logo_image(110)).pack(pady=(0, 10))
        ctk.CTkLabel(box, text="LAN Messenger", font=("Arial", 22, "bold"), text_color=C_TEXT).pack(pady=(0, 6))
        ctk.CTkLabel(box, text="Chọn một người để bắt đầu trò chuyện", font=("Arial", 13), text_color=C_GRAY).pack()
        ctk.CTkLabel(box, text="Tự động phát hiện bạn bè trong cùng mạng nội bộ.", font=("Arial", 11, "italic"),
                     text_color="#B9A79E").pack(pady=(12, 0))

    # ------------------------------------------------------------ hội thoại
    def set_active_peer(self, peer_dict):
        self.current_peer = peer_dict
        self.hide_menu()
        self.show_typing(False)
        if not peer_dict:
            self.empty_state_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.empty_state_frame.lift()
            for w in (self.msg_entry, self.send_btn, self.attach_btn, self.emoji_btn):
                w.configure(state="disabled")
            self.header_name_lbl.configure(text="Chưa chọn hội thoại")
            self.header_status_dot.configure(text="")
            self.header_status_lbl.configure(text="")
            self.header_avatar_lbl.configure(image=get_avatar_image(-1, (56, 56)))
        else:
            self.empty_state_frame.place_forget()
            for w in (self.msg_entry, self.send_btn, self.attach_btn, self.emoji_btn):
                w.configure(state="normal")
            self.update_header(peer_dict)
            self.msg_entry.focus()

    def update_header(self, peer_dict):
        self.current_peer = peer_dict
        online = peer_dict.get("status") == "Online"
        self.header_avatar_lbl.configure(image=get_avatar_image(peer_dict.get("avatar_index", 0), (56, 56), online))
        self.header_name_lbl.configure(text=peer_dict["username"])
        addr = f"{peer_dict.get('ip', '')}:{peer_dict.get('port', '')}"
        if online:
            self.header_status_dot.configure(text="●", text_color=C_MINT)
            self.header_status_lbl.configure(text=f"Online  •  {addr}")
        else:
            self.header_status_dot.configure(text="●", text_color="#B7A39A")
            self.header_status_lbl.configure(text=f"{peer_dict.get('status', 'Offline')}  •  {addr}")

    def _reset_history_view(self):
        self.rendered_bubbles.clear()
        self.rendered_file_cards.clear()
        self._has_date_sep = False
        for w in self.chat_history.winfo_children():
            w.destroy()

    def load_conversation(self, peer_dict, history):
        self.set_active_peer(peer_dict)
        self._reset_history_view()
        for item in history:
            if item["type"] == "text":
                self.render_bubble(item)
            elif item["type"] == "file":
                self.render_file_card(item, **self.file_callbacks(item))
        self.scroll_to_bottom()

    def _ensure_date_sep(self):
        if self._has_date_sep:
            return
        self._has_date_sep = True
        row = ctk.CTkFrame(self.chat_history, fg_color="transparent")
        row.pack(pady=(6, 10))
        ctk.CTkFrame(row, width=90, height=1, fg_color="#E8D3C9").pack(side="left", pady=1)
        ctk.CTkLabel(row, text="Hôm nay", font=("Arial", 12), text_color=C_GRAY).pack(side="left", padx=14)
        ctk.CTkFrame(row, width=90, height=1, fg_color="#E8D3C9").pack(side="left", pady=1)

    def render_bubble(self, msg_data):
        self._ensure_date_sep()
        is_mine = msg_data.get("is_mine", False)
        av_idx = self.current_peer.get("avatar_index", 0) if self.current_peer else 0
        bubble = MessageBubble(
            self.chat_history, msg_data=msg_data, is_mine=is_mine, theme_color=self.my_msg_color,
            on_reply=self.start_reply, on_copy=self.copy_message, on_react=self.on_reaction_event,
            peer_avatar_index=av_idx
        )
        bubble.pack(fill="x", pady=6)
        if "msg_id" in msg_data:
            self.rendered_bubbles[msg_data["msg_id"]] = bubble
        self.scroll_to_bottom()

    def render_file_card(self, file_data, on_accept=None, on_decline=None, on_cancel=None, on_open_folder=None):
        self._ensure_date_sep()
        card = FileTransferCard(self.chat_history, file_data=file_data, is_mine=file_data.get("is_mine", False),
                                on_accept=on_accept, on_decline=on_decline, on_cancel=on_cancel,
                                on_open_folder=on_open_folder)
        card.pack(fill="x", pady=4)
        if "file_id" in file_data:
            self.rendered_file_cards[file_data["file_id"]] = card
        self.scroll_to_bottom()

    def add_system_message(self, text):
        pill = ctk.CTkFrame(self.chat_history, fg_color=C_HOVER, corner_radius=12)
        pill.pack(pady=6)
        ctk.CTkLabel(pill, text=text, font=("Arial", 11, "italic"), text_color=C_TEXT).pack(padx=14, pady=3)
        self.scroll_to_bottom()

    def scroll_to_bottom(self):
        def go():
            try:
                self.chat_history._parent_canvas.yview_moveto(1.0)
            except Exception:
                pass
        self.after(80, go)

    def trigger_send(self):
        text = self.msg_entry.get().strip()
        if not text:
            return
        self.msg_entry.delete(0, 'end')
        reply_target = self.current_reply
        self.cancel_reply()
        self.on_send_message(text, reply_target)

    def start_reply(self, target_msg):
        self.current_reply = {"msg_id": target_msg.get("msg_id"), "sender": target_msg.get("sender"),
                              "content": target_msg.get("content")}
        preview = target_msg.get("content", "")
        if len(preview) > 50:
            preview = preview[:50] + "..."
        self.reply_text_lbl.configure(text=f"Đang trả lời @{target_msg.get('sender')}: \"{preview}\"")
        self.reply_bar_frame.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 4))
        self.msg_entry.focus()

    def cancel_reply(self):
        self.current_reply = None
        self.reply_bar_frame.grid_forget()

    def copy_message(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        if hasattr(self.master, "toast"):
            self.master.toast.show("Đã sao chép tin nhắn vào bộ nhớ tạm! 📋", "info")

    def toggle_emoji_picker(self):
        if self.emoji_picker.winfo_ismapped():
            self.emoji_picker.hide()
        else:
            self.emoji_picker.show()

    def insert_emoji(self, emo):
        self.msg_entry.insert('insert', emo)
        self.msg_entry.focus()

    # ------------------------------------------------------- đang nhập...
    def show_typing(self, is_typing, sender_name=""):
        if is_typing:
            self.typing_name = sender_name
            self.typing_label.configure(text=f"{sender_name} đang nhập...")
            self.typing_frame.grid(row=3, column=0, sticky="w", padx=26, pady=(0, 6))
            if not self.is_typing_active:
                self.is_typing_active = True
                self.animate_typing_dots()
        else:
            self.is_typing_active = False
            if self.typing_after_id:
                try:
                    self.after_cancel(self.typing_after_id)
                except Exception:
                    pass
                self.typing_after_id = None
            self.typing_frame.grid_forget()

    def animate_typing_dots(self):
        if not self.is_typing_active:
            return
        frames = ["●  ○  ○", "○  ●  ○", "○  ○  ●"]
        self.typing_dots_lbl.configure(text=frames[self.typing_dot_state % 3])
        self.typing_dot_state += 1
        self.typing_after_id = self.after(400, self.animate_typing_dots)

    # ------------------------------------------------------------ tìm kiếm
    def toggle_search_bar(self):
        if self.search_bar_frame.winfo_ismapped():
            self.search_bar_frame.grid_forget()
            for b in self.rendered_bubbles.values():
                b.set_highlight(False)
            self.search_entry.delete(0, 'end')
            self.search_count_lbl.configure(text="")
        else:
            self.search_bar_frame.grid(row=1, column=0, sticky="ew", padx=20, pady=(6, 0))
            self.search_entry.focus()

    def on_search_query_change(self, event=None):
        query = self.search_entry.get().strip().lower()
        if not query:
            for b in self.rendered_bubbles.values():
                b.set_highlight(False)
            self.search_count_lbl.configure(text="")
            return
        count = 0
        for bubble in self.rendered_bubbles.values():
            hit = query in bubble.msg_data.get("content", "").lower()
            bubble.set_highlight(hit)
            count += 1 if hit else 0
        self.search_count_lbl.configure(text=f"Tìm thấy: {count}")

    # ----------------------------------------------------------- hộp thoại
    def show_peer_info_dialog(self):
        if not self.current_peer:
            return
        top = ctk.CTkToplevel(self)
        top.title("Thông tin bạn bè")
        top.geometry("340x360")
        top.resizable(False, False)
        top.configure(fg_color=C_WHITE)
        top.transient(self)
        online = self.current_peer.get("status") == "Online"
        ctk.CTkLabel(top, text="", image=get_avatar_image(self.current_peer.get("avatar_index", 0),
                                                           (84, 84), online)).pack(pady=(24, 10))
        ctk.CTkLabel(top, text=self.current_peer["username"], font=("Arial", 18, "bold"), text_color=C_TEXT).pack()
        info = ctk.CTkFrame(top, fg_color=C_SIDEBAR, corner_radius=16)
        info.pack(fill="both", expand=True, padx=24, pady=18)
        for label, val in [("Địa chỉ IP:", self.current_peer.get("ip", "Unknown")),
                           ("Cổng TCP:", str(self.current_peer.get("port", "Unknown"))),
                           ("Trạng thái:", self.current_peer.get("status", "Online"))]:
            r = ctk.CTkFrame(info, fg_color="transparent")
            r.pack(fill="x", padx=14, pady=8)
            ctk.CTkLabel(r, text=label, font=("Arial", 12, "bold"), text_color=C_TEXT).pack(side="left")
            ctk.CTkLabel(r, text=val, font=("Arial", 12), text_color=C_GRAY).pack(side="right")

    def show_theme_dialog(self):
        top = ctk.CTkToplevel(self)
        top.title("Chọn chủ đề màu sắc")
        top.geometry("300x300")
        top.resizable(False, False)
        top.configure(fg_color=C_WHITE)
        top.transient(self)
        ctk.CTkLabel(top, text="CHỌN MÀU TIN NHẮN CỦA BẠN", font=("Arial", 12, "bold"), text_color=C_TEXT).pack(pady=(22, 10))
        for name, color in THEMES.items():
            ctk.CTkButton(top, text=name, width=140, height=38, corner_radius=19, fg_color=color,
                          hover_color=C_CORAL_DARK, font=("Arial", 12, "bold"),
                          command=lambda c=color: [self.set_chat_theme(c), top.destroy()]).pack(pady=5)

    def set_chat_theme(self, new_color):
        self.my_msg_color = new_color
        self.send_btn.configure(fg_color=new_color)
        self.reply_indicator.configure(fg_color=new_color)
        for bubble in self.rendered_bubbles.values():
            bubble.update_theme_color(new_color)
        if self.on_theme_change:
            self.on_theme_change(new_color)

    def confirm_clear_chat(self):
        if not (self.on_clear_chat and self.current_peer):
            return
        if not mb.askyesno("Xóa lịch sử", "Bạn có chắc muốn xóa toàn bộ lịch sử trò chuyện này?", parent=self):
            return
        self.on_clear_chat(self.current_peer)
        self._reset_history_view()
        self.add_system_message("Đã làm sạch lịch sử trò chuyện.")

    def hide_conversation(self):
        if self.on_hide_chat and self.current_peer:
            self.on_hide_chat(self.current_peer)


# =============================================================================
# 10. SIDEBAR
# =============================================================================
class Sidebar(ctk.CTkFrame):
    def __init__(self, master, avatars, my_profile, on_select_peer, on_open_settings):
        super().__init__(master, width=340, corner_radius=24, fg_color=C_SIDEBAR)
        self.avatars = avatars
        self.my_profile = my_profile
        self.on_select_peer = on_select_peer
        self.on_open_settings = on_open_settings

        self.peer_cards = {}
        self.peer_data_map = {}
        self.active_peer_id = None
        self.current_filter = "All"
        self._visible_order = None

        self.pack_propagate(False)
        self.build_ui()

    def build_ui(self):
        # 1. Thẻ hồ sơ
        self.my_profile_frame = ctk.CTkFrame(self, fg_color=C_PROFILE, corner_radius=20)
        self.my_profile_frame.pack(fill="x", padx=14, pady=(14, 12))

        self.my_avatar_lbl = ctk.CTkLabel(
            self.my_profile_frame, text="",
            image=get_avatar_image(self.my_profile.get("avatar_index", 0), (60, 60), True))
        self.my_avatar_lbl.pack(side="left", padx=(12, 10), pady=12)

        info_box = ctk.CTkFrame(self.my_profile_frame, fg_color="transparent")
        info_box.pack(side="left", fill="both", expand=True)
        self.my_name_lbl = ctk.CTkLabel(info_box, text=self.my_profile["username"], font=("Arial", 17, "bold"),
                                        text_color=C_TEXT, anchor="w")
        self.my_name_lbl.pack(anchor="w", pady=(14, 0))
        self.my_status_lbl = ctk.CTkLabel(info_box, text="● Online", font=("Arial", 12, "bold"),
                                          text_color=C_MINT, anchor="w")
        self.my_status_lbl.pack(anchor="w")

        ctk.CTkButton(self.my_profile_frame, image=get_app_icon("gear", 22), text="", width=38, height=38,
                      corner_radius=19, fg_color="transparent", hover_color=C_HOVER,
                      command=self.on_open_settings).pack(side="right", padx=(0, 10), pady=(0, 24))

        # 2. Ô tìm kiếm
        self.search_frame = ctk.CTkFrame(self, height=44, corner_radius=22, fg_color=C_PROFILE)
        self.search_frame.pack(fill="x", padx=14, pady=(0, 12))
        self.search_frame.pack_propagate(False)
        ctk.CTkLabel(self.search_frame, image=get_app_icon("search", 18, "#7C7469"), text="",
                     width=28).pack(side="left", padx=(14, 2))
        self.search_entry = ctk.CTkEntry(self.search_frame, placeholder_text="Tìm kiếm...", fg_color="transparent",
                                         border_width=0, text_color=C_TEXT, placeholder_text_color="#AE9C93",
                                         font=("Arial", 13))
        self.search_entry.pack(side="left", fill="both", expand=True, padx=(0, 12))
        self.search_entry.bind("<KeyRelease>", lambda e: self.filter_peers())

        # 3. Tab All / Online / Unread
        self.tabs_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.tabs_frame.pack(fill="x", padx=14, pady=(0, 14))
        self.tabs_frame.grid_columnconfigure((0, 1, 2), weight=1, uniform="tabs")

        self.tab_all = ctk.CTkButton(self.tabs_frame, text="All", height=36, corner_radius=18,
                                     font=("Arial", 13, "bold"), fg_color=C_CORAL, text_color=C_WHITE,
                                     hover_color=C_CORAL_DARK, command=lambda: self.on_tab_click("All"))
        self.tab_all.grid(row=0, column=0, padx=(0, 4), sticky="ew")
        self.tab_online = ctk.CTkButton(self.tabs_frame, text="Online", height=36, corner_radius=18,
                                        font=("Arial", 13), fg_color=C_PROFILE, text_color=C_TEXT,
                                        hover_color=C_HOVER, command=lambda: self.on_tab_click("Online"))
        self.tab_online.grid(row=0, column=1, padx=4, sticky="ew")
        self.tab_unread = ctk.CTkButton(self.tabs_frame, text="Unread", height=36, corner_radius=18,
                                        font=("Arial", 13), fg_color=C_PROFILE, text_color=C_TEXT,
                                        hover_color=C_HOVER, command=lambda: self.on_tab_click("Unread"))
        self.tab_unread.grid(row=0, column=2, padx=(4, 0), sticky="ew")

        # 4. Tiêu đề danh sách
        title_row = ctk.CTkFrame(self, fg_color="transparent")
        title_row.pack(fill="x", padx=18, pady=(0, 6))
        ctk.CTkLabel(title_row, image=get_app_icon("friends", 20, "#3E3430"), text="").pack(side="left")
        ctk.CTkLabel(title_row, text="Danh sách bạn bè", font=("Arial", 14, "bold"),
                     text_color=C_TEXT).pack(side="left", padx=8)

        # 5. Danh sách
        self.peer_list_scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.peer_list_scroll.pack(fill="both", expand=True, padx=6, pady=(0, 8))

    def on_tab_click(self, tab_name):
        self.current_filter = tab_name
        for name, btn in [("All", self.tab_all), ("Online", self.tab_online), ("Unread", self.tab_unread)]:
            if name == tab_name:
                btn.configure(fg_color=C_CORAL, text_color=C_WHITE, font=("Arial", 13, "bold"))
            else:
                btn.configure(fg_color=C_PROFILE, text_color=C_TEXT, font=("Arial", 13))
        self.filter_peers()

    def update_my_profile_display(self, username, status, avatar_index):
        self.my_profile.update({"username": username, "status": status, "avatar_index": avatar_index})
        self.my_name_lbl.configure(text=username)
        self.my_avatar_lbl.configure(image=get_avatar_image(avatar_index, (60, 60), status == "Online"))
        self.my_status_lbl.configure(text=f"● {status}", text_color=C_MINT if status == "Online" else C_GRAY)

    @staticmethod
    def _short(text, n=30):
        return text if len(text) <= n else text[:n - 2] + "..."

    def _avatar_for(self, peer_data):
        return get_avatar_image(peer_data.get("avatar_index", 0), (48, 48), peer_data.get("status") == "Online")

    def add_or_update_peer(self, peer_data):
        peer_id = peer_data["peer_id"]
        self.peer_data_map[peer_id] = peer_data
        last_msg = self._short(peer_data.get("last_message", "Nhấp để bắt đầu trò chuyện"))
        last_time = peer_data.get("last_time", "")
        av_key = (peer_data.get("avatar_index", 0), peer_data.get("status") == "Online")

        if peer_id not in self.peer_cards:
            card = ctk.CTkFrame(self.peer_list_scroll, corner_radius=18,
                                fg_color=C_SELECTED if peer_id == self.active_peer_id else "transparent")
            avatar_lbl = ctk.CTkLabel(card, text="", image=self._avatar_for(peer_data))
            avatar_lbl.pack(side="left", padx=(12, 10), pady=10)

            txt_box = ctk.CTkFrame(card, fg_color="transparent")
            txt_box.pack(side="left", fill="both", expand=True, pady=10, padx=(0, 12))

            top_row = ctk.CTkFrame(txt_box, fg_color="transparent")
            top_row.pack(fill="x")
            name_lbl = ctk.CTkLabel(top_row, text=peer_data["username"], font=("Arial", 14, "bold"),
                                    text_color=C_TEXT, anchor="w")
            name_lbl.pack(side="left")
            time_lbl = ctk.CTkLabel(top_row, text=last_time, font=("Arial", 11), text_color="#9A8A82", anchor="e")
            time_lbl.pack(side="right")

            bottom_row = ctk.CTkFrame(txt_box, fg_color="transparent")
            bottom_row.pack(fill="x", pady=(2, 0))
            sub_lbl = ctk.CTkLabel(bottom_row, text=last_msg, font=("Arial", 12), text_color="#7A6C65", anchor="w")
            sub_lbl.pack(side="left", fill="x", expand=True)
            badge_lbl = ctk.CTkLabel(bottom_row, text="", font=("Arial", 10, "bold"), text_color=C_WHITE,
                                     fg_color=C_CORAL, corner_radius=10, width=20, height=20)

            for w in [card, avatar_lbl, txt_box, top_row, name_lbl, time_lbl, bottom_row, sub_lbl, badge_lbl]:
                w.bind("<Button-1>", lambda e, pid=peer_id: self.on_peer_click(pid))
                w.bind("<Enter>", lambda e, pid=peer_id: self.on_hover(pid, True))
                w.bind("<Leave>", lambda e, pid=peer_id: self.on_hover(pid, False))

            self.peer_cards[peer_id] = {
                "frame": card, "avatar": avatar_lbl, "name": name_lbl, "time": time_lbl,
                "sub": sub_lbl, "badge": badge_lbl,
                "cache": {"av": av_key, "name": peer_data["username"], "time": last_time, "sub": last_msg}
            }
        else:
            c = self.peer_cards[peer_id]
            ch = c["cache"]
            if ch["av"] != av_key:
                c["avatar"].configure(image=self._avatar_for(peer_data))
                ch["av"] = av_key
            if ch["name"] != peer_data["username"]:
                c["name"].configure(text=peer_data["username"])
                ch["name"] = peer_data["username"]
            if ch["time"] != last_time:
                c["time"].configure(text=last_time)
                ch["time"] = last_time
            if ch["sub"] != last_msg:
                c["sub"].configure(text=last_msg)
                ch["sub"] = last_msg
        self.filter_peers()

    def update_peer_preview(self, peer_id, last_message, last_time):
        if peer_id in self.peer_cards:
            c = self.peer_cards[peer_id]
            preview = self._short(last_message)
            c["sub"].configure(text=preview)
            c["time"].configure(text=last_time)
            c["cache"]["sub"], c["cache"]["time"] = preview, last_time

    def remove_peer(self, peer_id):
        if peer_id in self.peer_cards:
            self.peer_cards[peer_id]["frame"].destroy()
            del self.peer_cards[peer_id]
        self.peer_data_map.pop(peer_id, None)
        if self.active_peer_id == peer_id:
            self.active_peer_id = None
        self._visible_order = None
        self.filter_peers()

    def update_unread(self, peer_id, unread_count):
        if peer_id in self.peer_cards:
            badge = self.peer_cards[peer_id]["badge"]
            if unread_count > 0:
                badge.configure(text=str(unread_count))
                badge.pack(side="right", padx=(4, 0))
            else:
                badge.pack_forget()
        if peer_id in self.peer_data_map:
            self.peer_data_map[peer_id]["unread"] = unread_count
        self.filter_peers()

    def update_peer_status(self, peer_id, status):
        if peer_id in self.peer_data_map:
            self.peer_data_map[peer_id]["status"] = status
            self.add_or_update_peer(self.peer_data_map[peer_id])

    def clear_selection(self):
        self.active_peer_id = None
        for c in self.peer_cards.values():
            c["frame"].configure(fg_color="transparent")

    def on_peer_click(self, peer_id):
        self.active_peer_id = peer_id
        for pid, c in self.peer_cards.items():
            c["frame"].configure(fg_color=C_SELECTED if pid == peer_id else "transparent")
        self.on_select_peer(peer_id)

    def on_hover(self, peer_id, is_hover):
        if peer_id in self.peer_cards and peer_id != self.active_peer_id:
            self.peer_cards[peer_id]["frame"].configure(fg_color=C_HOVER if is_hover else "transparent")

    def filter_peers(self):
        """Lọc theo từ khóa + tab; chỉ sắp xếp lại khi danh sách hiển thị thay đổi"""
        q = self.search_entry.get().strip().lower()
        visible = []
        for pid, data in self.peer_data_map.items():
            if pid not in self.peer_cards or data.get("hidden"):
                continue
            ok = q in data["username"].lower()
            if self.current_filter == "Online":
                ok = ok and data.get("status") == "Online"
            elif self.current_filter == "Unread":
                ok = ok and data.get("unread", 0) > 0
            if ok:
                visible.append(pid)

        total = sum(1 for d in self.peer_data_map.values() if not d.get("hidden"))
        self.tab_all.configure(text=f"All  {total}" if total else "All")

        if visible == self._visible_order:
            return
        self._visible_order = list(visible)
        for pid, c in self.peer_cards.items():
            c["frame"].pack_forget()
        for pid in visible:
            self.peer_cards[pid]["frame"].pack(fill="x", pady=3, padx=2)


# =============================================================================
# 11. PROFILE SETTINGS WINDOW
# =============================================================================
class ProfileWindow(ctk.CTkToplevel):
    def __init__(self, master, current_username, current_avatar_index, current_status, on_save):
        super().__init__(master)
        self.title("Cài đặt thông tin cá nhân")
        self.geometry("400x500")
        self.resizable(False, False)
        self.configure(fg_color=C_WHITE)
        self.transient(master)
        self.grab_set()

        self.on_save = on_save
        self.selected_avatar_index = current_avatar_index
        self.avatar_buttons = []

        ctk.CTkLabel(self, text="CÀI ĐẶT HỒ SƠ", font=("Arial", 16, "bold"), text_color=C_TEXT).pack(pady=(22, 10))
        ctk.CTkLabel(self, text="Chọn ảnh đại diện:", font=("Arial", 12), text_color=C_GRAY).pack()
        self.avatar_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.avatar_frame.pack(pady=10)
        for i in range(4):
            btn = ctk.CTkButton(self.avatar_frame, image=get_avatar_image(i, (56, 56)), text="", width=64, height=64,
                                corner_radius=32, fg_color="transparent", hover_color=C_HOVER,
                                command=lambda idx=i: self.select_avatar(idx))
            btn.grid(row=0, column=i, padx=6)
            self.avatar_buttons.append(btn)
        self.select_avatar(current_avatar_index)

        ctk.CTkLabel(self, text="Tên hiển thị:", font=("Arial", 12), text_color=C_GRAY).pack(pady=(10, 4))
        self.name_entry = ctk.CTkEntry(self, width=280, height=40, corner_radius=20, fg_color=C_INPUT, border_width=0)
        self.name_entry.insert(0, current_username)
        self.name_entry.pack()

        ctk.CTkLabel(self, text="Trạng thái:", font=("Arial", 12), text_color=C_GRAY).pack(pady=(12, 4))
        self.status_seg = ctk.CTkSegmentedButton(self, values=["Online", "Away"], corner_radius=15,
                                                 selected_color=C_MINT)
        self.status_seg.set(current_status if current_status in ["Online", "Away"] else "Online")
        self.status_seg.pack()

        ctk.CTkButton(self, text="LƯU THAY ĐỔI", width=280, height=44, corner_radius=22, fg_color=C_CORAL,
                      hover_color=C_CORAL_DARK, font=("Arial", 13, "bold"), command=self.save).pack(pady=(26, 10))

    def select_avatar(self, index):
        self.selected_avatar_index = index
        for i, btn in enumerate(self.avatar_buttons):
            btn.configure(border_width=3 if i == index else 0, border_color=C_CORAL)

    def save(self):
        new_name = self.name_entry.get().strip()
        if not new_name:
            mb.showwarning("Cảnh báo", "Vui lòng nhập tên hiển thị hợp lệ!", parent=self)
            return
        self.on_save(new_name, self.selected_avatar_index, self.status_seg.get())
        self.destroy()


# =============================================================================
# 12. LOGIN WINDOW
# =============================================================================
class LoginWindow(ctk.CTkToplevel):
    def __init__(self, master, avatars, on_login_success):
        super().__init__(master)
        self.title("LAN Messenger")
        self.geometry("460x520")
        self.configure(fg_color=C_BG)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", master.destroy)
        set_window_icon(self)

        self.avatars = avatars
        self.selected_avatar_index = 0
        self.on_login_success = on_login_success

        card = ctk.CTkFrame(self, fg_color=C_CHAT_BG, corner_radius=24)
        card.pack(fill="both", expand=True, padx=18, pady=18)

        ctk.CTkLabel(card, text="", image=get_logo_image(84)).pack(pady=(24, 4))
        ctk.CTkLabel(card, text="LAN Messenger", font=("Arial", 24, "bold"), text_color=C_TEXT).pack()
        sub = ctk.CTkFrame(card, fg_color="transparent")
        sub.pack(pady=(2, 10))
        ctk.CTkLabel(sub, text="Chat • Connect • Share", font=("Arial", 12), text_color=C_GRAY).pack(side="left")
        ctk.CTkLabel(sub, text="", image=get_app_icon("heart", 13)).pack(side="left", padx=(4, 0))

        ctk.CTkLabel(card, text="Chọn ảnh đại diện của bạn:", font=("Arial", 12), text_color=C_TEXT).pack(pady=(6, 8))
        self.avatar_frame = ctk.CTkFrame(card, fg_color="transparent")
        self.avatar_frame.pack(pady=4)
        self.avatar_buttons = []
        for i in range(len(self.avatars)):
            btn = ctk.CTkButton(self.avatar_frame, image=get_avatar_image(i, (52, 52)), text="", width=60, height=60,
                                corner_radius=30, fg_color="transparent", hover_color=C_HOVER,
                                command=lambda idx=i: self.select_avatar(idx))
            btn.grid(row=0, column=i, padx=6)
            self.avatar_buttons.append(btn)
        self.select_avatar(0)

        self.name_entry = ctk.CTkEntry(card, placeholder_text="Nhập tên của bạn...", width=290, height=46,
                                       corner_radius=23, border_width=0, fg_color=C_INPUT, text_color=C_TEXT,
                                       font=("Arial", 14), placeholder_text_color="#B79A8E")
        self.name_entry.pack(pady=(20, 14))
        self.name_entry.bind("<Return>", lambda e: self.login())
        self.name_entry.focus()

        ctk.CTkButton(card, text="VÀO PHÒNG CHAT", width=290, height=46, corner_radius=23, fg_color=C_CORAL,
                      hover_color=C_CORAL_DARK, font=("Arial", 13, "bold"), command=self.login).pack()

    def select_avatar(self, index):
        self.selected_avatar_index = index
        for i, btn in enumerate(self.avatar_buttons):
            btn.configure(border_width=3 if i == index else 0, border_color=C_CORAL)

    def login(self):
        username = self.name_entry.get().strip()
        if username:
            self.on_login_success(username, self.selected_avatar_index)
            self.destroy()
        else:
            mb.showwarning("Cảnh báo", "Vui lòng nhập tên của bạn!", parent=self)


# =============================================================================
# 13. ỨNG DỤNG CHÍNH
# =============================================================================
class AppGUI(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("LAN Messenger")
        self.geometry("1180x780")
        self.minsize(1000, 680)
        self.configure(fg_color=C_BG)
        set_window_icon(self)

        self.avatars = process_avatars(AVATAR_FILE)

        self.my_username = ""
        self.my_avatar_index = 0
        self.my_tcp_port = random.randint(10000, 20000)
        self.my_status = "Online"
        self.my_msg_color = C_CORAL

        self.gui_queue = queue.Queue()
        self.network_manager = None

        self.peers = {}
        self.conversations = {}
        self.current_peer_id = None

        self.last_typing_sent = 0
        self.typing_stop_timer = None
        self.peer_typing_timers = {}

        self.toast = ToastNotification(self)

        self.withdraw()
        self.login_window = LoginWindow(self, self.avatars, self.init_system)

    def init_system(self, username, avatar_index):
        self.my_username = username
        self.my_avatar_index = avatar_index
        self.deiconify()

        self.network_manager = NetworkManager(self.my_username, self.my_tcp_port,
                                              self.my_avatar_index, self.gui_queue)
        self.network_manager.start()

        self.grid_columnconfigure(0, weight=0, minsize=340)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        # HEADER: logo + tên + khẩu hiệu
        self.top_header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.top_header_frame.grid(row=0, column=0, columnspan=2, sticky="w", padx=(24, 10), pady=(12, 8))
        ctk.CTkLabel(self.top_header_frame, text="", image=get_logo_image(60)).pack(side="left", padx=(0, 12))
        title_box = ctk.CTkFrame(self.top_header_frame, fg_color="transparent")
        title_box.pack(side="left")
        ctk.CTkLabel(title_box, text="LAN Messenger", font=("Arial", 26, "bold"),
                     text_color="#2B2421", anchor="w").pack(anchor="w")
        sub = ctk.CTkFrame(title_box, fg_color="transparent")
        sub.pack(anchor="w")
        ctk.CTkLabel(sub, text="Chat • Connect • Share", font=("Arial", 12), text_color="#5E534D").pack(side="left")
        ctk.CTkLabel(sub, text="", image=get_app_icon("heart", 13)).pack(side="left", padx=(5, 0))

        my_profile_data = {"username": self.my_username, "port": self.network_manager.tcp_port,
                           "status": self.my_status, "avatar_index": self.my_avatar_index}
        self.sidebar = Sidebar(self, self.avatars, my_profile_data,
                               on_select_peer=self.select_peer, on_open_settings=self.open_profile_settings)
        self.sidebar.grid(row=1, column=0, sticky="nsew", padx=(20, 10), pady=(0, 20))

        self.chat_window = ChatWindow(
            self, self.avatars,
            on_send_message=self.send_text_message,
            on_send_file=self.send_file_dialog,
            on_typing_event=self.handle_typing_input,
            on_reaction_event=self.send_reaction,
            on_theme_change=self.on_theme_changed,
            on_clear_chat=self.clear_conversation_history,
            on_hide_chat=self.hide_conversation,
            file_callbacks=self.file_callbacks
        )
        self.chat_window.grid(row=1, column=1, sticky="nsew", padx=(10, 20), pady=(0, 20))

        self.process_queue()
        self.check_peer_timeouts()
        self.toast.show(f"Chào mừng {self.my_username} tham gia mạng LAN!", "success")

    # =========================================================================
    # XỬ LÝ HÀNG ĐỢI (thread-safe)
    # =========================================================================
    # =========================================================================
    # XỬ LÝ HÀNG ĐỢI (thread-safe)
    # =========================================================================
    def process_queue(self):
        handlers = {
            "peer_heartbeat": self.handle_peer_heartbeat,
            "receive_msg": self.handle_incoming_message,
            "receive_typing": self.handle_peer_typing,
            "receive_stop_typing": self.handle_peer_stop_typing,
            "receive_reaction": self.handle_incoming_reaction,
            "file_incoming_request": self.handle_file_request,
            "file_accepted_by_peer": self.handle_file_accepted,
            "file_progress_update": self.handle_file_progress,
            "file_cancelled": self.handle_file_cancelled,
        }
        count = 0
        try:
            # Xử lý tối đa 30 tác vụ mỗi vòng lặp để Tkinter có thời gian vẽ lại giao diện
            while count < 30:
                task = self.gui_queue.get_nowait()
                h = handlers.get(task.get("action"))
                if h:
                    try:
                        h(task)
                    except Exception as e:
                        print(f"Lỗi xử lý {task.get('action')}: {e}")
                count += 1
        except queue.Empty:
            pass
        finally:
            self.after(20, self.process_queue)  # Giảm thời gian chờ xuống 20ms cho mượt

    # --- PEER ---
    def handle_peer_heartbeat(self, task):
        peer_id = f"{task['ip']}:{task['port']}"
        now = time.time()

        if peer_id not in self.peers:
            self.peers[peer_id] = {
                "peer_id": peer_id, "ip": task["ip"], "port": task["port"],
                "username": task["username"], "status": task["status"],
                "avatar_index": task["avatar_index"], "last_seen": now, "unread": 0,
                "last_message": "Nhấp để bắt đầu trò chuyện", "last_time": "", "hidden": False
            }
            self.conversations.setdefault(peer_id, [])
            self.sidebar.add_or_update_peer(self.peers[peer_id])
            self.toast.show(f"{task['username']} vừa tham gia mạng LAN!", "info")
        else:
            p = self.peers[peer_id]
            changed = (p["status"] != task["status"] or p["username"] != task["username"]
                       or p["avatar_index"] != task["avatar_index"])
            p["last_seen"] = now
            p["username"] = task["username"]
            p["avatar_index"] = task["avatar_index"]
            p["status"] = task["status"]
            self.sidebar.add_or_update_peer(p)
            if changed and self.current_peer_id == peer_id:
                self.chat_window.update_header(p)

    def check_peer_timeouts(self):
        """>10s không có HELLO -> Offline; >13s -> xóa khỏi sidebar"""
        now = time.time()
        for peer_id, p in list(self.peers.items()):
            elapsed = now - p["last_seen"]
            if elapsed > 13:
                if self.current_peer_id == peer_id:
                    self.chat_window.set_active_peer(None)
                    self.current_peer_id = None
                self.sidebar.remove_peer(peer_id)
                del self.peers[peer_id]
            elif elapsed > 10 and p["status"] != "Offline":
                p["status"] = "Offline"
                self.sidebar.update_peer_status(peer_id, "Offline")
                if self.current_peer_id == peer_id:
                    self.chat_window.update_header(p)
        self.after(3000, self.check_peer_timeouts)

    def select_peer(self, peer_id):
        self.current_peer_id = peer_id
        if not peer_id or peer_id not in self.peers:
            self.chat_window.set_active_peer(None)
            return
        peer = self.peers[peer_id]
        peer["unread"] = 0
        self.sidebar.update_unread(peer_id, 0)
        self.chat_window.load_conversation(peer, self.conversations.get(peer_id, []))

    def unhide_peer(self, peer_id):
        if peer_id in self.peers and self.peers[peer_id].get("hidden"):
            self.peers[peer_id]["hidden"] = False
            self.sidebar._visible_order = None
            self.sidebar.filter_peers()

    # --- TIN NHẮN ---
    def send_text_message(self, content, reply_to=None):
        if not self.current_peer_id or self.current_peer_id not in self.peers:
            return
        peer = self.peers[self.current_peer_id]
        msg_id = str(uuid.uuid4())
        timestamp = datetime.now().strftime("%H:%M")

        msg_obj = {"type": "text", "msg_id": msg_id, "sender": self.my_username, "content": content,
                   "reply_to": reply_to, "timestamp": timestamp, "is_mine": True, "reactions": {}}
        self.conversations[self.current_peer_id].append(msg_obj)
        self.chat_window.render_bubble(msg_obj)

        peer["last_message"], peer["last_time"] = content, timestamp
        self.sidebar.update_peer_preview(self.current_peer_id, content, timestamp)

        self.network_manager.send_tcp_packet(peer["ip"], peer["port"], {
            "type": "text", "msg_id": msg_id, "content": content,
            "reply_to": reply_to, "timestamp": timestamp
        })
        self.cancel_stop_typing_timer()

    def handle_incoming_message(self, task):
        peer_id = self.find_or_create_peer_id(task["peer_ip"], task["peer_port"])
        timestamp = task.get("timestamp", datetime.now().strftime("%H:%M"))

        msg_obj = {"type": "text", "msg_id": task["msg_id"], "sender": task["sender"],
                   "content": task["content"], "reply_to": task.get("reply_to"),
                   "timestamp": timestamp, "is_mine": False, "reactions": task.get("reactions", {})}
        self.conversations.setdefault(peer_id, []).append(msg_obj)
        self.unhide_peer(peer_id)

        if peer_id in self.peers:
            self.peers[peer_id]["last_message"] = task["content"]
            self.peers[peer_id]["last_time"] = timestamp
            self.sidebar.update_peer_preview(peer_id, task["content"], timestamp)

        if self.current_peer_id == peer_id:
            self.chat_window.show_typing(False)
            self.chat_window.render_bubble(msg_obj)
        else:
            if peer_id in self.peers:
                self.peers[peer_id]["unread"] += 1
                self.sidebar.update_unread(peer_id, self.peers[peer_id]["unread"])
            self.toast.show(f"Tin nhắn mới từ {task['sender']}: {task['content'][:35]}", "info")

    # --- TYPING ---
    def handle_typing_input(self):
        if not self.current_peer_id or self.current_peer_id not in self.peers:
            return
        now = time.time()
        if now - self.last_typing_sent > 1.5:
            self.last_typing_sent = now
            peer = self.peers[self.current_peer_id]
            self.network_manager.send_tcp_packet(peer["ip"], peer["port"], {"type": "typing"})
        self.cancel_stop_typing_timer()
        self.typing_stop_timer = self.after(2000, self.send_stop_typing)

    def send_stop_typing(self):
        if self.current_peer_id and self.current_peer_id in self.peers:
            peer = self.peers[self.current_peer_id]
            self.network_manager.send_tcp_packet(peer["ip"], peer["port"], {"type": "stop_typing"})

    def cancel_stop_typing_timer(self):
        if self.typing_stop_timer:
            self.after_cancel(self.typing_stop_timer)
            self.typing_stop_timer = None

    def handle_peer_typing(self, task):
        peer_id = self.find_or_create_peer_id(task["peer_ip"], task["peer_port"])
        if self.current_peer_id == peer_id:
            self.chat_window.show_typing(True, task["sender"])
            if peer_id in self.peer_typing_timers:
                self.after_cancel(self.peer_typing_timers[peer_id])
            self.peer_typing_timers[peer_id] = self.after(4000, lambda: self.chat_window.show_typing(False))

    def handle_peer_stop_typing(self, task):
        peer_id = self.find_or_create_peer_id(task["peer_ip"], task["peer_port"])
        if self.current_peer_id == peer_id:
            if peer_id in self.peer_typing_timers:
                self.after_cancel(self.peer_typing_timers[peer_id])
                del self.peer_typing_timers[peer_id]
            self.chat_window.show_typing(False)

    # --- REACTION ---
    def send_reaction(self, msg_id, emoji):
        if not self.current_peer_id or self.current_peer_id not in self.peers:
            return
        peer = self.peers[self.current_peer_id]
        self.apply_reaction_locally(self.current_peer_id, msg_id, emoji, self.my_username)
        self.network_manager.send_tcp_packet(peer["ip"], peer["port"], {
            "type": "reaction", "msg_id": msg_id, "emoji": emoji
        })

    def handle_incoming_reaction(self, task):
        peer_id = self.find_or_create_peer_id(task["peer_ip"], task["peer_port"])
        self.apply_reaction_locally(peer_id, task["msg_id"], task["emoji"], task["sender"])

    def apply_reaction_locally(self, peer_id, msg_id, emoji, username):
        for item in self.conversations.get(peer_id, []):
            if item.get("msg_id") == msg_id:
                reactions = item.setdefault("reactions", {})
                users = reactions.setdefault(emoji, [])
                if username in users:
                    users.remove(username)
                    if not users:
                        del reactions[emoji]
                else:
                    users.append(username)
                if self.current_peer_id == peer_id and msg_id in self.chat_window.rendered_bubbles:
                    self.chat_window.rendered_bubbles[msg_id].update_reactions(reactions)
                break

    # --- FILE P2P ---
    def file_callbacks(self, item):
        """Tạo bộ callback cho thẻ file (dùng cả khi vẽ lại hội thoại)"""
        ip, port = item.get("ip"), item.get("port")
        return {
            "on_accept": lambda fid: self.accept_file_transfer(fid, item["filename"], item["filesize"], ip, port),
            "on_decline": lambda fid: self.decline_file_transfer(fid, ip, port),
            "on_cancel": lambda fid: self.cancel_file_transfer(fid, ip, port),
            "on_open_folder": self.open_downloads_folder,
        }

    def update_file_item(self, file_id, **kw):
        for conv in self.conversations.values():
            for it in conv:
                if it.get("type") == "file" and it.get("file_id") == file_id:
                    it.update(kw)
                    return

    def send_file_dialog(self):
        if not self.current_peer_id or self.current_peer_id not in self.peers:
            return
        filepath = fd.askopenfilename(title="Chọn tệp tin để gửi")
        if not filepath or not os.path.exists(filepath):
            return

        peer = self.peers[self.current_peer_id]
        filename = os.path.basename(filepath)
        filesize = os.path.getsize(filepath)
        file_id = str(uuid.uuid4())
        now_str = datetime.now().strftime("%H:%M")

        file_obj = {"type": "file", "file_id": file_id, "filename": filename, "filesize": filesize,
                    "filepath": filepath, "is_mine": True, "status": "Chờ xác nhận...", "progress": 0.0,
                    "timestamp": now_str, "ip": peer["ip"], "port": peer["port"]}
        self.conversations[self.current_peer_id].append(file_obj)
        self.chat_window.render_file_card(file_obj, **self.file_callbacks(file_obj))

        peer["last_message"], peer["last_time"] = f"📁 {filename}", now_str
        self.sidebar.update_peer_preview(self.current_peer_id, f"📁 {filename}", now_str)

        self.network_manager.outgoing_files[file_id] = {
            "filepath": filepath, "target_ip": peer["ip"], "target_port": peer["port"]
        }
        self.network_manager.send_tcp_packet(peer["ip"], peer["port"], {
            "type": "file_meta", "file_id": file_id, "filename": filename, "filesize": filesize
        })

    def handle_file_request(self, task):
        peer_id = self.find_or_create_peer_id(task["peer_ip"], task["peer_port"])
        now_str = datetime.now().strftime("%H:%M")
        file_obj = {"type": "file", "file_id": task["file_id"], "filename": task["filename"],
                    "filesize": task["filesize"], "sender": task["sender"], "is_mine": False,
                    "status": "Yêu cầu gửi file...", "progress": 0.0, "timestamp": now_str,
                    "ip": task["peer_ip"], "port": task["peer_port"]}
        self.conversations.setdefault(peer_id, []).append(file_obj)
        self.unhide_peer(peer_id)

        if peer_id in self.peers:
            self.peers[peer_id]["last_message"] = f"📁 {task['filename']}"
            self.peers[peer_id]["last_time"] = now_str
            self.sidebar.update_peer_preview(peer_id, f"📁 {task['filename']}", now_str)

        if self.current_peer_id == peer_id:
            self.chat_window.render_file_card(file_obj, **self.file_callbacks(file_obj))
        else:
            if peer_id in self.peers:
                self.peers[peer_id]["unread"] += 1
                self.sidebar.update_unread(peer_id, self.peers[peer_id]["unread"])
            self.toast.show(f"{task['sender']} muốn gửi cho bạn file: {task['filename']}", "info")

    def accept_file_transfer(self, file_id, filename, filesize, sender_ip, sender_port):
        self.update_file_item(file_id, status="Đang nhận...")
        if file_id in self.chat_window.rendered_file_cards:
            self.chat_window.rendered_file_cards[file_id].set_status("Đang nhận...")
        self.network_manager.accept_incoming_file(file_id, filename, filesize, sender_ip, sender_port)

    def decline_file_transfer(self, file_id, sender_ip, sender_port):
        self.update_file_item(file_id, status="Đã từ chối.")
        if file_id in self.chat_window.rendered_file_cards:
            self.chat_window.rendered_file_cards[file_id].set_status("Đã từ chối.")
        self.network_manager.decline_incoming_file(file_id, sender_ip, sender_port)

    def cancel_file_transfer(self, file_id, target_ip, target_port):
        self.update_file_item(file_id, status="Đã hủy.")
        if file_id in self.chat_window.rendered_file_cards:
            self.chat_window.rendered_file_cards[file_id].set_status("Đã hủy.")
        self.network_manager.cancel_transfer(file_id, target_ip, target_port)

    def handle_file_accepted(self, task):
        file_id = task["file_id"]
        if file_id in self.network_manager.outgoing_files:
            info = self.network_manager.outgoing_files[file_id]
            self.update_file_item(file_id, status="Đang gửi...")
            if file_id in self.chat_window.rendered_file_cards:
                self.chat_window.rendered_file_cards[file_id].set_status("Đang gửi...")
            self.network_manager.send_file_stream(file_id, info["filepath"], info["target_ip"], info["target_port"])

    def handle_file_progress(self, task):
        file_id = task["file_id"]
        progress = task.get("progress", 0.0)
        status_text = task.get("status", "")
        filepath = task.get("filepath", "")

        kw = {"progress": progress, "status": status_text}
        if filepath:
            kw["filepath"] = filepath
        self.update_file_item(file_id, **kw)

        if file_id in self.chat_window.rendered_file_cards:
            self.chat_window.rendered_file_cards[file_id].update_progress(progress, status_text, filepath)
        if task.get("is_complete", False):
            self.toast.show("Chuyển file hoàn tất!", "success")

    def handle_file_cancelled(self, task):
        file_id = task["file_id"]
        reason = task.get("reason", "Đã hủy")
        self.update_file_item(file_id, status=f"Đã hủy: {reason}")
        if file_id in self.chat_window.rendered_file_cards:
            self.chat_window.rendered_file_cards[file_id].set_status(f"Đã hủy: {reason}")
        self.toast.show(f"Truyền file bị hủy: {reason}", "warning")

    def open_downloads_folder(self, filepath=None):
        open_path_in_os(filepath)

    # --- TIỆN ÍCH ---
    def find_or_create_peer_id(self, ip, port):
        peer_id = f"{ip}:{port}"
        if peer_id not in self.peers:
            for pid, p in self.peers.items():
                if p["ip"] == ip:
                    return pid
        return peer_id

    def open_profile_settings(self):
        ProfileWindow(self, self.my_username, self.my_avatar_index, self.my_status, on_save=self.on_save_profile)

    def on_save_profile(self, new_name, new_avatar_index, new_status):
        self.my_username = new_name
        self.my_avatar_index = new_avatar_index
        self.my_status = new_status
        self.sidebar.update_my_profile_display(new_name, new_status, new_avatar_index)
        self.network_manager.update_profile(new_name, new_status, new_avatar_index)
        self.toast.show("Đã lưu thông tin hồ sơ thành công! ✅", "success")

    def on_theme_changed(self, new_color):
        self.my_msg_color = new_color
        self.toast.show("Đã đổi chủ đề màu sắc giao diện!", "info")

    def clear_conversation_history(self, peer_dict):
        peer_id = peer_dict.get("peer_id")
        if peer_id in self.conversations:
            self.conversations[peer_id] = []
        if peer_id in self.peers:
            self.peers[peer_id]["last_message"] = "Nhấp để bắt đầu trò chuyện"
            self.peers[peer_id]["last_time"] = ""
            self.sidebar.update_peer_preview(peer_id, "Nhấp để bắt đầu trò chuyện", "")
        self.toast.show("Đã làm sạch lịch sử trò chuyện.", "info")

    def hide_conversation(self, peer_dict):
        """Ẩn khỏi danh sách; tự hiện lại khi có tin nhắn mới"""
        peer_id = peer_dict.get("peer_id")
        if peer_id in self.peers:
            self.peers[peer_id]["hidden"] = True
        self.sidebar.clear_selection()
        self.sidebar._visible_order = None
        self.sidebar.filter_peers()
        self.current_peer_id = None
        self.chat_window.set_active_peer(None)
        self.toast.show("Đã ẩn cuộc trò chuyện (sẽ hiện lại khi có tin mới).", "info")

    def on_closing(self):
        if self.network_manager:
            self.network_manager.stop()
        self.destroy()


# =============================================================================
# 14. ĐIỂM KHỞI CHẠY
# =============================================================================
if __name__ == "__main__":
    app = AppGUI()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()