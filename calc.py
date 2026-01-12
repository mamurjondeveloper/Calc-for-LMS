import customtkinter as ctk
import tkinter as tk

import os
import io
import json
import shutil
import threading
from datetime import datetime
from tkinter import filedialog
import queue

import yt_dlp
import cv2
import numpy as np

# Thumbnail uchun (ixtiyoriy)
try:
    import requests
    from PIL import Image
    THUMB_OK = True
except Exception:
    THUMB_OK = False


# =========================
# CONFIG / THEME TOKENS
# =========================
ALLOWED_USERS = {
    "mamurjon": "DevMM2006",
    "shohruh": "Shoxruh2006",
}

APP_NAME = "Pro Downloader"
APP_EDITION = "Ultimate"
APP_VERSION = "2.3"

DOCS_PATH = os.path.join(os.path.expanduser("~"), "Documents", "YouTubeDownloader")
HISTORY_FILE = os.path.join(DOCS_PATH, "history.json")

FACE_DIR = "face"
LBPH_MODEL_FILE = os.path.join(DOCS_PATH, "lbph_model.yml")
LBPH_LABELS_FILE = os.path.join(DOCS_PATH, "lbph_labels.json")
HAAR_FACE = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")

DEFAULT_SAVE_DIR = os.path.join(os.path.expanduser("~"), "Downloads")

# Speed tuning
FRAGMENT_CONCURRENCY = 8
HTTP_CHUNK_SIZE = 10 * 1024 * 1024  # 10MB
ARIA2_CONNECTIONS = 16
ARIA2_SPLIT = 16

os.makedirs(DOCS_PATH, exist_ok=True)
os.makedirs(FACE_DIR, exist_ok=True)

# Premium palette
class T:
    BG = "#0b0f17"
    BG2 = "#0f1623"
    PANEL = "#111b2b"
    CARD = "#131f33"
    CARD2 = "#0f1a2d"
    BORDER = "#1f2a44"
    TEXT = "#e8eefc"
    SUB = "#9fb0d0"
    MUTED = "#6f84ad"
    ACCENT = "#4ea1ff"
    ACCENT2 = "#2f7fe8"
    DANGER = "#ff5c7a"
    OK = "#34d399"
    WARN = "#fbbf24"

RADIUS_CARD = 18
RADIUS_BTN = 14
PAD = 18


# =========================
# SMALL HELPERS
# =========================
def format_bytes(n: int | None) -> str:
    if not n or n <= 0:
        return ""
    units = ["B", "KB", "MB", "GB", "TB"]
    x = float(n)
    i = 0
    while x >= 1024 and i < len(units) - 1:
        x /= 1024
        i += 1
    if i == 0:
        return f"{int(x)} {units[i]}"
    return f"{x:.1f} {units[i]}"

def safe_float_percent(pstr: str) -> float:
    try:
        p = pstr.replace("%", "").strip()
        return max(0.0, min(1.0, float(p) / 100.0))
    except Exception:
        return 0.0

def secs_to_eta(secs: int | None) -> str:
    if secs is None or secs <= 0:
        return ""
    m, s = divmod(int(secs), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:d}:{s:02d}"

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_history(data):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
    except Exception:
        pass


# =========================
# PREMIUM UI WIDGETS
# =========================
class Toast(ctk.CTkFrame):
    def __init__(self, master, text, kind="info", duration=2200):
        super().__init__(master, fg_color=T.CARD, corner_radius=16, border_width=1, border_color=T.BORDER)
        self.duration = duration

        dot = "●"
        color = T.ACCENT
        if kind == "ok":
            color = T.OK
        elif kind == "warn":
            color = T.WARN
        elif kind == "err":
            color = T.DANGER

        self.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(self, text=dot, text_color=color, font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, padx=(14, 8), pady=12
        )
        ctk.CTkLabel(self, text=text, text_color=T.TEXT, font=("Segoe UI", 13)).grid(
            row=0, column=1, padx=(0, 14), pady=12, sticky="w"
        )

    def show(self, relx=0.98, rely=0.95):
        self.place(relx=relx, rely=rely, anchor="se")
        self.after(self.duration, self.destroy)

class Pill(ctk.CTkFrame):
    def __init__(self, master, text, color=T.ACCENT):
        super().__init__(master, fg_color=T.CARD2, corner_radius=999, border_width=1, border_color=T.BORDER)
        ctk.CTkLabel(self, text=text, text_color=color, font=("Segoe UI", 11, "bold")).pack(padx=10, pady=6)

class IconButton(ctk.CTkButton):
    def __init__(self, master, text, command=None, variant="primary", **kwargs):
        fg = T.ACCENT if variant == "primary" else "transparent"
        hover = T.ACCENT2 if variant == "primary" else T.CARD
        border_w = 0 if variant == "primary" else 1
        border_c = T.BORDER if variant != "primary" else T.ACCENT

        super().__init__(
            master, text=text, command=command,
            height=44, corner_radius=RADIUS_BTN,
            fg_color=fg, hover_color=hover,
            border_width=border_w, border_color=border_c,
            text_color=T.TEXT, font=("Segoe UI", 13, "bold"),
            **kwargs
        )

class RingProgress(ctk.CTkFrame):
    """
    Telegram style ring:
      - indeterminate: spinning arc
      - determinate: percent ring
      - done: check
      - error: exclamation
    """
    def __init__(self, master, size=44, thickness=4):
        super().__init__(master, fg_color="transparent")
        self.size = size
        self.thickness = thickness

        self.canvas = tk.Canvas(self, width=size, height=size, bg=T.CARD2, highlightthickness=0)
        self.canvas.pack()

        self._mode = "indeterminate"
        self._angle = 0
        self._value = 0.0
        self._anim = True

        self._draw()
        self._tick()

    def set_mode(self, mode: str):
        self._mode = mode
        self._draw()

    def set_value(self, v: float):
        self._value = max(0.0, min(1.0, v))
        if self._mode not in ("done", "error"):
            self._mode = "determinate"
        self._draw()

    def stop(self):
        self._anim = False

    def _draw(self):
        s = self.size
        pad = self.thickness + 2
        x0, y0, x1, y1 = pad, pad, s - pad, s - pad

        self.canvas.delete("all")
        self.canvas.create_oval(x0, y0, x1, y1, outline=T.BORDER, width=self.thickness)

        if self._mode == "indeterminate":
            self.canvas.create_arc(
                x0, y0, x1, y1,
                start=self._angle, extent=90,
                style="arc", outline=T.ACCENT, width=self.thickness
            )
        elif self._mode == "determinate":
            extent = -int(self._value * 360)
            self.canvas.create_arc(
                x0, y0, x1, y1,
                start=90, extent=extent,
                style="arc", outline=T.ACCENT, width=self.thickness
            )
            pct = f"{int(self._value * 100)}"
            self.canvas.create_text(s/2, s/2, text=pct, fill=T.TEXT, font=("Segoe UI", 10, "bold"))
        elif self._mode == "done":
            self.canvas.create_oval(x0, y0, x1, y1, outline=T.OK, width=self.thickness)
            self.canvas.create_text(s/2, s/2, text="✓", fill=T.OK, font=("Segoe UI", 16, "bold"))
        elif self._mode == "error":
            self.canvas.create_oval(x0, y0, x1, y1, outline=T.DANGER, width=self.thickness)
            self.canvas.create_text(s/2, s/2, text="!", fill=T.DANGER, font=("Segoe UI", 16, "bold"))

    def _tick(self):
        if self._anim and self._mode == "indeterminate":
            self._angle = (self._angle + 10) % 360
            self._draw()
        self.after(60, self._tick)


# =========================
# FACE ID (LBPH)
# =========================
def _iter_face_images():
    items = []
    if not os.path.exists(FACE_DIR):
        return items
    for name in os.listdir(FACE_DIR):
        p = os.path.join(FACE_DIR, name)
        if os.path.isdir(p):
            username = name
            for fn in os.listdir(p):
                if fn.lower().endswith((".png", ".jpg", ".jpeg")):
                    items.append((username, os.path.join(p, fn)))
        else:
            if name.lower().endswith((".png", ".jpg", ".jpeg")):
                username = os.path.splitext(name)[0]
                items.append((username, p))
    return items

def train_or_load_lbph_model():
    if not hasattr(cv2, "face"):
        raise RuntimeError("OpenCV Face moduli topilmadi (pip install opencv-contrib-python).")

    if os.path.exists(LBPH_MODEL_FILE) and os.path.exists(LBPH_LABELS_FILE):
        recognizer = cv2.face.LBPHFaceRecognizer_create()
        recognizer.read(LBPH_MODEL_FILE)
        with open(LBPH_LABELS_FILE, "r", encoding="utf-8") as f:
            id_to_name = {int(k): v for k, v in json.load(f).items()}
        return recognizer, id_to_name

    detector = cv2.CascadeClassifier(HAAR_FACE)
    samples = _iter_face_images()
    if not samples:
        raise RuntimeError("Rasm topilmadi. 'face/username/1.jpg' formatida rasm qo'ying.")

    faces, labels = [], []
    name_to_id, id_to_name = {}, {}
    next_id = 0
    valid = 0

    for username, img_path in samples:
        if username not in ALLOWED_USERS:
            continue

        img = cv2.imread(img_path)
        if img is None:
            continue

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        rects = detector.detectMultiScale(gray, 1.1, 5, minSize=(80, 80))
        if len(rects) == 0:
            continue

        x, y, w, h = max(rects, key=lambda r: r[2] * r[3])
        roi = cv2.resize(gray[y:y+h, x:x+w], (200, 200))

        if username not in name_to_id:
            name_to_id[username] = next_id
            id_to_name[next_id] = username
            next_id += 1

        faces.append(roi)
        labels.append(name_to_id[username])
        valid += 1

    if valid < 2:
        raise RuntimeError("Modellash uchun rasmlar yetarli emas (kamida 2 ta mos yuzli rasm kerak).")

    recognizer = cv2.face.LBPHFaceRecognizer_create()
    recognizer.train(faces, np.array(labels, dtype=np.int32))
    recognizer.write(LBPH_MODEL_FILE)

    with open(LBPH_LABELS_FILE, "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in id_to_name.items()}, f, indent=4, ensure_ascii=False)

    return recognizer, id_to_name


# =========================
# DOWNLOAD JOB
# =========================
class DownloadJob:
    def __init__(self, url, quality, save_dir, user, preset_title=None):
        self.url = url
        self.quality = quality
        self.save_dir = save_dir
        self.user = user

        self.title = preset_title or "Preparing…"
        self.status = "queued"  # queued / downloading / done / error
        self.percent = 0.0

        self.speed = ""
        self.eta = ""
        self.total = ""
        self.downloaded = ""
        self.error = ""

        self.total_bytes = None
        self.downloaded_bytes = None

        self.id = f"{int(datetime.now().timestamp()*1000)}"


# =========================
# MAIN APP
# =========================
class PremiumApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title(f"{APP_NAME} • {APP_EDITION} v{APP_VERSION}")
        self.geometry("1180x720")
        self.resizable(False, False)

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("dark-blue")
        self.configure(fg_color=T.BG)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.current_user = None
        self._lbph_recognizer = None
        self._lbph_id_to_name = None

        self.jobs = []
        self.ui_events = queue.Queue()

        self.show_login()
        self.after(60, self._pump_ui_events)

    def _pump_ui_events(self):
        try:
            while True:
                fn = self.ui_events.get_nowait()
                try:
                    fn()
                except Exception:
                    pass
        except queue.Empty:
            pass
        self.after(60, self._pump_ui_events)

    def toast(self, text, kind="info"):
        Toast(self, text, kind=kind).show()

    # =========================
    # LOGIN
    # =========================
    def show_login(self):
        for w in self.winfo_children():
            w.destroy()

        root = ctk.CTkFrame(self, fg_color=T.BG)
        root.grid(row=0, column=0, sticky="nsew")

        hero = ctk.CTkFrame(root, width=460, fg_color=T.BG2, corner_radius=0)
        hero.pack(side="left", fill="y")

        ctk.CTkLabel(hero, text=APP_NAME, text_color=T.ACCENT, font=("Segoe UI", 26, "bold")).pack(
            padx=30, pady=(50, 10), anchor="w"
        )
        ctk.CTkLabel(hero, text="Premium YouTube downloader with FaceID",
                     text_color=T.SUB, font=("Segoe UI", 14)).pack(
            padx=30, pady=(0, 18), anchor="w"
        )

        pill_row = ctk.CTkFrame(hero, fg_color="transparent")
        pill_row.pack(padx=30, pady=(0, 30), anchor="w")
        Pill(pill_row, "Ring + ETA", T.ACCENT).pack(side="left", padx=(0, 10))
        Pill(pill_row, "All Qualities", T.WARN).pack(side="left", padx=(0, 10))
        Pill(pill_row, "Speed Boost", T.OK).pack(side="left")

        tip = "aria2c: " + ("FOUND ✅" if shutil.which("aria2c") else "NOT FOUND ❌ (ixtiyoriy)")
        ctk.CTkLabel(hero, text=tip, text_color=T.MUTED, font=("Segoe UI", 12)).pack(
            padx=30, pady=(0, 10), anchor="w"
        )

        card_wrap = ctk.CTkFrame(root, fg_color=T.BG, corner_radius=0)
        card_wrap.pack(side="right", fill="both", expand=True)

        card = ctk.CTkFrame(card_wrap, width=430, height=520, fg_color=T.CARD,
                            corner_radius=RADIUS_CARD, border_width=1, border_color=T.BORDER)
        card.place(relx=0.55, rely=0.5, anchor="center")
        card.pack_propagate(False)

        ctk.CTkLabel(card, text="Sign in", text_color=T.TEXT, font=("Segoe UI", 24, "bold")).pack(pady=(36, 6))

        self.user_entry = ctk.CTkEntry(card, width=320, height=46, corner_radius=14,
                                       fg_color=T.CARD2, border_width=1, border_color=T.BORDER,
                                       text_color=T.TEXT, placeholder_text="Username")
        self.user_entry.pack(pady=(0, 12))

        self.pass_entry = ctk.CTkEntry(card, width=320, height=46, corner_radius=14,
                                       fg_color=T.CARD2, border_width=1, border_color=T.BORDER,
                                       text_color=T.TEXT, placeholder_text="Password", show="•")
        self.pass_entry.pack(pady=(0, 18))

        IconButton(card, "Log in", command=self._manual_login, width=320).pack(pady=(0, 12))
        self.face_btn = IconButton(card, "Scan FaceID", command=self._start_face_id, variant="outline", width=320)
        self.face_btn.pack(pady=(0, 14))

        self.login_msg = ctk.CTkLabel(card, text="", text_color=T.DANGER, font=("Segoe UI", 12))
        self.login_msg.pack()

    def _manual_login(self):
        u = self.user_entry.get().strip()
        p = self.pass_entry.get().strip()
        if u in ALLOWED_USERS and ALLOWED_USERS[u] == p:
            self.current_user = u
            self.toast("Login successful", "ok")
            self.show_dashboard()
        else:
            self.login_msg.configure(text="Login yoki parol xato!")

    def _start_face_id(self):
        self.login_msg.configure(text="Kamera ishga tushyapti...", text_color=T.SUB)
        self.face_btn.configure(state="disabled")
        threading.Thread(target=self._face_id_worker, daemon=True).start()

    def _face_id_worker(self):
        cap = None
        try:
            if self._lbph_recognizer is None:
                rec, id2name = train_or_load_lbph_model()
                self._lbph_recognizer, self._lbph_id_to_name = rec, id2name

            recognizer = self._lbph_recognizer
            id_to_name = self._lbph_id_to_name
            detector = cv2.CascadeClassifier(HAAR_FACE)

            cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                raise RuntimeError("Kamera ochilmadi!")

            found_user = None
            best_conf = 9999.0
            start = datetime.now()

            while (datetime.now() - start).seconds < 5:
                ok, frame = cap.read()
                if not ok:
                    break

                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                rects = detector.detectMultiScale(gray, 1.1, 5, minSize=(80, 80))

                for (x, y, w, h) in rects:
                    roi = cv2.resize(gray[y:y+h, x:x+w], (200, 200))
                    label, conf = recognizer.predict(roi)
                    if conf < best_conf:
                        best_conf = conf
                        found_user = id_to_name.get(label)

                if found_user and best_conf < 65:
                    break

            if found_user and best_conf < 65 and found_user in ALLOWED_USERS:
                self.ui_events.put(lambda: self._face_success(found_user))
            else:
                self.ui_events.put(lambda: self._face_fail("Yuz aniqlanmadi."))

        except Exception as e:
            self.ui_events.put(lambda: self._face_fail(str(e)))
        finally:
            try:
                if cap is not None:
                    cap.release()
            except Exception:
                pass

    def _face_success(self, user):
        self.current_user = user
        self.toast("FaceID: Muvaffaqiyatli", "ok")
        self.show_dashboard()

    def _face_fail(self, msg):
        self.login_msg.configure(text=msg, text_color=T.DANGER)
        self.face_btn.configure(state="normal")

    # =========================
    # DASHBOARD
    # =========================
    def show_dashboard(self):
        for w in self.winfo_children():
            w.destroy()
        self.update_idletasks()

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        self.sidebar = ctk.CTkFrame(self, width=260, fg_color=T.PANEL, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=18, pady=(20, 10))
        ctk.CTkLabel(brand, text=APP_NAME, text_color=T.ACCENT, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ctk.CTkLabel(brand, text=f"{APP_EDITION} • v{APP_VERSION}",
                     text_color=T.MUTED, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(2, 0))

        ucard = ctk.CTkFrame(self.sidebar, fg_color=T.CARD, corner_radius=18, border_width=1, border_color=T.BORDER)
        ucard.pack(fill="x", padx=18, pady=(12, 16))
        ctk.CTkLabel(ucard, text=f"👤  {self.current_user}", text_color=T.TEXT,
                     font=("Segoe UI", 13, "bold")).pack(pady=14)

        self.nav_btns = {}
        self.nav_active = None
        self._add_nav_btn("New Download", "download")
        self._add_nav_btn("Library", "library")
        self._add_nav_btn("Settings", "settings")

        IconButton(self.sidebar, "Log out", variant="outline", command=self.show_login).pack(
            side="bottom", fill="x", padx=18, pady=18
        )

        # Main
        self.main = ctk.CTkFrame(self, fg_color=T.BG, corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(1, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        # Header
        self.header = ctk.CTkFrame(self.main, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", padx=PAD, pady=(PAD, 10))
        self.header.grid_columnconfigure(0, weight=1)

        self.page_title = ctk.CTkLabel(self.header, text="New Download", text_color=T.TEXT,
                                       font=("Segoe UI", 22, "bold"))
        self.page_title.grid(row=0, column=0, sticky="w")

        self.clock = ctk.CTkLabel(self.header, text="", text_color=T.SUB, font=("Segoe UI", 12, "bold"))
        self.clock.grid(row=0, column=1, sticky="e")
        self._tick_clock()

        # Pages container
        self.content = ctk.CTkFrame(self.main, fg_color="transparent")
        self.content.grid(row=1, column=0, sticky="nsew", padx=PAD, pady=(0, PAD))
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.pages = {
            "download": DownloadPage(self.content, app=self),
            "library": LibraryPage(self.content, app=self),
            "settings": SettingsPage(self.content, app=self),
        }

        for p in self.pages.values():
            p.grid(row=0, column=0, sticky="nsew")

        self.open_page("download")

    def _tick_clock(self):
        self.clock.configure(text=datetime.now().strftime("%Y-%m-%d  %H:%M"))
        self.after(1000, self._tick_clock)

    def _add_nav_btn(self, title, key):
        b = ctk.CTkButton(
            self.sidebar, text=title, height=44, corner_radius=14,
            fg_color="transparent", hover_color=T.CARD,
            text_color=T.SUB, font=("Segoe UI", 13, "bold"), anchor="w",
            command=lambda: self.open_page(key)
        )
        b.pack(fill="x", padx=18, pady=6)
        self.nav_btns[key] = b

    def open_page(self, key):
        if self.nav_active:
            self.nav_btns[self.nav_active].configure(fg_color="transparent", text_color=T.SUB)
        self.nav_btns[key].configure(fg_color=T.CARD, text_color=T.TEXT)
        self.nav_active = key

        self.pages[key].tkraise()
        self.page_title.configure(text=key.replace("_", " ").title())
        if key == "library":
            self.pages["library"].refresh()
        if key == "settings":
            self.pages["settings"].refresh_state()

    # =========================
    # DOWNLOAD ENGINE
    # =========================
    def enqueue_download(self, url, quality, save_dir, preset_title=None):
        job = DownloadJob(url, quality, save_dir, self.current_user, preset_title=preset_title)
        self.jobs.insert(0, job)
        self.pages["download"].add_job_card(job)
        self.toast("Navbatga qo'shildi", "ok")
        threading.Thread(target=self._download_worker, args=(job,), daemon=True).start()

    def _download_worker(self, job: DownloadJob):
        aria2 = shutil.which("aria2c")

        def ui_update():
            self.pages["download"].update_job_card(job)

        def hook(d):
            st = d.get("status")
            if st == "downloading":
                job.status = "downloading"

                pstr = d.get("_percent_str", "")
                if pstr:
                    job.percent = safe_float_percent(pstr)

                job.speed = d.get("_speed_str", "") or ""
                job.eta = d.get("_eta_str", "") or secs_to_eta(d.get("eta"))
                job.total = d.get("_total_bytes_str", "") or d.get("_total_bytes_estimate_str", "") or ""
                job.downloaded = d.get("_downloaded_bytes_str", "") or ""

                job.total_bytes = d.get("total_bytes") or d.get("total_bytes_estimate")
                job.downloaded_bytes = d.get("downloaded_bytes")

                # fallback text if numeric exists
                if not job.total and job.total_bytes:
                    job.total = format_bytes(job.total_bytes)
                if not job.downloaded and job.downloaded_bytes:
                    job.downloaded = format_bytes(job.downloaded_bytes)

                self.ui_events.put(ui_update)

            elif st == "finished":
                # file is downloaded, merging may happen; keep UI snappy
                job.status = "downloading"
                job.percent = max(job.percent, 0.95)
                self.ui_events.put(ui_update)

        # Quality -> yt-dlp format
        q = (job.quality or "").strip()

        if q.lower() == "audio mp3":
            fmt = "bestaudio/best"
        elif q.lower().startswith("best"):
            fmt = "bv*+ba/b"
        else:
            # "1080p" -> exact height
            try:
                h = int(q.lower().replace("p", ""))
                fmt = f"bv*[height={h}]+ba/b"
            except Exception:
                fmt = "bv*+ba/b"

        ydl_opts = {
            "outtmpl": os.path.join(job.save_dir, "%(title)s.%(ext)s"),
            "quiet": True,
            "noprogress": True,
            "progress_hooks": [hook],

            # speed & stability
            "concurrent_fragment_downloads": FRAGMENT_CONCURRENCY,
            "http_chunk_size": HTTP_CHUNK_SIZE,
            "retries": 10,
            "fragment_retries": 10,
            "socket_timeout": 30,
            "continuedl": True,

            # better filenames on Windows
            "windowsfilenames": True,
            "format": fmt,
        }

        # merge to mp4 for video
        if q.lower() != "audio mp3":
            ydl_opts["merge_output_format"] = "mp4"

        # MP3 postprocess
        if q.lower() == "audio mp3":
            ydl_opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3"}]

        # aria2c external downloader (video only)
        if aria2 and q.lower() != "audio mp3":
            ydl_opts["external_downloader"] = "aria2c"
            ydl_opts["external_downloader_args"] = {
                "aria2c": ["-x", str(ARIA2_CONNECTIONS), "-s", str(ARIA2_SPLIT), "-k", "1M", "--summary-interval=1"]
            }

        try:
            job.status = "downloading"
            self.ui_events.put(ui_update)

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(job.url, download=True)
                title = info.get("title")
                if title:
                    job.title = title

            job.status = "done"
            job.percent = 1.0
            self.ui_events.put(ui_update)

            hist = load_history()
            hist.append({
                "title": job.title,
                "url": job.url,
                "quality": job.quality,
                "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "user": job.user
            })
            save_history(hist)

            self.ui_events.put(lambda: self.toast("Yuklash yakunlandi!", "ok"))

        except Exception as e:
            job.status = "error"
            job.error = str(e)
            self.ui_events.put(ui_update)
            self.ui_events.put(lambda: self.toast("Xatolik yuz berdi", "err"))


# =========================
# PAGES
# =========================
class DownloadPage(ctk.CTkFrame):
    def __init__(self, master, app: PremiumApp):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.job_cards = {}
        self.checked_info = None
        self.checked_title = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 1) Link section
        self.card = ctk.CTkFrame(self, fg_color=T.CARD, corner_radius=RADIUS_CARD, border_width=1, border_color=T.BORDER)
        self.card.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        self.card.grid_columnconfigure(0, weight=1)

        self.link_entry = ctk.CTkEntry(
            self.card, height=44, corner_radius=12,
            fg_color=T.CARD2, border_color=T.BORDER,
            text_color=T.TEXT, placeholder_text="YouTube link..."
        )
        self.link_entry.grid(row=0, column=0, padx=15, pady=15, sticky="ew")

        self.btn_check = IconButton(self.card, "Check", command=self.check_video, width=110)
        self.btn_check.grid(row=0, column=1, padx=(0, 15), pady=15)

        # 2) Info section
        self.info = ctk.CTkFrame(self, fg_color=T.CARD, corner_radius=RADIUS_CARD, border_width=1, border_color=T.BORDER)
        self.info.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        self.info.grid_columnconfigure(1, weight=1)

        self.thumb_lbl = ctk.CTkLabel(self.info, text="Preview", width=160, height=90, fg_color=T.CARD2, corner_radius=10, text_color=T.MUTED)
        self.thumb_lbl.grid(row=0, column=0, rowspan=3, padx=15, pady=15, sticky="w")

        self.lbl_title = ctk.CTkLabel(self.info, text="Ready", font=("Segoe UI", 16, "bold"), text_color=T.TEXT)
        self.lbl_title.grid(row=0, column=1, sticky="w", padx=10, pady=(15, 2))

        self.lbl_meta = ctk.CTkLabel(self.info, text="Paste link and press Check.", font=("Segoe UI", 12), text_color=T.MUTED)
        self.lbl_meta.grid(row=1, column=1, sticky="w", padx=10, pady=(0, 10))

        # All qualities dropdown (after check)
        self.qual_var = ctk.StringVar(value="Best (max)")
        self.qual_menu = ctk.CTkOptionMenu(
            self.info,
            values=["Best (max)", "720p", "Audio MP3"],
            variable=self.qual_var,
            fg_color=T.CARD2,
            button_color=T.CARD2,
            button_hover_color=T.CARD,
            text_color=T.TEXT,
            dropdown_fg_color=T.CARD,
            dropdown_text_color=T.TEXT,
            dropdown_hover_color=T.CARD2,
            corner_radius=14,
            height=40,
            width=170
        )
        self.qual_menu.grid(row=2, column=1, sticky="w", padx=10, pady=(0, 15))

        self.btn_dl = IconButton(self.info, "Download", command=self.start_download, state="disabled", width=140)
        self.btn_dl.grid(row=2, column=2, sticky="e", padx=15, pady=(0, 15))

        # 3) Queue
        self.queue_wrap = ctk.CTkFrame(self, fg_color=T.CARD, corner_radius=RADIUS_CARD, border_width=1, border_color=T.BORDER)
        self.queue_wrap.grid(row=2, column=0, sticky="nsew")
        self.queue_wrap.grid_rowconfigure(1, weight=1)
        self.queue_wrap.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(self.queue_wrap, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=15, pady=(12, 8))
        head.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(head, text="Download Queue", text_color=T.TEXT, font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(head, text="Ring + ETA + Speed (Telegram style)", text_color=T.MUTED, font=("Segoe UI", 12)).grid(row=1, column=0, sticky="w")

        self.queue_frame = ctk.CTkScrollableFrame(self.queue_wrap, fg_color="transparent")
        self.queue_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))

    def _validate_url(self, url: str) -> bool:
        url = (url or "").strip()
        return bool(url) and (("youtube.com" in url) or ("youtu.be" in url))

    def _extract_qualities(self, info: dict) -> list[str]:
        formats = info.get("formats") or []
        heights = set()
        for f in formats:
            h = f.get("height")
            vcodec = f.get("vcodec")
            if h and vcodec and vcodec != "none":
                try:
                    heights.add(int(h))
                except Exception:
                    pass

        qlist = ["Best (max)"]
        for h in sorted(heights, reverse=True):
            qlist.append(f"{h}p")
        qlist.append("Audio MP3")

        # fallback minimal
        if len(qlist) <= 2:
            qlist = ["Best (max)", "1080p", "720p", "Audio MP3"]
        return qlist

    def check_video(self):
        url = self.link_entry.get().strip()
        if not self._validate_url(url):
            self.app.toast("Invalid YouTube link", "warn")
            return

        self.btn_check.configure(state="disabled", text="...")
        self.lbl_title.configure(text="Searching...")
        self.lbl_meta.configure(text="Fetching video info...")
        self.btn_dl.configure(state="disabled")
        self.thumb_lbl.configure(text="...", image=None)
        self.thumb_lbl.image = None

        def run():
            try:
                with yt_dlp.YoutubeDL({'quiet': True}) as ydl:
                    info = ydl.extract_info(url, download=False)

                title = info.get('title', 'Unknown')
                uploader = info.get("uploader") or info.get("channel") or "Unknown channel"
                duration = info.get("duration") or 0
                dur_text = f"{duration//60}m {duration%60:02d}s" if duration else "—"

                thumb_url = info.get('thumbnail')
                qualities = self._extract_qualities(info)

                cimg = None
                if THUMB_OK and thumb_url:
                    try:
                        r = requests.get(thumb_url, timeout=6)
                        img_data = io.BytesIO(r.content)
                        pil_img = Image.open(img_data).convert("RGB")
                        pil_img = pil_img.resize((160, 90))
                        cimg = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(160, 90))
                    except Exception:
                        cimg = None

                def ui():
                    self.checked_info = info
                    self.checked_title = title

                    self.lbl_title.configure(text=title[:70] + ("…" if len(title) > 70 else ""))
                    self.lbl_meta.configure(text=f"{uploader}  •  {dur_text}")

                    self.qual_menu.configure(values=qualities)
                    # default: 720p if exists else Best
                    if "720p" in qualities:
                        self.qual_var.set("720p")
                    else:
                        self.qual_var.set(qualities[0])

                    if cimg:
                        self.thumb_lbl.configure(image=cimg, text="")
                        self.thumb_lbl.image = cimg
                    else:
                        self.thumb_lbl.configure(text="Preview", text_color=T.MUTED)

                    self.btn_dl.configure(state="normal")
                    self.btn_check.configure(state="normal", text="Check")
                    self.app.toast(f"{max(0, len(qualities)-2)} quality found", "ok")

                self.app.ui_events.put(ui)

            except Exception:
                self.app.ui_events.put(lambda: self.app.toast("Video topilmadi", "err"))
                self.app.ui_events.put(lambda: self.btn_check.configure(state="normal", text="Check"))
                self.app.ui_events.put(lambda: self.lbl_title.configure(text="Not found"))
                self.app.ui_events.put(lambda: self.lbl_meta.configure(text="Link xato yoki video yo'q."))
                self.app.ui_events.put(lambda: self.btn_dl.configure(state="disabled"))

        threading.Thread(target=run, daemon=True).start()

    def start_download(self):
        url = self.link_entry.get().strip()
        if not self._validate_url(url):
            self.app.toast("Invalid link", "warn")
            return

        savedir = filedialog.askdirectory(initialdir=DEFAULT_SAVE_DIR)
        if not savedir:
            return

        q = self.qual_var.get().strip()
        self.app.enqueue_download(url, q, savedir, preset_title=self.checked_title)

    def add_job_card(self, job: DownloadJob):
        card = ctk.CTkFrame(self.queue_frame, fg_color=T.CARD2, corner_radius=14, border_width=1, border_color=T.BORDER)
        card.pack(fill="x", padx=10, pady=8)
        card.grid_columnconfigure(1, weight=1)

        ring = RingProgress(card, size=44, thickness=4)
        ring.grid(row=0, column=0, rowspan=2, padx=14, pady=14, sticky="w")
        ring.set_mode("indeterminate")

        title = ctk.CTkLabel(card, text=job.title[:60], text_color=T.TEXT, font=("Segoe UI", 13, "bold"))
        title.grid(row=0, column=1, sticky="w", padx=(0, 14), pady=(14, 2))

        meta = ctk.CTkLabel(card, text=f"{job.quality}  •  queued", text_color=T.MUTED, font=("Segoe UI", 11))
        meta.grid(row=1, column=1, sticky="w", padx=(0, 14), pady=(0, 14))

        right = ctk.CTkLabel(card, text="", text_color=T.SUB, font=("Segoe UI", 11, "bold"))
        right.grid(row=0, column=2, rowspan=2, sticky="e", padx=14, pady=14)

        self.job_cards[job.id] = (ring, title, meta, right)
        self.update_job_card(job)

    def update_job_card(self, job: DownloadJob):
        if job.id not in self.job_cards:
            return
        ring, title, meta, right = self.job_cards[job.id]

        title.configure(text=(job.title[:64] + "…") if len(job.title) > 64 else job.title)

        if job.status == "queued":
            ring.set_mode("indeterminate")
            meta.configure(text=f"{job.quality}  •  queued", text_color=T.MUTED)
            right.configure(text="")

        elif job.status == "downloading":
            ring.set_value(job.percent)
            meta.configure(text=f"{job.quality}  •  downloading", text_color=T.MUTED)

            parts = [f"{int(job.percent*100)}%"]
            if job.speed:
                parts.append(job.speed)
            if job.eta:
                parts.append(f"ETA {job.eta}")

            # show downloaded/total if available
            if job.downloaded or job.total:
                if job.downloaded and job.total:
                    parts.append(f"{job.downloaded}/{job.total}")
                elif job.total:
                    parts.append(job.total)

            right.configure(text="  •  ".join(parts))

        elif job.status == "done":
            ring.set_mode("done")
            meta.configure(text=f"{job.quality}  •  done", text_color=T.OK)
            right.configure(text="Saved")

        elif job.status == "error":
            ring.set_mode("error")
            meta.configure(text=f"{job.quality}  •  error", text_color=T.DANGER)
            err = (job.error or "Failed").splitlines()[0]
            right.configure(text=err[:42] + ("…" if len(err) > 42 else ""))


class LibraryPage(ctk.CTkFrame):
    def __init__(self, master, app: PremiumApp):
        super().__init__(master, fg_color="transparent")
        self.app = app

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self, fg_color=T.CARD, corner_radius=RADIUS_CARD, border_width=1, border_color=T.BORDER)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        top.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(top, placeholder_text="Search history...", fg_color=T.CARD2,
                                  border_color=T.BORDER, text_color=T.TEXT, height=42, corner_radius=12)
        self.entry.grid(row=0, column=0, padx=15, pady=15, sticky="ew")
        self.entry.bind("<KeyRelease>", lambda e: self.refresh())

        self.scroll = ctk.CTkScrollableFrame(self, fg_color=T.CARD, corner_radius=RADIUS_CARD,
                                             border_width=1, border_color=T.BORDER)
        self.scroll.grid(row=1, column=0, sticky="nsew")

    def refresh(self):
        for w in self.scroll.winfo_children():
            w.destroy()

        hist = load_history()
        q = (self.entry.get() or "").lower().strip()

        shown = 0
        for item in reversed(hist):
            if item.get("user") != self.app.current_user:
                continue

            title = item.get("title", "")
            if q and q not in title.lower():
                continue

            f = ctk.CTkFrame(self.scroll, fg_color=T.CARD2, corner_radius=14, border_width=1, border_color=T.BORDER)
            f.pack(fill="x", padx=12, pady=8)

            ctk.CTkLabel(f, text=title, text_color=T.TEXT, font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
            ctk.CTkLabel(
                f,
                text=f"{item.get('quality','')}  •  {item.get('date','')}",
                text_color=T.MUTED, font=("Segoe UI", 10)
            ).pack(anchor="w", padx=12, pady=(0, 10))

            shown += 1

        if shown == 0:
            ctk.CTkLabel(self.scroll, text="No history found.", text_color=T.MUTED, font=("Segoe UI", 12)).pack(pady=20)


class SettingsPage(ctk.CTkFrame):
    def __init__(self, master, app: PremiumApp):
        super().__init__(master, fg_color="transparent")
        self.app = app

        self.grid_columnconfigure(0, weight=1)

        self.card = ctk.CTkFrame(self, fg_color=T.CARD, corner_radius=RADIUS_CARD, border_width=1, border_color=T.BORDER)
        self.card.pack(fill="x")

        ctk.CTkLabel(self.card, text="Settings", text_color=T.TEXT, font=("Segoe UI", 16, "bold")).pack(
            anchor="w", padx=18, pady=(16, 6)
        )

        self.lbl_aria2 = ctk.CTkLabel(self.card, text="", text_color=T.MUTED, font=("Segoe UI", 12, "bold"))
        self.lbl_aria2.pack(anchor="w", padx=18, pady=(0, 8))

        self.lbl_face = ctk.CTkLabel(self.card, text="", text_color=T.MUTED, font=("Segoe UI", 12))
        self.lbl_face.pack(anchor="w", padx=18, pady=(0, 12))

        row = ctk.CTkFrame(self.card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 16))
        row.grid_columnconfigure(0, weight=1)

        IconButton(row, "Rebuild Face Model", variant="outline", command=self.rebuild_face, width=200).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            self.card,
            text=(
                f"Speed tuning:\n"
                f"• concurrent_fragment_downloads = {FRAGMENT_CONCURRENCY}\n"
                f"• http_chunk_size = {HTTP_CHUNK_SIZE//1024//1024}MB\n"
                f"• aria2c bo'lsa: -x {ARIA2_CONNECTIONS}  -s {ARIA2_SPLIT}\n\n"
                f"FaceID: face/username/*.jpg (username ALLOWED_USERS ichida bo'lsin)"
            ),
            text_color=T.MUTED, font=("Segoe UI", 12), justify="left"
        ).pack(anchor="w", padx=18, pady=(0, 16))

        self.refresh_state()

    def refresh_state(self):
        aria2 = shutil.which("aria2c")
        self.lbl_aria2.configure(
            text=f"aria2c speed booster: {'FOUND ✅' if aria2 else 'NOT FOUND ❌ (optional)'}",
            text_color=T.OK if aria2 else T.WARN
        )

        face_ready = os.path.exists(LBPH_MODEL_FILE) and os.path.exists(LBPH_LABELS_FILE)
        self.lbl_face.configure(
            text=f"FaceID model: {'READY' if face_ready else 'NOT BUILT'}",
            text_color=T.OK if face_ready else T.WARN
        )

    def rebuild_face(self):
        def worker():
            try:
                for p in [LBPH_MODEL_FILE, LBPH_LABELS_FILE]:
                    if os.path.exists(p):
                        os.remove(p)
                rec, id2 = train_or_load_lbph_model()
                self.app._lbph_recognizer = rec
                self.app._lbph_id_to_name = id2
                self.app.ui_events.put(lambda: (self.refresh_state(), self.app.toast("Face model rebuilt", "ok")))
            except Exception as e:
                self.app.ui_events.put(lambda: self.app.toast(str(e), "err"))

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    app = PremiumApp()
    app.mainloop()
