# -*- coding: utf-8 -*-
"""Zwift 车库风格的装备可视化选择窗口（Toplevel）。

用法（bot_studio）：
    from gear_ui import GarageWindow
    GarageWindow(self, db, rider, on_apply=cb, rider_label="...")

rider 为 bot_teams.txt 里的车手 dict；on_apply(cat, item) 由调用方落盘。
"""
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

import profile_io

BG = "#080b0f"
BG2 = "#0d1218"
PANEL = "#11161d"
PANEL2 = "#181f27"
PANEL3 = "#202932"
LINE = "#2a333d"
FG = "#e8edf2"
SUB = "#8494a4"
DIM = "#5d6b7a"
ORANGE = "#fc4c02"
ORANGE2 = "#ff8a3d"
BLUE = "#24a9ff"
GREEN = "#3fd07f"
TILE = "#e9ebee"      # 参考截图里的浅灰装备卡底
TILE2 = "#dfe3e6"     # 无预览图时的稍暗卡底
LABELBAR = "#171d24"
CAP_FG = "#cfd8e2"     # 卡片底条标题字
CAP_YEAR = "#8c98a6"
CAP_DIM = "#9aa5b1"


def apply_palette(pal):
    """由 bot_studio 的主题切换调用：同名的模块变量换成新主题色。"""
    g = globals()
    for k, v in pal.items():
        if k in g:
            g[k] = v

CATS = [
    ("frame", "车架", "bike_frame", "frame_zwiftcarbon"),    ("wheel", "轮组", "bike_wheel_front", "wheel_bontrager"),
    ("jersey", "车衣", "ride_jersey", "custom_icon_jersey"),
    ("helmet", "头盔", "ride_helmet_type", "zwifthelmet"),
    ("glasses", "眼镜", "glasses_type", "glasses_generic01"),
    ("shoes", "鞋子", "ride_shoes_type", "zwiftshoe"),
    ("socks", "袜子", "ride_socks_type", "custom_icon_socks"),
]
CARD_W, CARD_H = 138, 168
IMG = 108
PAGE = 120


def rrect(cv, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


def cut_white(im, thresh=232, soft=18):
    """把白底抠成透明（保留抗锯齿边缘），用于 256×256 的 frame_/wheel_ 渲染图。"""
    im = im.convert("RGBA")
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            m = min(r, g, b)
            if m >= thresh:
                px[x, y] = (r, g, b, 0)
            elif m >= thresh - soft:
                px[x, y] = (r, g, b, int(a * (thresh - m) / float(soft)))
    return im


class Card(tk.Canvas):
    def __init__(self, master, item, on_click):
        super().__init__(master, width=CARD_W, height=CARD_H, bg=master["bg"],
                         highlightthickness=0, bd=0)
        self.item = item
        self.on_click = on_click
        self.selected = False
        self._photo = None
        self._icon = None
        self.draw()
        self.bind("<Button-1>", lambda e: on_click(item))
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))

    def set_photo(self, ph):
        self._photo = ph
        self.draw()
        # 高 DPI 下 Canvas 偶尔不重绘图片项，延迟补一次
        self.after(60, self._repaint)

    def _repaint(self):
        try:
            self.delete("all")
            self.draw()
            self.update_idletasks()
        except Exception:
            pass

    def set_icon(self, ph):
        self._icon = ph
        self.draw()

    def draw(self):
        self.delete("all")
        bgc = TILE2 if (self._photo is None and self._icon is not None) else TILE
        rrect(self, 2, 2, CARD_W - 2, CARD_H - 2, 10, fill=bgc, outline="")
        rrect(self, 2, CARD_H - 32, CARD_W - 2, CARD_H - 2, 10, fill=LABELBAR, outline="")
        self.create_rectangle(2, CARD_H - 30, CARD_W - 2, CARD_H - 8,
                              fill=LABELBAR, outline="")
        cy = 2 + (CARD_H - 36) // 2
        if self._photo is not None:
            self.create_image(CARD_W // 2, cy, image=self._photo)
        elif self._icon is not None:
            self.create_image(CARD_W // 2, cy - 4, image=self._icon)
            self.create_text(CARD_W // 2, CARD_H - 46, text="无客户端位图",
                             fill=CAP_DIM, font=("Segoe UI", 7))
        year = str(self.item.get("year") or "")
        if year:
            self.create_text(CARD_W - 12, 14, text=year, fill=CAP_YEAR,
                             font=("Segoe UI", 7), anchor="e")
        name = self.item.get("name", "")
        if len(name) > 16:
            name = name[:15] + "…"
        self.create_text(CARD_W // 2, CARD_H - 16, text=name, fill=CAP_FG,
                         font=("Segoe UI", 8))
        self._paint_state()

    def _paint_state(self):
        self.delete("state")
        if self.selected:
            rrect(self, 2, 2, CARD_W - 2, CARD_H - 2, 10, outline=ORANGE, width=2, tags="state")
            self.create_oval(CARD_W - 26, 6, CARD_W - 6, 26, fill=GREEN, outline="", tags="state")
            self.create_text(CARD_W - 16, 16, text="✓", fill="#0b1218",
                             font=("Segoe UI", 10, "bold"), tags="state")

    def set_selected(self, v):
        self.selected = v
        self._paint_state()

    def _hover(self, on):
        self.delete("hover")
        if not self.selected and on:
            rrect(self, 2, 2, CARD_W - 2, CARD_H - 2, 10, outline=BLUE, width=1, tags="hover")


class GarageWindow(tk.Toplevel):
    def __init__(self, master, db, rider, on_apply=None, rider_label=""):
        super().__init__(master)
        self.db = db
        self.rider = dict(rider or {})
        self.on_apply = on_apply
        self.rider_label = rider_label
        self.cat = "frame"
        self.query = ""
        self.selected_item = None
        self._photos = {}
        self._icons = {}
        self._pil = {}
        self._cards = []
        self._rows = []
        self._tok = 0
        self._loading = set()
        self._pump_job = None
        self._per = 0
        self.page = 0
        self._all_rows = []
        self._q = queue.Queue()
        self._icon_widgets = {}
        self._last_img = None
        self._hero = {}
        self._hero_pil = {}

        self.title("Zwift 车库 · 装备可视化编辑")
        self.configure(bg=BG)
        w, h = 1360, 820
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry("%dx%d+%d+%d" % (min(w, sw - 40), min(h, sh - 90),
                                       max(0, (sw - w) // 2), 40))
        try:
            self._build()
        except Exception:
            self._log_error()
        # 首帧兜底：Tk 在高 DPI/重负载下偶尔有个别区域不重绘，强制补一次布局
        self.after(60, self._first_paint)
        self.after(600, self._second_paint)
        self.bind("<Escape>", lambda e: self.close())

    def _log_error(self):
        import traceback
        tb = traceback.format_exc()
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "_garage_error.log"), "a", encoding="utf-8") as f:
                f.write(tb + "\n")
        except Exception:
            pass
        try:
            from tkinter import messagebox
            if "No module named 'PIL'" in tb:
                import sys as _sys
                tip = ("装备图形需要 Pillow（PIL），当前解释器缺少这个库：\n\n%s\n\n"
                       "请在命令提示符里执行：\n\"%s\" -m pip install pillow "
                       "-i https://pypi.tuna.tsinghua.edu.cn/simple\n\n"
                       "或直接双击「启动机器人编辑器.bat」，它会自动挑选已装好 Pillow 的 Python。"
                       % (_sys.executable, _sys.executable))
                messagebox.showerror("车库构建失败：缺少 Pillow", tip)
            else:
                messagebox.showerror("车库构建失败", tb[-1500:])
        except Exception:
            pass

    def _first_paint(self):
        try:
            self.update_idletasks()
            try:
                self.attributes("-topmost", True)
                self.after(800, lambda: self.attributes("-topmost", False))
            except Exception:
                pass
            self.lift()
            self.focus_force()
            if getattr(self, "_tiles", None):
                for key, t in self._tiles.items():
                    t["frame"].update_idletasks()
            self._select_cat(self.cat)
        except Exception:
            self._log_error()

    def _second_paint(self):
        try:
            self._select_cat(self.cat)
            self._lay_out()
            self.update()
        except Exception:
            self._log_error()

    def close(self):
        try:
            if self._pump_job is not None:
                self.after_cancel(self._pump_job)
                self._pump_job = None
        except Exception:
            pass
        try:
            self.canvas.unbind_all("<MouseWheel>")
        except Exception:
            pass
        self.destroy()

    # ---------------- 布局 ----------------
    def _build(self):
        head = tk.Frame(self, bg=BG2, height=62)
        head.pack(side="top", fill="x")
        head.pack_propagate(False)
        left = tk.Frame(head, bg=BG2)
        left.pack(side="left", padx=16, pady=9)
        tk.Label(left, text="GARAGE", bg=BG2, fg=FG, font=("Bahnschrift", 15, "bold")).pack(anchor="w")
        src = os.path.dirname(self.db.assets_root.rstrip("\\/")) if getattr(self.db, "assets_root", "") else ""
        tk.Label(left, text="装备可视化 · 图形自动取自客户端 %s" % (src or "wad"),
                 bg=BG2, fg=DIM, font=("Segoe UI", 8)).pack(anchor="w")
        tk.Label(head, text=self.rider_label, bg=BG2, fg=SUB,
                 font=("Segoe UI", 9)).pack(side="right", padx=16)
        btnbox = tk.Frame(head, bg=BG2)
        btnbox.pack(side="right", pady=10)
        for txt, cmd in (("读取客户端档", self._load_profile), ("写入客户端档", self._save_profile)):
            tk.Button(btnbox, text=txt, command=cmd, bg=PANEL, fg=SUB,
                      activebackground=PANEL2, activeforeground=FG, relief="flat",
                      bd=0, font=("Segoe UI", 8), padx=10, pady=4, cursor="hand2"
                      ).pack(side="left", padx=(0, 6))

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)

        rail = tk.Frame(body, bg=PANEL, width=176)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        tk.Label(rail, text="分 类", bg=PANEL, fg=DIM,
                 font=("Segoe UI", 8)).pack(anchor="w", padx=16, pady=(12, 4))
        self._tiles = {}
        for key, label, field, icon in CATS:
            self._tiles[key] = self._tile(rail, key, label, icon)

        foot = tk.Frame(rail, bg=PANEL)
        foot.pack(side="bottom", fill="x", pady=12, padx=12)
        self.sel_label = tk.Label(foot, text="未选择", bg=PANEL, fg=SUB, font=("Segoe UI", 8),
                                  wraplength=150, justify="left")
        self.sel_label.pack(anchor="w", pady=(0, 6))
        self.apply_btn = tk.Button(foot, text="应用到车手", command=self._apply,
                                   bg=ORANGE, fg="#12161b", activebackground=ORANGE2,
                                   relief="flat", bd=0, font=("Segoe UI", 9, "bold"), pady=6)
        self.apply_btn.pack(fill="x")

        preview = tk.Frame(body, bg=BG)
        preview.pack(side="right", fill="y", padx=(0, 12), pady=(10, 12))
        self._build_preview(preview)

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        bar = tk.Frame(right, bg=BG)
        bar.pack(fill="x", padx=14, pady=(10, 6))
        self.cat_title = tk.Label(bar, text="", bg=BG, fg=FG, font=("Segoe UI", 12, "bold"))
        self.cat_title.pack(side="left")
        self.count_label = tk.Label(bar, text="", bg=BG, fg=DIM, font=("Segoe UI", 8))
        self.count_label.pack(side="left", padx=(10, 14))
        nav = tk.Frame(bar, bg=BG)
        nav.pack(side="left")
        self.prev_btn = tk.Button(nav, text="‹", command=lambda: self._page(-1),
                                  bg=PANEL3, fg=SUB, activebackground=PANEL2,
                                  relief="flat", bd=0, width=2, font=("Segoe UI", 8))
        self.prev_btn.pack(side="left")
        self.page_label = tk.Label(nav, text="", bg=BG, fg=SUB, font=("Segoe UI", 8), width=10)
        self.page_label.pack(side="left", padx=4)
        self.next_btn = tk.Button(nav, text="›", command=lambda: self._page(1),
                                  bg=PANEL3, fg=SUB, activebackground=PANEL2,
                                  relief="flat", bd=0, width=2, font=("Segoe UI", 8))
        self.next_btn.pack(side="left")
        self.only_img_var = tk.IntVar(value=0)
        tk.Checkbutton(bar, text="只看有图", variable=self.only_img_var,
                       command=lambda: self._refresh_grid(),
                       bg=BG, fg=SUB, selectcolor=PANEL3, activebackground=BG,
                       activeforeground=FG, font=("Segoe UI", 8), bd=0,
                       highlightthickness=0).pack(side="right", padx=(8, 0))
        self.q_entry = tk.Entry(bar, width=18, bg=PANEL3, fg=FG, insertbackground=ORANGE2,
                                relief="flat", highlightthickness=1, highlightbackground=LINE,
                                highlightcolor=ORANGE, bd=0, font=("Segoe UI", 9))
        self.q_entry.pack(side="right", padx=6)
        self.q_entry.bind("<KeyRelease>", self._on_query)
        tk.Label(bar, text="搜索", bg=BG, fg=DIM, font=("Segoe UI", 8)).pack(side="right")

        self.hint = tk.Label(right, text="", bg=BG, fg=DIM, font=("Segoe UI", 8), anchor="w")
        self.hint.pack(fill="x", padx=16, pady=(0, 4))

        holder = tk.Frame(right, bg=BG)
        holder.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0)
        vs = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind_all("<MouseWheel>", self._on_wheel, add="+")

    # ---------------- 装配预览 ----------------
    def _build_preview(self, parent):
        box = tk.Frame(parent, bg=PANEL, width=316)
        box.pack(fill="y", expand=True)
        box.pack_propagate(False)
        tk.Label(box, text="装 配 预 览", bg=PANEL, fg=DIM, font=("Segoe UI", 8),
                 anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        self.pv_rider = tk.Label(box, text=self.rider_label, bg=PANEL, fg=FG,
                                 font=("Segoe UI", 10, "bold"), anchor="w",
                                 wraplength=280, justify="left")
        self.pv_rider.pack(fill="x", padx=14, pady=(0, 8))

        self.pv_canvas = tk.Canvas(box, width=288, height=246, bg=TILE,
                                   highlightthickness=0)
        self.pv_canvas.pack(padx=14, pady=(0, 10))
        self._pv_photo = None

        self.pv_name = tk.Label(box, text="未选择", bg=PANEL, fg=FG,
                                font=("Segoe UI", 12, "bold"), anchor="w",
                                wraplength=286, justify="left")
        self.pv_name.pack(fill="x", padx=14)
        self.pv_meta = tk.Label(box, text="", bg=PANEL, fg=DIM, font=("Segoe UI", 8),
                                anchor="w", wraplength=286, justify="left")
        self.pv_meta.pack(fill="x", padx=14, pady=(2, 8))

        tk.Frame(box, bg=LINE, height=1).pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(box, text="车手当前装配", bg=PANEL, fg=DIM, font=("Segoe UI", 8),
                 anchor="w").pack(fill="x", padx=14, pady=(0, 4))
        self._slots = {}
        self._slot_box = tk.Frame(box, bg=PANEL)
        self._slot_box.pack(fill="x", padx=10)
        for key, label, field, icon in CATS:
            row = tk.Frame(self._slot_box, bg=PANEL, height=32)
            row.pack(fill="x", pady=1)
            row.pack_propagate(False)
            mark = tk.Frame(row, bg=PANEL, width=3)
            mark.pack(side="left", fill="y")
            tk.Label(row, text=label, bg=PANEL, fg=SUB, font=("Segoe UI", 8),
                     width=4, anchor="w").pack(side="left", padx=(8, 6))
            val = tk.Label(row, text="—", bg=PANEL, fg=FG, font=("Segoe UI", 8),
                           anchor="w")
            val.pack(side="left", fill="x", expand=True)
            for wg in (row, mark, val):
                wg.bind("<Button-1>", lambda e, k=key: self._select_cat(k))
            self._slots[key] = {"row": row, "mark": mark, "val": val}

        self.pv_status = tk.Label(box, text="", bg=PANEL, fg=GREEN,
                                  font=("Segoe UI", 8), anchor="w", wraplength=286,
                                  justify="left")
        self.pv_status.pack(fill="x", padx=14, pady=(8, 0), side="bottom")

    def _sync_preview(self):
        cat = self.cat
        cur = self.selected_item
        # 预览大图
        self.pv_canvas.delete("all")
        rrect(self.pv_canvas, 1, 1, 287, 245, 8, fill=TILE, outline=LINE)
        ph = None
        if cur and cur.get("img"):
            key = cur["img"]
            ph = self._hero.get(key)
            if ph is None and key in self._hero_pil:
                try:
                    from PIL import ImageTk
                    im = self._hero_pil[key].copy()
                    im.thumbnail((272, 214))
                    ph = ImageTk.PhotoImage(im)
                    self._hero[key] = ph
                except Exception:
                    ph = None
            elif ph is None and key not in self._loading:
                self._loading.add(key)

                def work(k=key, it=cur):
                    im = None
                    try:
                        im = self.db.image_for(it)
                        if im is not None:
                            im = im.convert("RGBA")
                            if k.startswith(("frame_", "wheel_")):
                                im = cut_white(im)
                            im.thumbnail((640, 512))
                    except Exception:
                        im = None
                    self._q.put(("hero:" + k, im))

                threading.Thread(target=work, daemon=True).start()
                self._pump()
            if ph is not None:
                self.pv_canvas.create_image(144, 124, image=ph)
                self._pv_photo = ph
        if ph is None:
            icon = self._icons.get(next((c[3] for c in CATS if c[0] == cat), ""))
            if icon is not None:
                self.pv_canvas.create_image(144, 108, image=icon)
            self.pv_canvas.create_text(144, 196, text="该装备在客户端没有缩略图\n游戏内为 3D 实时渲染",
                                       fill="#7a848f", font=("Segoe UI", 8),
                                       justify="center")
        # 名称
        if cur:
            self.pv_name.configure(text=cur["name"])
            bits = []
            if cur.get("brand") and cur["brand"] not in cur["name"]:
                bits.append(cur["brand"])
            if cur.get("year"):
                bits.append(str(cur["year"]))
            if cur.get("cls"):
                bits.append(str(cur["cls"]).replace("_", " ").title())
            bits.append("ID %s" % cur["id"])
            self.pv_meta.configure(text=" · ".join(bits))
        else:
            self.pv_name.configure(text="%s · 未选择" % next(c[1] for c in CATS if c[0] == cat))
            self.pv_meta.configure(text="ID 0")
        # 装配清单
        for key, label, field, icon in CATS:
            gid = self._current_id(key)
            item = self.db.by_id.get(gid) if gid else None
            d = self._slots[key]
            active = key == cat
            d["row"].configure(bg=PANEL2 if active else PANEL)
            d["mark"].configure(bg=ORANGE if active else PANEL)
            d["val"].configure(bg=PANEL2 if active else PANEL,
                               text=(item["name"] if item else "—"),
                               fg=FG if item else DIM)
        self.pv_rider.configure(text=self.rider_label)

    def _toast(self, text):
        self.pv_status.configure(text=text)

    def _tile(self, parent, key, label, icon):
        f = tk.Frame(parent, bg=PANEL, height=46)
        f.pack(fill="x", padx=8, pady=2)
        f.pack_propagate(False)
        bar = tk.Frame(f, bg=PANEL, width=3)
        bar.pack(side="left", fill="y")
        ic = tk.Label(f, bg=PANEL, width=26, height=26)
        ic.pack(side="left", padx=(10, 8))
        tx = tk.Label(f, text=label, bg=PANEL, fg=SUB, font=("Segoe UI", 10))
        tx.pack(side="left")
        for w in (f, ic, tx, bar):
            w.bind("<Button-1>", lambda e, k=key: self._select_cat(k))
        self._load_cat_icon(ic, icon)
        return {"frame": f, "bar": bar, "icon": ic, "label": tx}

    def _load_cat_icon(self, widget, icon_key):
        ph = self._icons.get(icon_key)
        if ph is not None:
            widget.configure(image=ph)
            return
        self._icon_widgets.setdefault(icon_key, []).append(widget)
        if icon_key in self._loading:
            return
        self._loading.add(icon_key)

        def work():
            try:
                im = self.db.image(icon_key)
                if im is not None:
                    im = im.convert("RGBA")
                    if icon_key.startswith(("frame_", "wheel_", "custom_icon", "zwift")):
                        im = cut_white(im, 236, 14)
                    im.thumbnail((32, 32))
                    self._q.put((icon_key, im))
            except Exception:
                pass
            finally:
                self._q.put((icon_key, None))

        threading.Thread(target=work, daemon=True).start()
        self._pump()

    def _set_icon(self, widget, key, im):
        try:
            from PIL import ImageTk
            ph = ImageTk.PhotoImage(im)
        except Exception:
            return
        self._icons[key] = ph
        try:
            widget.configure(image=ph)
        except Exception:
            pass

    # ---------------- 交互 ----------------
    def _select_cat(self, key):
        self.cat = key
        self.page = 0
        for k, d in self._tiles.items():
            active = k == key
            d["frame"].configure(bg=PANEL2 if active else PANEL)
            d["label"].configure(bg=PANEL2 if active else PANEL,
                                 fg=ORANGE2 if active else SUB)
            d["icon"].configure(bg=PANEL2 if active else PANEL)
            d["bar"].configure(bg=ORANGE if active else PANEL)
            d["frame"].configure(height=46)
        hints = {"frame": "点击卡片选中车架，右下“应用到车手”写入 bike_frame",
                 "wheel": "点击卡片选中轮组，同时写入前轮与后轮",
                 "jersey": "写入 ride_jersey", "helmet": "写入 ride_helmet_type",
                 "glasses": "写入 glasses_type", "shoes": "写入 ride_shoes_type",
                 "socks": "写入 ride_socks_type"}
        self.hint.configure(text=hints.get(key, ""))
        self._refresh_grid()

    def _on_query(self, _e=None):
        self.query = self.q_entry.get().strip().lower()
        self.page = 0
        self._refresh_grid()

    def _on_resize(self, e):
        self.canvas.itemconfigure(self._win, width=e.width)
        per = max(3, (e.width - 16) // (CARD_W + 12))
        if per != getattr(self, "_per", None):
            self._lay_out()

    def _on_wheel(self, e):
        try:
            if not self.winfo_ismapped():
                return
            self.canvas.yview_scroll(int(-e.delta / 60), "units")
        except Exception:
            pass

    def _current_id(self, cat):
        if cat == "wheel":
            return self.rider.get("bike_wheel_front")
        return self.rider.get(next(c[2] for c in CATS if c[0] == cat))

    def _refresh_grid(self):
        label = next(c[1] for c in CATS if c[0] == self.cat)
        self.cat_title.configure(text=label)
        rows = list(self.db.items.get(self.cat, []))
        if self.only_img_var.get():
            rows = [r for r in rows if r.get("img")]
        if self.query:
            rows = [r for r in rows if self.query in r["name"].lower()
                    or self.query in (r.get("brand") or "").lower()]
        self._all_rows = rows
        pages = max(1, (len(rows) + PAGE - 1) // PAGE)
        self.page = max(0, min(self.page, pages - 1))
        self._rows = rows[self.page * PAGE:(self.page + 1) * PAGE]
        self.selected_item = self.db.by_id.get(self._current_id(self.cat) or 0)
        self.count_label.configure(text="%d 件" % len(rows))
        self.page_label.configure(text="%d / %d" % (self.page + 1, pages))
        self.sel_label.configure(text="当前：%s" % self.selected_item["name"]
                                 if self.selected_item else "未选择")
        self._sync_preview()
        self._lay_out()

    def _page(self, delta):
        self.page += delta
        self._refresh_grid()
        self.canvas.yview_moveto(0)

    def _lay_out(self):
        width = self.canvas.winfo_width() or 900
        per = max(3, (width - 20) // (CARD_W + 8))
        old_per = self._per or 0
        self._per = per
        for c in self._cards:
            c.destroy()
        self._cards = []
        for col in range(max(old_per, per) + 2):
            self.inner.grid_columnconfigure(col, weight=0, uniform="")
        for col in range(per):
            self.inner.grid_columnconfigure(col, weight=1, uniform="cell")
        for i, item in enumerate(self._rows):
            r, col = divmod(i, per)
            card = Card(self.inner, item, self._on_card)
            card.grid(row=r, column=col, pady=4)
            card.set_selected(self.selected_item is not None
                              and item["id"] == self.selected_item["id"])
            self._cards.append(card)
        self._photos_async(self._rows, self._cards)

    def _on_card(self, item):
        self.selected_item = item
        for c in self._cards:
            c.set_selected(c.item["id"] == item["id"])
        self.sel_label.configure(text="当前：" + item["name"])
        self._sync_preview()

    def _photos_async(self, rows, cards):
        """后台把缺失的图解码成 PIL 缩略图，经队列交给主线程贴图（不跨线程碰 Tk）。"""
        need = []
        for item in rows:
            key = item.get("img")
            if key and key not in self._pil and key not in self._loading:
                need.append((key, item))
        if need:
            self._loading |= {k for k, _ in need}

            def work():
                for key, item in need:
                    im = None
                    try:
                        im = self.db.image_for(item)
                        if im is not None:
                            im = im.convert("RGBA")
                            if key.startswith(("frame_", "wheel_")):
                                im = cut_white(im)
                            im.thumbnail((IMG, IMG))
                    except Exception:
                        im = None
                    self._q.put((key, im))

            threading.Thread(target=work, daemon=True).start()
        self._pump()

    def _drain(self):
        """主线程：把后台解码好的缩略图搬进缓存。"""
        while True:
            try:
                key, im = self._q.get_nowait()
            except queue.Empty:
                break
            if key.startswith("hero:"):
                k = key[5:]
                self._loading.discard(k)
                if im is not None:
                    self._hero_pil[k] = im
                continue
            self._loading.discard(key)
            if im is not None:
                self._pil[key] = im
                self._last_img = key

    def _pump(self):
        if self._pump_job is not None:
            return
        self._pump_step()

    def _pump_step(self):
        self._pump_job = None
        self._drain()
        from PIL import ImageTk
        cat = self.cat
        icon_key = next((c[3] for c in CATS if c[0] == cat), None)
        # 左侧分类图标
        for k, widgets in list(self._icon_widgets.items()):
            if k in self._pil and k not in self._icons:
                try:
                    self._icons[k] = ImageTk.PhotoImage(self._pil[k])
                except Exception:
                    continue
            ph = self._icons.get(k)
            if ph is not None:
                for wg in widgets:
                    try:
                        if wg.winfo_exists() and not wg.cget("image"):
                            wg.configure(image=ph)
                    except Exception:
                        pass
        icon_ph = self._icons.get(icon_key) if icon_key else None
        pending = False
        for card in self._cards:
            if not card.winfo_exists():
                continue
            key = card.item.get("img")
            if key:
                if card._photo is None and key in self._pil:
                    ph = self._photos.get(key)
                    if ph is None:
                        try:
                            ph = ImageTk.PhotoImage(self._pil[key])
                            self._photos[key] = ph
                        except Exception:
                            continue
                    card.set_photo(ph)
                elif key not in self._pil:
                    pending = True
            elif icon_ph is not None and card._icon is None:
                card.set_icon(icon_ph)
        if pending or self._loading:
            self._pump_job = self.after(120, self._pump_step)
        else:
            self._sync_preview()
            # 全部加载完，再统一补一次重绘，压掉偶发黑卡
            if not getattr(self, "_final_repaint_done", False):
                self._final_repaint_done = True
                self.after(150, self._repaint_all)

    def _repaint_all(self):
        for card in list(getattr(self, "_cards", []) or []):
            try:
                if card.winfo_exists():
                    card._repaint()
            except Exception:
                pass

    def _apply(self):
        if not self.selected_item or not self.on_apply:
            return
        name = self.selected_item["name"]
        self.on_apply(self.cat, self.selected_item)
        if self.cat == "wheel":
            self.rider["bike_wheel_front"] = self.selected_item["id"]
            self.rider["bike_wheel_rear"] = self.selected_item["id"]
        else:
            self.rider[next(c[2] for c in CATS if c[0] == self.cat)] = self.selected_item["id"]
        self.sel_label.configure(text="已应用：" + name)
        self._sync_preview()
        self._toast("已写入车手：%s" % name)

    # ---------------- 客户端档案 profile.bin ----------------
    def _default_profile_dir(self):
        import os
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(root, "storage", "robopacers")

    def _load_profile(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="读取客户端存档 profile.bin",
            initialdir=getattr(self, "profile_dir", self._default_profile_dir()),
            filetypes=[("profile.bin", "*.bin"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            p, gear = profile_io.read_profile(path)
        except Exception as e:
            self._toast("读取失败：%s" % e)
            return
        self.profile_path = path
        # 同步到车手字典（含轮组前后同值）
        for k, v in gear.items():
            if k in profile_io.GEAR_TO_PB:
                self.rider[k] = v
        if "bike_wheel_front" in gear:
            self.rider["bike_wheel_rear"] = gear["bike_wheel_front"]
        name = ("%s %s" % (getattr(p, "first_name", ""), getattr(p, "last_name", ""))).strip()
        tag = name or os.path.basename(os.path.dirname(path))
        self.rider_label = "%s · 客户端档" % tag
        self.pv_rider.configure(text=self.rider_label)
        self._refresh_grid()
        self._sync_preview()
        got = len([1 for k in gear if k in profile_io.GEAR_TO_PB])
        self._toast("已读取 %s · %d 项装备" % (tag, got))

    def _save_profile(self):
        from tkinter import filedialog
        cur = getattr(self, "profile_path", None)
        path = filedialog.asksaveasfilename(
            title="写入客户端存档 profile.bin",
            initialdir=(os.path.dirname(cur) if cur else self._default_profile_dir()),
            initialfile=("profile.bin" if not cur else os.path.basename(cur)),
            defaultextension=".bin",
            filetypes=[("profile.bin", "*.bin"), ("所有文件", "*.*")])
        if not path:
            return
        gear = {}
        for k in profile_io.GEAR_TO_PB:
            v = self.rider.get(k)
            if v:
                gear[k] = v
        if not gear:
            self._toast("当前车手没有可写入的装备")
            return
        try:
            n = profile_io.write_gear(path, gear)
        except Exception as e:
            self._toast("写入失败：%s" % e)
            return
        self.profile_path = path
        self._toast("已写入 %s · %d 项装备 · %d 字节（原档已备份 .bak）" % (
            os.path.basename(path), len(gear), n))

