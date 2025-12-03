import os, time, traceback
from tkinter import *
from tkinter import ttk, filedialog, messagebox
from dotenv import load_dotenv

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

import vk_api
from vk_api.upload import VkUpload

# ---------- ENV ----------
load_dotenv()
VK_ACCESS_TOKEN = os.getenv("VK_ACCESS_TOKEN") or ""
VK_GROUP_ID = int(os.getenv("VK_GROUP_ID", "0") or "0")
TEMPLATE = os.getenv("TEMPLATE", "{x}")
POST_GAP_HOURS = int(os.getenv("POST_GAP_HOURS", "4") or "4")

# ---------- VK ----------
def vk_session():
    if not VK_ACCESS_TOKEN or not VK_GROUP_ID:
        raise RuntimeError("Set VK_ACCESS_TOKEN and VK_GROUP_ID in .env")
    return vk_api.VkApi(token=VK_ACCESS_TOKEN)

def render_template(x_val: str, tmpl: str) -> str:
    t = (tmpl or "").replace("\\n", "\n").replace("{x}", x_val)
    return t.replace(" #x", f" #{x_val}").replace("#x", f"#{x_val}")

def upload_photos(vk, group_id: int, paths: list[str]) -> list[str]:
    if not paths: return []
    up = VkUpload(vk)
    atts = []
    for p in paths:
        tmp = None
        path = p
        try:
            ext = os.path.splitext(p)[1].lower()
            if ext in (".webp", ".bmp") and PIL_AVAILABLE:
                img = Image.open(p).convert("RGB")
                tmp = p + ".tmp.png"
                img.save(tmp, "PNG")
                path = tmp
            ph = up.photo_wall(photos=[path], group_id=group_id)
            if ph and isinstance(ph, list):
                a = ph[0]; atts.append(f"photo{a['owner_id']}_{a['id']}")
        finally:
            if tmp and os.path.exists(tmp):
                try: os.remove(tmp)
                except: pass
    return atts

def last_postponed_ts(vk, group_id: int) -> int | None:
    r = vk.method("wall.get", {"owner_id": -group_id, "filter": "postponed", "count": 100})
    items = r.get("items", []) or []
    return max((it.get("date", 0) for it in items if isinstance(it, dict)), default=None)

def schedule_post(vk, group_id: int, message: str, atts: list[str], ts: int) -> int | None:
    r = vk.method("wall.post", {
        "owner_id": -group_id, "from_group": 1,
        "message": message, "attachments": ",".join(atts) if atts else "",
        "publish_date": int(ts)
    })
    return r.get("post_id")

# ---------- UI (Minimal) ----------
BG = "#ffffff"
FG = "#111111"
MUTED = "#6b7280"
ACCENT = "#111111"   # чёрная кнопка
BORDER = "#e5e7eb"

FONT = ("Segoe UI", 10)
FONT_MONO = ("Cascadia Code", 10)

class App(Tk):
    def __init__(self):
        super().__init__()
        self.title("VK Scheduler")
        self.geometry("500x500")
        self.configure(bg=BG)
        self.resizable(False, False)  

        self.style = ttk.Style(self); self.style.theme_use("clam")
        self._style_minimal()

        self.var_x = StringVar()
        self.photos: list[str] = []
        self._thumbs: list[ImageTk.PhotoImage] = []

        root = ttk.Frame(self, padding=12, style="Plain.TFrame"); root.pack(fill="both", expand=True)

        # Row 0: x + buttons
        ttk.Entry(root, textvariable=self.var_x, width=40).grid(row=0, column=0, sticky="we", padx=(0,8))
        ttk.Button(root, text="Choose photos", style="Thin.TButton", command=self.pick_photos)\
            .grid(row=0, column=1, padx=0)
        ttk.Button(root, text="Post", style="Primary.TButton", command=self.on_schedule)\
            .grid(row=0, column=2, padx=(8,0))
        self.lbl_count = ttk.Label(root, text="No photos", style="Muted.TLabel")
        self.lbl_count.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6,0))

        # Divider
        ttk.Separator(root).grid(row=2, column=0, columnspan=3, sticky="we", pady=12)

        # Preview
        self.preview = ttk.Frame(root, style="Plain.TFrame")
        self.preview.grid(row=3, column=0, columnspan=3, sticky="we")
        root.grid_columnconfigure(0, weight=1)

        # Logs
        ttk.Separator(root).grid(row=4, column=0, columnspan=3, sticky="we", pady=12)
        self.logbox = Text(root, height=8, wrap="word", bg=BG, fg=FG,
                           relief="flat", font=FONT_MONO)
        self.logbox.grid(row=5, column=0, columnspan=3, sticky="nsew")
        self.logbox.configure(highlightthickness=1, highlightbackground=BORDER, highlightcolor=BORDER)
        root.grid_rowconfigure(5, weight=1)

        self.bind("<Return>", lambda e: self.on_schedule())

    # ---- styling ----
    def _style_minimal(self):
        s = self.style
        s.configure(".", background=BG, foreground=FG, font=FONT)
        s.configure("Plain.TFrame", background=BG)
        s.configure("Muted.TLabel", background=BG, foreground=MUTED)
        s.configure("TEntry", fieldbackground=BG, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, padding=6)
        s.map("TEntry", bordercolor=[("focus", "#111111")])
        s.configure("Thin.TButton", background=BG, foreground=FG, bordercolor=BORDER, padding=(10,6))
        s.map("Thin.TButton",
              background=[("active", "#f3f4f6")],
              bordercolor=[("active", "#d1d5db")])
        s.configure("Primary.TButton", background=ACCENT, foreground="#ffffff", padding=(12,6), bordercolor=ACCENT)
        s.map("Primary.TButton", background=[("active", "#000000")])

    # ---- utils ----
    def log(self, s: str):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", s.rstrip()+"\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")
        self.update_idletasks()

    def clear_preview(self):
        for w in self.preview.winfo_children(): w.destroy()
        self._thumbs.clear()

    def build_preview(self):
        self.clear_preview()
        if not self.photos:
            ttk.Label(self.preview, text="No images", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
            return
        if not PIL_AVAILABLE:
            for i, p in enumerate(self.photos):
                ttk.Label(self.preview, text=os.path.basename(p)).grid(row=0, column=i, padx=6, pady=6, sticky="w")
            return
        max_w, pad, cols = 140, 6, 5
        r = c = 0
        for p in self.photos:
            try:
                img = Image.open(p)
                w, h = img.size
                if w > max_w:
                    h = int(h * (max_w / w)); w = max_w
                img = img.convert("RGB").resize((w, h))
                tkimg = ImageTk.PhotoImage(img); self._thumbs.append(tkimg)
                Label(self.preview, image=tkimg, bd=0, bg=BG).grid(row=r, column=c, padx=pad, pady=pad, sticky="w")
                c += 1
                if c >= cols: c = 0; r += 1
            except Exception as e:
                ttk.Label(self.preview, text=f"{os.path.basename(p)} (preview error)", style="Muted.TLabel")\
                    .grid(row=r, column=c, padx=pad, pady=pad, sticky="w")
                c += 1

    # ---- actions ----
    def pick_photos(self):
        files = filedialog.askopenfilenames(
            title="Choose images",
            filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")]
        )
        if not files: return
        self.photos = list(files)[:10]
        self.lbl_count.config(text=f"{len(self.photos)} selected")
        self.build_preview()

    def on_schedule(self):
        try:
            x = self.var_x.get().strip()
            if not x: return messagebox.showerror("Error", "Field x is empty")
            if not self.photos: return messagebox.showerror("Error", "Choose images")

            vk = vk_session()
            msg = render_template(x, TEMPLATE)

            self.log("Uploading photos …")
            atts = upload_photos(vk, VK_GROUP_ID, self.photos)
            if not atts: return self.log("[ERR] Photos were not uploaded")

            now = int(time.time())
            last = last_postponed_ts(vk, VK_GROUP_ID)
            base = last if last is not None else now + 15*60
            ts = base + POST_GAP_HOURS * 3600

            self.log(f"Scheduling for {time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))} …")
            post_id = schedule_post(vk, VK_GROUP_ID, msg, atts, ts)
            self.log(f"[OK] Scheduled. post_id={post_id}")

            self.photos.clear(); self.clear_preview()
            self.lbl_count.config(text="No photos")
            self.var_x.set("")
        except Exception as e:
            self.log(f"[ERR] {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    App().mainloop()
