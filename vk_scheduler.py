import os
import time
import traceback
import requests

from dotenv import load_dotenv
from tkinter import *
from tkinter import ttk, filedialog, messagebox

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

load_dotenv()

VK_ACCESS_TOKEN = os.getenv("VK_ACCESS_TOKEN")
VK_GROUP_ID = os.getenv("VK_GROUP_ID")
POST_GAP_HOURS = os.getenv("POST_GAP_HOURS")
TEMPLATE = os.getenv("TEMPLATE")

if not VK_ACCESS_TOKEN:
    raise RuntimeError("VK_ACCESS_TOKEN is missing")

if not VK_GROUP_ID:
    raise RuntimeError("VK_GROUP_ID is missing")

if not POST_GAP_HOURS:
    raise RuntimeError("POST_GAP_HOURS is missing")

if not TEMPLATE:
    raise RuntimeError("TEMPLATE is missing")

VK_GROUP_ID = int(VK_GROUP_ID)
POST_GAP_HOURS = int(POST_GAP_HOURS)

print("TOKEN:", VK_ACCESS_TOKEN[:20])
print("GROUP:", VK_GROUP_ID)

# ---------- VK ----------
def vk_call(method: str, params: dict) -> dict:
    p = {"access_token": VK_ACCESS_TOKEN, "v": "5.131", **params}
    r = requests.get(f"https://api.vk.com/method/{method}", params=p).json()
    if "error" in r:
        raise Exception(f"VK Error {r['error']['error_code']}: {r['error']['error_msg']}")
    return r["response"]

def render_template(x_val: str, tmpl: str) -> str:
    t = (tmpl or "").replace("\\n", "\n").replace("{x}", x_val)
    return t.replace(" #x", f" #{x_val}").replace("#x", f"#{x_val}")

def upload_photos(group_id: int, paths: list) -> list:
    atts = []
    for path in paths:
        resp = vk_call("photos.getWallUploadServer", {"group_id": group_id})
        upload_url = resp["upload_url"]
        with open(path, "rb") as f:
            r = requests.post(upload_url, files={"photo": f}).json()
        saved = vk_call("photos.saveWallPhoto", {
            "group_id": group_id,
            "photo":    r["photo"],
            "server":   r["server"],
            "hash":     r["hash"]
        })
        photo = saved[0]
        atts.append(f"photo{photo['owner_id']}_{photo['id']}")
    return atts

def last_postponed_ts(group_id: int) -> int | None:
    resp = vk_call("wall.get", {"owner_id": -group_id, "filter": "postponed", "count": 100})
    items = resp.get("items", []) or []
    dates = [it.get("date", 0) for it in items if isinstance(it, dict)]
    return max(dates, default=None)

def schedule_post(group_id: int, message: str, atts: list, ts: int) -> int | None:
    resp = vk_call("wall.post", {
        "owner_id":     -group_id,
        "from_group":   1,
        "message":      message,
        "attachments":  ",".join(atts) if atts else "",
        "publish_date": int(ts)
    })
    return resp.get("post_id")

# ---------- UI ----------
BG     = "#ffffff"
FG     = "#111111"
MUTED  = "#6b7280"
ACCENT = "#111111"
BORDER = "#e5e7eb"
FONT      = ("Segoe UI", 10)
FONT_MONO = ("Cascadia Code", 10)

class App(Tk):
    def __init__(self):
        super().__init__()
        self.title("VK Scheduler")
        self.geometry("500x500")
        self.configure(bg=BG)
        self.resizable(False, False)

        self.style = ttk.Style(self)
        self.style.theme_use("clam")
        self._style_minimal()

        self.var_x = StringVar()
        self.photos: list[str] = []
        self._thumbs: list = []

        root = ttk.Frame(self, padding=12, style="Plain.TFrame")
        root.pack(fill="both", expand=True)

        ttk.Entry(root, textvariable=self.var_x, width=40)\
            .grid(row=0, column=0, sticky="we", padx=(0, 8))
        ttk.Button(root, text="Choose photos", style="Thin.TButton", command=self.pick_photos)\
            .grid(row=0, column=1)
        ttk.Button(root, text="Post", style="Primary.TButton", command=self.on_schedule)\
            .grid(row=0, column=2, padx=(8, 0))

        self.lbl_count = ttk.Label(root, text="No photos", style="Muted.TLabel")
        self.lbl_count.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        ttk.Separator(root).grid(row=2, column=0, columnspan=3, sticky="we", pady=12)

        self.preview = ttk.Frame(root, style="Plain.TFrame")
        self.preview.grid(row=3, column=0, columnspan=3, sticky="we")
        root.grid_columnconfigure(0, weight=1)

        ttk.Separator(root).grid(row=4, column=0, columnspan=3, sticky="we", pady=12)

        self.logbox = Text(root, height=8, wrap="word", bg=BG, fg=FG,
                           relief="flat", font=FONT_MONO)
        self.logbox.grid(row=5, column=0, columnspan=3, sticky="nsew")
        self.logbox.configure(highlightthickness=1,
                               highlightbackground=BORDER,
                               highlightcolor=BORDER)
        root.grid_rowconfigure(5, weight=1)

        self.bind("<Return>", lambda e: self.on_schedule())

    def _style_minimal(self):
        s = self.style
        s.configure(".",              background=BG, foreground=FG, font=FONT)
        s.configure("Plain.TFrame",  background=BG)
        s.configure("Muted.TLabel",  background=BG, foreground=MUTED)
        s.configure("TEntry",        fieldbackground=BG, bordercolor=BORDER,
                                     lightcolor=BORDER, darkcolor=BORDER, padding=6)
        s.map("TEntry",              bordercolor=[("focus", "#111111")])
        s.configure("Thin.TButton",  background=BG, foreground=FG,
                                     bordercolor=BORDER, padding=(10, 6))
        s.map("Thin.TButton",
              background=[("active", "#f3f4f6")],
              bordercolor=[("active", "#d1d5db")])
        s.configure("Primary.TButton", background=ACCENT, foreground="#ffffff",
                                       padding=(12, 6), bordercolor=ACCENT)
        s.map("Primary.TButton", background=[("active", "#000000")])

    def log(self, s: str):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", s.rstrip() + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")
        self.update_idletasks()

    def clear_preview(self):
        for w in self.preview.winfo_children():
            w.destroy()
        self._thumbs.clear()

    def build_preview(self):
        self.clear_preview()
        if not self.photos:
            ttk.Label(self.preview, text="No images", style="Muted.TLabel")\
                .grid(row=0, column=0, sticky="w")
            return
        if not PIL_AVAILABLE:
            for i, p in enumerate(self.photos):
                ttk.Label(self.preview, text=os.path.basename(p))\
                    .grid(row=0, column=i, padx=6, pady=6, sticky="w")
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
                tkimg = ImageTk.PhotoImage(img)
                self._thumbs.append(tkimg)
                Label(self.preview, image=tkimg, bd=0, bg=BG)\
                    .grid(row=r, column=c, padx=pad, pady=pad, sticky="w")
                c += 1
                if c >= cols:
                    c = 0; r += 1
            except Exception:
                ttk.Label(self.preview,
                          text=f"{os.path.basename(p)} (preview error)",
                          style="Muted.TLabel")\
                    .grid(row=r, column=c, padx=pad, pady=pad, sticky="w")
                c += 1

    def pick_photos(self):
        files = filedialog.askopenfilenames(
            title="Choose images",
            filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")]
        )
        if not files:
            return
        self.photos = list(files)[:10]
        self.lbl_count.config(text=f"{len(self.photos)} selected")
        self.build_preview()

    def on_schedule(self):
        try:
            x = self.var_x.get().strip()
            if not x:
                return messagebox.showerror("Error", "Field x is empty")
            if not self.photos:
                return messagebox.showerror("Error", "Choose images")

            msg = render_template(x, TEMPLATE)

            self.log("Uploading photos …")
            atts = upload_photos(VK_GROUP_ID, self.photos)
            if not atts:
                return self.log("[ERR] Photos were not uploaded")

            now  = int(time.time())
            last = last_postponed_ts(VK_GROUP_ID)
            base = last if last is not None else now + 15 * 60
            ts   = base + POST_GAP_HOURS * 3600

            self.log(f"Scheduling for {time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))} …")
            post_id = schedule_post(VK_GROUP_ID, msg, atts, ts)
            self.log(f"[OK] Scheduled. post_id={post_id}")

            self.photos.clear()
            self.clear_preview()
            self.lbl_count.config(text="No photos")
            self.var_x.set("")

        except Exception as e:
            self.log(f"[ERR] {e}\n{traceback.format_exc()}")

if __name__ == "__main__":
    App().mainloop()
