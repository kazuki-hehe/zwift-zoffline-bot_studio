# -*- coding: utf-8 -*-
"""Zwift 车库风格的装备可视化选择窗口（Toplevel）。

用法（bot_studio）：
    from gear_ui import GarageWindow
    GarageWindow(self, db, rider, on_apply=cb, rider_label="...")

rider 为 bot_teams.txt 里的车手 dict；on_apply(cat, item) 由调用方落盘。
"""
import math
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

import profile_io

try:                      # 3D 预览依赖 numpy；缺了就退回 2D 缩略图
    import zwift_3d as z3d
except Exception:         # pragma: no cover
    z3d = None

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
RING = "#3f6bff"      # 选中轮组时轮圈外侧的高亮描边（Zwift 车库那种蓝圈）
RING_SOFT = "#8fa9ff"
TILE2 = "#dfe3e6"     # 无预览图时的稍暗卡底
LABELBAR = "#171d24"
CAP_FG = "#cfd8e2"     # 卡片底条标题字
CAP_YEAR = "#8c98a6"
CAP_DIM = "#9aa5b1"

# 字体与间距：与 bot_studio 同一套（Bahnschrift 走字形，中文回退雅黑）
FONT_NUM = "Bahnschrift"
FONT_UI = "Microsoft YaHei UI"
S2, S3, S4, S5 = 8, 12, 16, 20
VER = "1.9"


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
PV_W, PV_H = 356, 312            # 3D 预览画布：按 Zwift 车库那种大画幅陈列
PV_BOX_W = 384


def _hex_rgb(s, fallback=(233, 235, 238)):
    """'#rrggbb' → (r, g, b)，供软渲染当底色用。"""
    try:
        s = str(s).strip()
        if s.startswith("#") and len(s) == 7:
            return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))
    except Exception:
        pass
    return fallback


def _is_light():
    return sum(_hex_rgb(PANEL, (17, 22, 29))) > 300


def _pv_bg():
    """预览区底色：亮色用白卡片色，暗色用面板色（原来直接吃 TILE 会在深色下露白框）。"""
    return TILE if _is_light() else PANEL2


def _3d_grad():
    """Zwift 车库/商店的 3D 陈列就是纯白棚拍底，跟主题无关，统一走浅色。"""
    return ((253, 253, 254), (236, 238, 241))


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


def flatten_on(im, color):
    """把带 alpha 的图铺到指定底色上（Tk 的 Canvas 不认 alpha，会画成黑块）。"""
    from PIL import Image
    im = im.convert("RGBA")
    if color.startswith("#"):
        color = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    bg = Image.new("RGB", im.size, color)
    bg.paste(im, (0, 0), im.split()[-1])
    return bg


def has_alpha(im):
    try:
        ex = im.convert("RGBA").getchannel("A").getextrema()
        return ex[0] < 250
    except Exception:
        return False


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
                             fill=CAP_DIM, font=(FONT_UI, 7))
        year = str(self.item.get("year") or "")
        if year:
            self.create_text(CARD_W - 12, 14, text=year, fill=CAP_YEAR,
                             font=(FONT_UI, 7), anchor="e")
        name = self.item.get("name", "")
        if len(name) > 16:
            name = name[:15] + "…"
        self.create_text(CARD_W // 2, CARD_H - 16, text=name, fill=CAP_FG,
                         font=(FONT_UI, 8))
        self._paint_state()

    def _paint_state(self):
        self.delete("state")
        if self.selected:
            rrect(self, 2, 2, CARD_W - 2, CARD_H - 2, 10, fill="", outline=ORANGE,
                  width=2, tags="state")
            self.create_oval(CARD_W - 26, 6, CARD_W - 6, 26, fill=GREEN, outline="", tags="state")
            self.create_text(CARD_W - 16, 16, text="✓", fill="#0b1218",
                             font=(FONT_UI, 10, "bold"), tags="state")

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
        # 3D 实时预览状态
        self._3d_key = None
        self._3d_scene = None
        self._3d_scene_cache = {}
        self._3d_yaw = 0.55
        self._3d_pitch = -0.08
        self._3d_zoom = 1.12
        self._3d_spin = False
        self._3d_swing = False
        self._3d_phase = 0.0
        self._3d_busy = False
        self._3d_photo = None
        self._3d_rings = []
        self._3d_img_size = (PV_W - 8, PV_H - 8)
        self._3d_hq = True
        self._3d_drag = None
        self._3d_job = None
        self._3d_hold = 0
        self._3d_note = ""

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
            if self._3d_job is not None:
                self.after_cancel(self._3d_job)
                self._3d_job = None
        except Exception:
            pass
        self._3d_scene = None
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
        head = tk.Frame(self, bg=BG2, height=60)
        head.pack(side="top", fill="x")
        head.pack_propagate(False)
        left = tk.Frame(head, bg=BG2)
        left.pack(side="left", padx=16, pady=9)
        trow = tk.Frame(left, bg=BG2)
        trow.pack(anchor="w")
        tk.Label(trow, text="GARAGE", bg=BG2, fg=FG,
                 font=(FONT_NUM, 15, "bold")).pack(side="left")
        tk.Label(trow, text="v%s" % VER, bg=BG2, fg=DIM,
                 font=(FONT_NUM, 8)).pack(side="left", padx=(8, 0), pady=(5, 0))
        src = os.path.dirname(self.db.assets_root.rstrip("\\/")) if getattr(self.db, "assets_root", "") else ""
        tk.Label(left, text="装备可视化 · 图形自动取自客户端 %s" % (src or "wad"),
                 bg=BG2, fg=DIM, font=(FONT_UI, 8)).pack(anchor="w")
        tk.Label(head, text=self.rider_label, bg=BG2, fg=SUB,
                 font=(FONT_UI, 9)).pack(side="right", padx=16)
        btnbox = tk.Frame(head, bg=BG2)
        btnbox.pack(side="right", pady=10)
        for txt, cmd in (("读取客户端档", self._load_profile), ("写入客户端档", self._save_profile)):
            tk.Button(btnbox, text=txt, command=cmd, bg=PANEL, fg=SUB,
                      activebackground=PANEL2, activeforeground=FG, relief="flat",
                      bd=0, font=(FONT_UI, 8), padx=10, pady=4, cursor="hand2"
                      ).pack(side="left", padx=(0, 6))

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)

        rail = tk.Frame(body, bg=PANEL, width=176)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        tk.Label(rail, text="分 类", bg=PANEL, fg=DIM,
                 font=(FONT_UI, 8)).pack(anchor="w", padx=16, pady=(12, 4))
        self._tiles = {}
        for key, label, field, icon in CATS:
            self._tiles[key] = self._tile(rail, key, label, icon)

        foot = tk.Frame(rail, bg=PANEL)
        foot.pack(side="bottom", fill="x", pady=12, padx=12)
        self.sel_label = tk.Label(foot, text="未选择", bg=PANEL, fg=SUB, font=(FONT_UI, 8),
                                  wraplength=150, justify="left")
        self.sel_label.pack(anchor="w", pady=(0, 6))
        self.apply_btn = tk.Button(foot, text="应用到车手", command=self._apply,
                                   bg=ORANGE, fg="#ffffff", activebackground=ORANGE2,
                                   relief="flat", bd=0, font=(FONT_UI, 9, "bold"), pady=6)
        self.apply_btn.pack(fill="x")

        preview = tk.Frame(body, bg=BG)
        preview.pack(side="right", fill="y", padx=(0, 12), pady=(10, 12))
        self._build_preview(preview)

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        bar = tk.Frame(right, bg=BG)
        bar.pack(fill="x", padx=14, pady=(10, 6))
        self.cat_title = tk.Label(bar, text="", bg=BG, fg=FG, font=(FONT_UI, 12, "bold"))
        self.cat_title.pack(side="left")
        self.count_label = tk.Label(bar, text="", bg=BG, fg=DIM, font=(FONT_UI, 8))
        self.count_label.pack(side="left", padx=(10, 14))
        nav = tk.Frame(bar, bg=BG)
        nav.pack(side="left")
        self.prev_btn = tk.Button(nav, text="‹", command=lambda: self._page(-1),
                                  bg=PANEL3, fg=SUB, activebackground=PANEL2,
                                  relief="flat", bd=0, width=2, font=(FONT_UI, 8))
        self.prev_btn.pack(side="left")
        self.page_label = tk.Label(nav, text="", bg=BG, fg=SUB, font=(FONT_UI, 8), width=10)
        self.page_label.pack(side="left", padx=4)
        self.next_btn = tk.Button(nav, text="›", command=lambda: self._page(1),
                                  bg=PANEL3, fg=SUB, activebackground=PANEL2,
                                  relief="flat", bd=0, width=2, font=(FONT_UI, 8))
        self.next_btn.pack(side="left")
        self.only_img_var = tk.IntVar(value=0)
        tk.Checkbutton(bar, text="只看有图", variable=self.only_img_var,
                       command=lambda: self._refresh_grid(),
                       bg=BG, fg=SUB, selectcolor=PANEL3, activebackground=BG,
                       activeforeground=FG, font=(FONT_UI, 8), bd=0,
                       highlightthickness=0).pack(side="right", padx=(8, 0))
        self.q_entry = tk.Entry(bar, width=18, bg=PANEL3, fg=FG, insertbackground=ORANGE2,
                                relief="flat", highlightthickness=1, highlightbackground=LINE,
                                highlightcolor=ORANGE, bd=0, font=(FONT_UI, 9))
        self.q_entry.pack(side="right", padx=6)
        self.q_entry.bind("<KeyRelease>", self._on_query)
        tk.Label(bar, text="搜索", bg=BG, fg=DIM, font=(FONT_UI, 8)).pack(side="right")

        self.hint = tk.Label(right, text="", bg=BG, fg=DIM, font=(FONT_UI, 8), anchor="w")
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
        box = tk.Frame(parent, bg=PANEL, width=PV_BOX_W)
        box.pack(fill="y", expand=True)
        box.pack_propagate(False)
        tk.Label(box, text="装 配 预 览", bg=PANEL, fg=DIM, font=(FONT_UI, 8),
                 anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        self.pv_rider = tk.Label(box, text=self.rider_label, bg=PANEL, fg=FG,
                                 font=(FONT_UI, 10, "bold"), anchor="w",
                                 wraplength=PV_BOX_W - 32, justify="left")
        self.pv_rider.pack(fill="x", padx=14, pady=(0, 8))

        self.pv_canvas = tk.Canvas(box, width=PV_W, height=PV_H, bg=_pv_bg(),
                                   highlightthickness=0)
        self.pv_canvas.pack(padx=14, pady=(0, 10))
        self._pv_photo = None
        for seq, fn in (("<Button-1>", self._3d_press),
                        ("<B1-Motion>", self._3d_move),
                        ("<ButtonRelease-1>", self._3d_release)):
            self.pv_canvas.bind(seq, fn)

        self.pv_name = tk.Label(box, text="未选择", bg=PANEL, fg=FG,
                                font=(FONT_UI, 12, "bold"), anchor="w",
                                wraplength=PV_BOX_W - 30, justify="left")
        self.pv_name.pack(fill="x", padx=14)
        self.pv_meta = tk.Label(box, text="", bg=PANEL, fg=DIM, font=(FONT_UI, 8),
                                anchor="w", wraplength=PV_BOX_W - 30, justify="left")
        self.pv_meta.pack(fill="x", padx=14, pady=(2, 8))
        self.pv_meta.pack(fill="x", padx=14, pady=(2, 8))

        tk.Frame(box, bg=LINE, height=1).pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(box, text="车手当前装配", bg=PANEL, fg=DIM, font=(FONT_UI, 8),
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
            tk.Label(row, text=label, bg=PANEL, fg=SUB, font=(FONT_UI, 8),
                     width=4, anchor="w").pack(side="left", padx=(8, 6))
            val = tk.Label(row, text="—", bg=PANEL, fg=FG, font=(FONT_UI, 8),
                           anchor="w")
            val.pack(side="left", fill="x", expand=True)
            for wg in (row, mark, val):
                wg.bind("<Button-1>", lambda e, k=key: self._select_cat(k))
            self._slots[key] = {"row": row, "mark": mark, "val": val}

        self.pv_status = tk.Label(box, text="", bg=PANEL, fg=GREEN,
                                  font=(FONT_UI, 8), anchor="w", wraplength=286,
                                  justify="left")
        self.pv_status.pack(fill="x", padx=14, pady=(8, 0), side="bottom")

    # ---------------- 3D 实时预览 ----------------
    def _item_key(self, cat, item_id=None):
        """车手当前装配里某一类的模型键（frame_xxx / wheel_xxx）。"""
        gid = item_id if item_id is not None else self._current_id(cat)
        if not gid:
            return None
        it = self.db.by_id.get(gid)
        key = (it or {}).get("img") or ""
        return key if key.startswith(cat + "_") else None

    def _3d_model_key(self, cat, cur):
        """整车预览：车架取选中的那台（否则用车手当前车架），轮组同理；车衣出车手。"""
        if z3d is None or cat not in ("frame", "wheel", "jersey"):
            return None
        root = getattr(self.db, "data_root", None)
        if not root or not os.path.isdir(root):
            return None
        if cat == "jersey":
            it = self.db.by_id.get((cur or {}).get("id")) or (cur or {})
            jk = (it.get("img") or it.get("name") or "")
            if not jk:
                jk = self._item_key("jersey", (cur or {}).get("id")) or ""
            if not jk or not z3d.find_jersey(jk, root):
                return None
            return "rider|" + jk
        fk = self._item_key("frame", (cur or {}).get("id") if cat == "frame" else None)
        wk = self._item_key("wheel", (cur or {}).get("id") if cat == "wheel" else None)
        if cat == "wheel" and not fk:
            # 轮组页也照客户端的样：把这台车（车手当前车架）整套摆出来，只换轮子
            fk = self._item_key("frame")
        try:
            if fk and not z3d.has_model("frame", fk, root):
                fk = None
            if wk and not z3d.has_model("wheel", wk, root):
                wk = None
        except Exception:
            return None
        if fk and not wk:
            wk = self._3d_default_wheel(root)
        if not (fk or wk):
            return None
        return "%s|%s" % (fk or "", wk or "")

    def _3d_default_wheel(self, root):
        """车手当前轮组在客户端没网格时的兜底（取第一个能解析出网格的轮组）。"""
        cache = getattr(self, "_3d_defwheel", None)
        if cache is not None:
            return cache or None
        found = ""
        try:
            for it in self.db.by_id.values():
                k = (it or {}).get("img") or ""
                if not k.startswith("wheel_"):
                    continue
                if z3d.has_model("wheel", k, root):
                    found = k
                    break
        except Exception:
            found = ""
        self._3d_defwheel = found
        return found or None

    def _3d_prepare(self):
        key = self._3d_model_key(self.cat, self.selected_item)
        if key is None:
            if self._3d_key is not None or self._3d_scene is not None:
                self._3d_key = None
                self._3d_scene = None
                self._3d_photo = None
                self._3d_note = ""
            return
        if key == self._3d_key and (self._3d_scene or self._3d_note):
            return
        self._3d_key = key
        self._3d_phase = 0.0
        self._3d_yaw = 0.62
        self._3d_pitch = 0.03
        self._3d_zoom = 0.96        # 车上有骑手，比单看车架要再缩一点才不出框
        if key.startswith("rider|"):
            self._3d_yaw = 2.05
            self._3d_pitch = -0.01
            self._3d_zoom = 0.92
        elif key.startswith("|"):
            # 只有轮组、没有车架时，单只轮子要按整幅构图缩下来，不然会被框裁掉
            self._3d_yaw = -0.52     # 这个角度轮圈上的字标才是正的
            self._3d_pitch = -0.02
            self._3d_zoom = 0.60
        self._3d_hq = True
        self._3d_rings = []
        if key in self._3d_scene_cache:
            self._3d_scene = self._3d_scene_cache[key]
            self._3d_note = ""
            self._3d_kick()
            return
        self._3d_scene = None
        self._3d_note = "3D 网格解析中…"
        root = self.db.data_root
        if key.startswith("rider|"):
            jk = key.split("|", 1)[1]

            def work():
                sc = None
                try:
                    sc = z3d.load_rider(jk, root)
                except Exception:
                    sc = None
                self._q.put(("s3d:" + key, sc))

            threading.Thread(target=work, daemon=True).start()
            self._pump()
            return
        fk, wk = (key.split("|", 1) + ["", ""])[:2]
        try:
            jk = self._item_key("jersey") or ""
        except Exception:
            jk = ""

        def work():
            sc = None
            try:
                sc = z3d.load_bike_rider(fk or None, wk or None, jk, root)
            except Exception:
                sc = None
            if sc is None:
                try:
                    sc = z3d.load_bike(fk or None, wk or None, root)
                except Exception:
                    sc = None
            self._q.put(("s3d:" + key, sc))

        threading.Thread(target=work, daemon=True).start()
        self._pump()

    def _3d_kick(self):
        if self._3d_job is None:
            self._3d_job = self.after(40, self._3d_step)

    def _3d_size(self):
        try:
            w = int(self.pv_canvas.cget("width"))
            h = int(self.pv_canvas.cget("height"))
        except Exception:
            w, h = PV_W, PV_H
        return max(w - 8, 64), max(h - 8, 64)

    def _3d_step(self):
        self._3d_job = None
        self._drain()          # 渲染线程的帧靠这里回流（缩略图队列停摆时也照收）
        try:
            alive = self.winfo_exists()
        except Exception:
            alive = False
        if not alive or not self._3d_scene:
            return
        if not self._3d_busy:
            moving = bool(self._3d_drag) or self._3d_spin
            if not (moving or self._3d_hq):
                self._3d_job = self.after(60, self._3d_step)
                return
            self._3d_busy = True
            sc = self._3d_scene
            yaw, pitch, zoom = self._3d_yaw, self._3d_pitch, self._3d_zoom
            W, H = self._3d_size()
            self._3d_img_size = (W, H)
            bg = TILE
            try:
                bg = self.pv_canvas.cget("bg")
            except Exception:
                pass
            bg = _hex_rgb(bg)
            grad = _3d_grad()
            boost = 1.0
            # 交互中（拖拽/自转）走轻量网格 + 低超采样，停手后再补一张高质量静帧
            if moving:
                use = z3d.lite_scene(sc, 4200)
                ss = 1.15
            else:
                use = sc
                ss = 1.5
                self._3d_hq = False
            rings = self.cat == "wheel"

            def work():
                out = (None, [])
                try:
                    got = z3d.render(use, (W, H), yaw=yaw, pitch=pitch,
                                     zoom=zoom, bg=bg, grad=grad, ss=ss,
                                     shadow=True, boost=boost, rings=rings,
                                     reflection=not moving, textured=not moving)
                    img, rgs = got if isinstance(got, tuple) else (got, [])
                    if img is not None and str(self._3d_key).startswith("|"):
                        # 单只轮子的字标只贴了一侧，镜像回来才不会反字（轮子是圆的，翻过来也一样）
                        from PIL import Image as _I
                        img = img.transpose(_I.FLIP_LEFT_RIGHT)
                        rgs = [dict(r, cx=W - r["cx"]) for r in rgs]
                    out = (img, rgs)
                except Exception:
                    out = (None, [])
                self._q.put(("s3di:", out))

            threading.Thread(target=work, daemon=True).start()
            if self._3d_spin:
                self._3d_yaw += 0.028
        self._3d_job = self.after(36, self._3d_step)

    def _3d_press(self, ev):
        self._3d_drag = (ev.x, ev.y, self._3d_yaw, self._3d_pitch)
        self._3d_spin = False
        self._3d_hold = 0

    def _3d_move(self, ev):
        if not self._3d_drag or not self._3d_scene:
            return
        x0, y0, yaw0, pitch0 = self._3d_drag
        self._3d_yaw = yaw0 + (ev.x - x0) * 0.011
        self._3d_pitch = max(-0.55, min(0.55, pitch0 + (ev.y - y0) * 0.005))
        self._3d_hq = True

    def _3d_release(self, _ev=None):
        self._3d_drag = None
        self._3d_hq = True
        # 松手后补一张高质量静帧（和 Zwift 车库一样是静态陈列，不再自动转）
        self.after(60, self._3d_resume)

    def _3d_resume(self):
        if not self._3d_drag and self._3d_scene:
            self._3d_hq = True

    def _pv_geom(self):
        try:
            w = int(self.pv_canvas.cget("width"))
            h = int(self.pv_canvas.cget("height"))
        except Exception:
            w, h = PV_W, PV_H
        return w, h

    def _3d_paint(self):
        """把当前 3D 帧、选中轮圈与角标画到预览区。"""
        cv = self.pv_canvas
        w, h = self._pv_geom()
        cv.delete("all")
        rrect(cv, 1, 1, w - 1, h - 1, 10, fill="#fcfcfd",
              outline="#e3e7ec" if self._3d_scene else LINE)
        if self._3d_photo is not None:
            cv.create_image(w // 2, h // 2 - 4, image=self._3d_photo)
            self._paint_rings()
        self._3d_hud()
        if not self._3d_scene:
            cv.create_text(w // 2, h // 2, text=self._3d_note or "3D 网格解析中…",
                           fill="#8d97a1", font=(FONT_UI, 9),
                           justify="center")

    def _paint_rings(self):
        """选中轮组时：像 Zwift 那样在两只轮子外侧描一圈高亮（纯 UI 叠加，不动模型）。"""
        cv = self.pv_canvas
        if self.cat != "wheel" or not self._3d_rings:
            return
        w, h = self._pv_geom()
        iw, ih = self._3d_img_size
        ix = (w // 2 - 4) - iw / 2.0
        iy = (h // 2 - 4) - ih / 2.0
        for r in self._3d_rings:
            if r.get("rx", 0) < 6 or r.get("ry", 0) < 6:
                continue
            cx, cy = ix + r["cx"], iy + r["cy"]
            rx, ry = r["rx"] + 2, r["ry"] + 2
            cv.create_oval(cx - rx, cy - ry, cx + rx, cy + ry,
                           outline=RING, width=2, tags="ring")
            cv.create_oval(cx - rx + 4, cy - ry + 4, cx + rx - 4, cy + ry - 4,
                           outline=RING_SOFT, width=1, tags="ring")

    def _3d_hud(self):
        """3D 角标与操作提示：Zwift 那种白棚里的浅灰标签。"""
        cv = self.pv_canvas
        w, h = self._pv_geom()
        cv.delete("hud")
        rrect(cv, 12, 12, 46, 31, 9, fill="#ffffff", outline="#dfe3e8", tags="hud")
        cv.create_text(29, 21.5, text="3D", fill="#7c848e",
                       font=(FONT_NUM, 8), tags="hud")
        cv.create_text(w - 14, h - 12, text="拖动旋转", anchor="e",
                       fill="#98a1ab", font=(FONT_UI, 8), tags="hud")

    def _sync_preview(self):
        cat = self.cat
        cur = self.selected_item
        # 有客户端网格的装备直接走 3D 实时渲染
        self._3d_prepare()
        if self._3d_key is not None:
            self._3d_paint()
            self._pv_fill_text()
            return
        # 预览大图
        w, h = self._pv_geom()
        self.pv_canvas.delete("all")
        rrect(self.pv_canvas, 1, 1, w - 1, h - 1, 10, fill=_pv_bg(), outline=LINE)
        ph = None
        if cur and cur.get("img"):
            key = cur["img"]
            ph = self._hero.get(key)
            if ph is None and key in self._hero_pil:
                try:
                    from PIL import ImageTk
                    im = self._hero_pil[key].copy()
                    im.thumbnail((int(w * 0.90), int(h * 0.80)))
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
                self.pv_canvas.create_image(w // 2, h // 2 - 4, image=ph)
                self._pv_photo = ph
        if ph is None:
            icon = self._icons.get(next((c[3] for c in CATS if c[0] == cat), ""))
            if icon is not None:
                self.pv_canvas.create_image(w // 2, h // 2 - 18, image=icon)
            self.pv_canvas.create_text(w // 2, h // 2 + 46,
                                       text="该装备在客户端没有缩略图\n游戏内为 3D 实时渲染",
                                       fill="#7a848f", font=(FONT_UI, 8),
                                       justify="center")
        # 名称
        self._pv_fill_text()

    def _pv_fill_text(self):
        cat = self.cat
        cur = self.selected_item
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
        tx = tk.Label(f, text=label, bg=PANEL, fg=SUB, font=(FONT_UI, 10))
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
                            if not bool((getattr(im, "info", None) or {}).get("z3d")):
                                # 客户端图标多是白底或透明底：抠白后铺到卡片底色，
                                # Tk 不认 alpha，直接画会变黑块；留白底又会露出一块白框。
                                im = cut_white(im, 246, 10)
                                im = flatten_on(im, TILE)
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
            if key.startswith("s3d:"):
                k = key[4:]
                self._3d_scene_cache[k] = im
                if k == self._3d_key:
                    self._3d_scene = im
                    self._3d_photo = None
                    self._3d_note = "" if im else "该装备没有可用网格"
                    if im:
                        self._3d_kick()
                    else:
                        self._3d_paint()
                continue
            if key == "s3di:":
                self._3d_busy = False
                im, rgs = (im if isinstance(im, tuple) else (im, []))
                self._3d_rings = rgs or []
                if im is not None:
                    try:
                        from PIL import ImageTk
                        self._3d_photo = ImageTk.PhotoImage(im)
                        if self.pv_canvas.winfo_exists():
                            self._3d_paint()
                    except Exception:
                        pass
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
        if pending or self._loading or (self._3d_note == "3D 网格解析中…" and not self._3d_scene):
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







