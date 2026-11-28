#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BotStudio —— Zoffline 机器人可视化编辑器（Zwift 风格）

数据格式说明
------------
storage/bots/ghosts/<world>/<route>/<date>.bin 实际是 udp_node_msgs.Ghost：
    1: player_id   (varint)
    2: states      (repeated PlayerState: worldTime / roadTime / speed / power / ...)
编辑时只改动 speed(6) / power(12) / climbing(15) / time(16) 四个字段，
其余字段（player_id、worldTime、roadPosition、x/y/z 等）原样保留并写回，
保证机器人轨迹不被破坏。

功能
----
  · 826 个机器人列表：点数/时长/均功率/峰值/均速/爬升/断档
  · Zwift 风格曲线：功率区 + 海拔剖面 + 速度线，框选区间
  · 单机器人编辑：功率缩放/目标均值/平滑/限幅、显示速度、采样密度（真实移动速度）
  · 批量处理：条件筛选 + 批量功率/平滑/限幅/抽稀/回收
  · 车手名单 bot.txt：全字段可视化编辑（表格内联编辑 + 右侧详情卡）
  · enable_bots.txt 倍数、体检工具、备份

仅标准库（tkinter + 纯 Python protobuf 编解码），无需 pip 安装。
"""

import os
import sys
import json
import csv
import math
import shutil
import zipfile
import datetime
import argparse
import traceback
import threading

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import tkinter.font as tkfont

APP_VERSION = "1.9"
APP_TITLE = "BOT STUDIO · 浅墨殇影 · Zoffline 机器人编辑器 %s" % APP_VERSION

# --------------------------------------------------------------- 配色 ----
# 默认值 = 深色 ink 阶（与 studio_theme.DARK 一致，启动时按主题覆盖）
BG = "#07080d"
BG2 = "#0b0d14"
PANEL = "#11141c"
PANEL2 = "#161a24"
PANEL3 = "#1a1e28"
LINE = "#232838"
FG = "#eef0f5"
SUB = "#a3a9b8"
DIM = "#7a8296"
ORANGE = "#fc4c02"
ORANGE2 = "#ff7a3d"
CYAN = "#68a8e0"
BLUE = "#68a8e0"
GREEN = "#4cc38a"
YELLOW = "#e0b341"
RED = "#e5484d"

# 4px 网格（布局只用这些步长，凑不齐时用 2px 微调）
S1, S2, S3, S4, S5, S6, S8 = 4, 8, 12, 16, 20, 24, 32

# 控件高度：紧凑 24 / 常规 28 / 主操作 32
H_SM, H_MD, H_LG = 24, 28, 32

# Zwift 功率区间配色（Z1 灰 → Z6 红），图例里的功率标用它
ZWIFT_POWER_ZONES = ("#9aa2a9", "#3b8fd8", "#43b649", "#f2c200",
                     "#f28c00", "#e5322d")

# 署名徽章（参考图：浅桃底 + 橙色粗字），两种主题都保持这个样子
SIG_BG = "#ffe9df"
SIG_LINE = "#f7c9b4"
SIG_FG = "#f4510a"

# 曲线画布（跟随主题）
CHART_BG = "#0b0d14"
CHART_GRID = "#1b1f2a"

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(os.environ.get("LOCALAPPDATA", SCRIPT_DIR), "BotStudio")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

import studio_theme  # noqa: E402  （同目录模块）


def apply_palette(pal):
    """把主题色写成本模块的全局变量（+衍生的 BGO），车库模块同步一份。"""
    g = globals()
    for k, v in pal.items():
        if k in g:
            g[k] = v
    g["BGO"] = blend(g["ORANGE"], g["BG"], 0.82)
    try:
        import gear_ui
        gear_ui.apply_palette(pal)
    except Exception:
        pass


THEME_MODE = os.environ.get("BS_THEME", "")


def current_palette():
    mode = THEME_MODE or config_read().get("theme") or "system"
    pal, real = studio_theme.palette_for(mode)
    return pal, mode, real


def config_read():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def config_write(**kv):
    d = config_read()
    d.update(kv)
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


FLAG_DIR = os.path.join(SCRIPT_DIR, "flags")
FLAG_W, FLAG_H = 42, 21


# ------------------------------------------------------- 国家码查找表 ----
COUNTRY_TXT = """
004|AF|Afghanistan
008|AL|Albania
012|DZ|Algeria
020|AD|Andorra
024|AO|Angola
031|AZ|Azerbaijan
032|AR|Argentina
036|AU|Australia
040|AT|Austria
044|BS|Bahamas
051|AM|Armenia
052|BB|Barbados
056|BE|Belgium
060|BM|Bermuda
068|BO|Bolivia
070|BA|Bosnia and Herzegovina
076|BR|Brazil
100|BG|Bulgaria
112|BY|Belarus
120|CM|Cameroon
124|CA|Canada
136|KY|Cayman Islands
152|CL|Chile
156|CN|China
158|TW|Taiwan
170|CO|Colombia
188|CR|Costa Rica
191|HR|Croatia
196|CY|Cyprus
203|CZ|Czechia
208|DK|Denmark
214|DO|Dominican Republic
218|EC|Ecuador
222|SV|El Salvador
231|ET|Ethiopia
232|ER|Eritrea
233|EE|Estonia
246|FI|Finland
250|FR|France
268|GE|Georgia
276|DE|Germany
288|GH|Ghana
300|GR|Greece
320|GT|Guatemala
328|GY|Guyana
340|HN|Honduras
344|HK|Hong Kong
348|HU|Hungary
352|IS|Iceland
356|IN|India
360|ID|Indonesia
364|IR|Iran
372|IE|Ireland
376|IL|Israel
380|IT|Italy
384|CI|Ivory Coast
388|JM|Jamaica
392|JP|Japan
398|KZ|Kazakhstan
404|KE|Kenya
410|KR|South Korea
428|LV|Latvia
438|LI|Liechtenstein
440|LT|Lithuania
442|LU|Luxembourg
470|MT|Malta
484|MX|Mexico
492|MC|Monaco
498|MD|Moldova
499|ME|Montenegro
504|MA|Morocco
516|NA|Namibia
524|NP|Nepal
528|NL|Netherlands
554|NZ|New Zealand
578|NO|Norway
591|PA|Panama
600|PY|Paraguay
604|PE|Peru
608|PH|Philippines
616|PL|Poland
620|PT|Portugal
630|PR|Puerto Rico
642|RO|Romania
643|RU|Russia
646|RW|Rwanda
688|RS|Serbia
702|SG|Singapore
703|SK|Slovakia
704|VN|Vietnam
705|SI|Slovenia
710|ZA|South Africa
724|ES|Spain
740|SR|Suriname
752|SE|Sweden
756|CH|Switzerland
764|TH|Thailand
780|TT|Trinidad and Tobago
784|AE|United Arab Emirates
788|TN|Tunisia
792|TR|Turkey
804|UA|Ukraine
807|MK|North Macedonia
818|EG|Egypt
826|GB|United Kingdom
840|US|United States
854|BF|Burkina Faso
858|UY|Uruguay
860|UZ|Uzbekistan
862|VE|Venezuela
887|YE|Yemen
894|ZM|Zambia
"""

COUNTRY = {}
ISO2_TO_CODE = {}
for _line in COUNTRY_TXT.strip().splitlines():
    _c, _iso, _name = _line.split("|")
    COUNTRY[int(_c)] = (_iso, _name)
    ISO2_TO_CODE[_iso.lower()] = int(_c)
    ISO2_TO_CODE[_name.lower()] = int(_c)


def country_info(code):
    try:
        code = int(code)
    except Exception:
        return ("??", "未知")
    return COUNTRY.get(code, ("??", "国家 %d" % code))


# --------------------------------------------------------- 国旗图片 ----
FLAG_ZWIFT_DIR = os.path.join(SCRIPT_DIR, "flags_zwift")
FLAG_CLIENT_WAD = r"D:\Zwift\assets\UI\flags\flags.wad"


def flag_path(iso):
    p = os.path.join(FLAG_ZWIFT_DIR, "%s.png" % str(iso).lower())
    if os.path.exists(p):
        return p
    return os.path.join(FLAG_DIR, "%s.png" % str(iso).lower())


def has_flag(iso):
    return bool(iso) and iso != "??" and os.path.exists(flag_path(iso))


def extract_client_flags(log=None):
    """从客户端 UI/flags/flags.wad 直接导出国旗 PNG（离线，无需联网）。"""
    try:
        import zwift_assets as _za
        cnt = _za.export_flags(FLAG_ZWIFT_DIR, size=(64, 32))
        if log and cnt:
            log("已从客户端 flags.wad 导出 %d 面国旗" % cnt)
        return cnt
    except Exception as ex:
        if log:
            log("客户端国旗导出失败：%s" % ex)
        return 0


def download_flag(iso, size="w40", timeout=8):
    """从 flagcdn 拉一面 PNG 存到本地 flags/，离线时也能用。"""
    import urllib.request
    url = "https://flagcdn.com/%s/%s.png" % (size, str(iso).lower())
    req = urllib.request.Request(url, headers={"User-Agent": "BotStudio/1.0"})
    data = urllib.request.urlopen(req, timeout=timeout).read()
    if len(data) < 60:
        raise ValueError("国旗数据过短：%s" % iso)
    os.makedirs(FLAG_DIR, exist_ok=True)
    tmp = flag_path(iso) + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, flag_path(iso))
    return flag_path(iso)


def resolve_country(text):
    """接受 705 / SI / SLOVENIA / Slovenia 等写法。"""
    t = str(text).strip()
    if not t:
        return None
    if t.isdigit():
        return int(t)
    key = t.lower()
    if key in ISO2_TO_CODE:
        return ISO2_TO_CODE[key]
    for code, (iso, name) in COUNTRY.items():
        if key == iso.lower() or key in name.lower():
            return code
    return None


# ==================================================== protobuf 编解码 ====
def _read_varint(buf, i):
    result = 0
    shift = 0
    while True:
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, i
        shift += 7
        if shift > 70:
            raise ValueError("varint too long")


def _signed(v):
    """仅用于已知的 int32 字段（power/climbing/time）。"""
    if v >= 1 << 63:
        return v - (1 << 64)
    if v >= 1 << 31:
        v &= 0xFFFFFFFF
        if v >= 1 << 31:
            v -= 1 << 32
    return v


def _write_varint(v):
    if v < 0:
        v += 1 << 64
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def parse_fields(buf):
    """通用解析：返回 [(field, wire, value)]，varint 存 int，其余存 bytes。"""
    fields = []
    i = 0
    n = len(buf)
    while i < n:
        tag, i = _read_varint(buf, i)
        f, w = tag >> 3, tag & 7
        if w == 0:
            v, i = _read_varint(buf, i)
            fields.append((f, 0, v))
        elif w == 2:
            ln, i = _read_varint(buf, i)
            fields.append((f, 2, buf[i:i + ln]))
            i += ln
        elif w == 5:
            fields.append((f, 5, buf[i:i + 4]))
            i += 4
        elif w == 1:
            fields.append((f, 1, buf[i:i + 8]))
            i += 8
        else:
            raise ValueError("unsupported wire type %d" % w)
    return fields


def build_fields(fields):
    out = bytearray()
    for f, w, v in fields:
        out += _write_varint((f << 3) | w)
        if w == 0:
            out += _write_varint(int(v))
        elif w == 2:
            out += _write_varint(len(v))
            out += v
        else:
            out += v
    return bytes(out)


# PlayerState 字段号（Ghost 与 bot.proto 一致的部分）
F = {"worldTime": 2, "roadTime": 4, "speed": 6, "roadPosition": 8,
     "power": 12, "climbing": 15, "time": 16}


class GState:
    """保留原始字段顺序的 PlayerState；只改 4 个可编辑字段。"""
    __slots__ = ("fields",)
    SIGNED = ("power", "climbing", "time")

    def __init__(self, fields=None):
        self.fields = fields if fields is not None else []

    def copy(self):
        return GState([tuple(t) for t in self.fields])

    def _idx(self, fnum):
        for i, (f, w, _v) in enumerate(self.fields):
            if f == fnum and w == 0:
                return i
        return None

    def get(self, key, default=None):
        i = self._idx(F[key])
        if i is None:
            return default
        v = self.fields[i][2]
        return _signed(v) if key in self.SIGNED else v

    def set(self, key, value):
        fnum = F[key]
        i = self._idx(fnum)
        value = int(round(value))
        if i is not None:
            self.fields[i] = (fnum, 0, value)
        else:
            self.fields.append((fnum, 0, value))

    def __getitem__(self, key):
        v = self.get(key)
        return 0 if v is None else v

    def __setitem__(self, key, value):
        self.set(key, value)


def parse_ghost(data):
    """返回 (outer_fields, states)。outer_fields 原样保存用于无损写回。"""
    outer = parse_fields(data)
    states = [GState(parse_fields(v)) for (f, w, v) in outer if f == 2 and w == 2]
    return outer, states


def build_ghost(outer, states):
    out = bytearray()
    si = 0
    for f, w, v in outer:
        out += _write_varint((f << 3) | w)
        if f == 2 and w == 2:
            if si >= len(states):
                continue
            body = build_fields(states[si].fields)
            si += 1
            out += _write_varint(len(body))
            out += body
        elif w == 0:
            out += _write_varint(int(v))
        elif w == 2:
            out += _write_varint(len(v))
            out += v
        else:
            out += v
    return bytes(out)


# ==================================================== 数据模型 ==========
def elapsed_times(states):
    """返回 (秒序列, 采样间隔秒)。优先 worldTime，其次 time，最后按 3 秒/点。"""
    if not states:
        return [], 3.0
    wt0 = states[0].get("worldTime")
    wt1 = states[-1].get("worldTime")
    if wt0 and wt1 and wt1 > wt0:
        times = [((s.get("worldTime") or wt0) - wt0) / 1000.0 for s in states]
        deltas = [times[i + 1] - times[i] for i in range(len(times) - 1)]
        deltas = [d for d in deltas if d > 0]
        step = sorted(deltas)[len(deltas) // 2] if deltas else 3.0
        return times, step
    t1 = states[-1].get("time")
    if t1:
        return [float(s.get("time") or 0) for s in states], 1.0
    return [i * 3.0 for i in range(len(states))], 3.0


def stats_from_arrays(wts, pws, sps, climb):
    n = len(wts)
    if not n:
        return {"n": 0, "dur": 0.0, "avg_p": 0.0, "max_p": 0, "avg_kmh": 0.0,
                "climb": 0, "gaps": 0, "step": 3.0}
    wt0, wt1 = wts[0], wts[-1]
    if wt0 and wt1 and wt1 > wt0:
        times = [((w or wt0) - wt0) / 1000.0 for w in wts]
        deltas = [times[i + 1] - times[i] for i in range(n - 1)]
        deltas = [d for d in deltas if d > 0]
        step = sorted(deltas)[len(deltas) // 2] if deltas else 3.0
    else:
        times = [i * 3.0 for i in range(n)]
        step = 3.0
    gaps = sum(1 for i in range(1, n) if times[i] - times[i - 1] > 4.2)
    return {
        "n": n,
        "dur": times[-1],
        "avg_p": sum(pws) / float(n),
        "max_p": max(pws),
        "avg_kmh": (sum(sps) / float(n)) / 1_000_000.0,
        "climb": climb,
        "gaps": gaps,
        "step": step,
    }


def compute_stats(states):
    if not states:
        return stats_from_arrays([], [], [], 0)
    return stats_from_arrays([s.get("worldTime", 0) for s in states],
                             [s["power"] for s in states],
                             [s["speed"] for s in states],
                             states[-1]["climbing"])


def _scan_state(buf):
    """快扫：只取 worldTime / speed / power / climbing。"""
    wt = spd = pw = 0
    cl = 0
    i = 0
    n = len(buf)
    while i < n:
        tag, i = _read_varint(buf, i)
        f, w = tag >> 3, tag & 7
        if w == 0:
            v, i = _read_varint(buf, i)
            if f == 2:
                wt = v
            elif f == 6:
                spd = v
            elif f == 12:
                pw = _signed(v)
            elif f == 15:
                cl = _signed(v)
        elif w == 2:
            ln, i = _read_varint(buf, i)
            i += ln
        elif w == 5:
            i += 4
        elif w == 1:
            i += 8
        else:
            raise ValueError("wire")
    return wt, spd, pw, cl


def scan_file_stats(path):
    """不完整解析，只为列表统计——启动扫描快 5 倍以上。"""
    with open(path, "rb") as f:
        data = f.read()
    i = 0
    n = len(data)
    wts = []
    pws = []
    sps = []
    climb = 0
    while i < n:
        tag, i = _read_varint(data, i)
        fld, wire = tag >> 3, tag & 7
        if wire == 0:
            _, i = _read_varint(data, i)
        elif wire == 2:
            ln, i = _read_varint(data, i)
            if fld == 2:
                wt, spd, pw, cl = _scan_state(data[i:i + ln])
                wts.append(wt)
                sps.append(spd)
                pws.append(pw)
                climb = cl
            i += ln
        elif wire == 5:
            i += 4
        elif wire == 1:
            i += 8
        else:
            raise ValueError("wire")
    return stats_from_arrays(wts, pws, sps, climb)


def fmt_dur(sec):
    sec = int(round(sec))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    if h:
        return "%d:%02d:%02d" % (h, m, s)
    return "%d:%02d" % (m, s)


def short_label(b):
    """列表里紧凑显示：世界号 · 日期 时间（路线是长哈希，放详情里看）。"""
    name = b.name
    if name.endswith(".bin"):
        name = name[:-4]
    parts = name.split("-")
    stamp = name
    if len(parts) == 6:  # 2020-07-29-19-21-29
        stamp = "%s-%s-%s %s:%s" % (parts[0], parts[1], parts[2], parts[3], parts[4])
    return "%s · %s" % (b.world or "-", stamp)


class Bot:
    def __init__(self, path, world, route):
        self.path = path
        self.world = world
        self.route = route
        self.name = os.path.basename(path)
        self.outer = None
        self.states = None
        self.original = None
        self.times = None
        self.stats = None
        self.dirty = False

    def load(self):
        if self.states is not None:
            return self.states
        with open(self.path, "rb") as f:
            data = f.read()
        self.outer, self.states = parse_ghost(data)
        self.original = [s.copy() for s in self.states]
        self.times, _step = elapsed_times(self.states)
        self.stats = compute_stats(self.states)
        return self.states

    def reload_stats(self):
        self.times, _step = elapsed_times(self.states or [])
        self.stats = compute_stats(self.states or [])

    def undo(self):
        self.states = [s.copy() for s in self.original]
        self.reload_stats()
        self.dirty = False


# ==================================================== 存储定位 ==========
def find_storage(cli=None):
    cands = []
    if cli:
        cands.append(cli)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            p = json.load(f).get("storage")
        if p:
            cands.append(p)
    except Exception:
        pass
    home = os.path.expanduser("~")
    cands += [
        os.path.join(SCRIPT_DIR, "storage"),
        os.path.join(os.path.dirname(SCRIPT_DIR), "storage"),
        r"E:\Github\zwift-offline-bots\storage",
        os.path.join(home, "Downloads", "zoffline-bots-main", "storage"),
        os.path.join(home, "Downloads", "zoffline", "storage"),
        r"D:\Zwift\storage",
    ]
    for c in cands:
        if c and os.path.isdir(os.path.join(c, "bots", "ghosts")):
            return norm_storage(c)
    for c in cands:
        if c and os.path.isdir(c):
            return norm_storage(c)
    return ""


def norm_storage(p):
    p = os.path.normpath(p)
    base = os.path.basename(p)
    if base == "ghosts" and os.path.basename(os.path.dirname(p)) == "bots":
        return os.path.dirname(os.path.dirname(p))
    if base == "bots":
        return os.path.dirname(p)
    return p


def save_config(storage):
    config_write(storage=storage)


CACHE_PATH = os.path.join(CONFIG_DIR, "stats_cache.json")


def load_stats_cache():
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_stats_cache(cache):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f)
    except Exception:
        pass


def scan_bots(storage, progress=None, cache=None):
    root = os.path.join(storage, "bots", "ghosts")
    if not os.path.isdir(root):
        return []
    entries = []
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if fn.lower().endswith(".bin"):
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, root).split(os.sep)
                entries.append((full, rel[0] if len(rel) > 1 else "",
                                rel[1] if len(rel) > 2 else ""))

    bots = []
    todo = []
    for full, world, route in entries:
        b = Bot(full, world, route)
        rec = (cache or {}).get(full)
        try:
            st = os.stat(full)
        except Exception:
            continue
        if rec and rec.get("mtime") == st.st_mtime and rec.get("size") == st.st_size:
            b.stats = rec["stats"]
            bots.append(b)
        else:
            todo.append(b)

    def apply(b, stats):
        b.stats = stats
        bots.append(b)
        if cache is not None:
            try:
                st = os.stat(b.path)
                cache[b.path] = {"mtime": st.st_mtime, "size": st.st_size, "stats": stats}
            except Exception:
                pass
        if progress:
            progress(b)

    workers = min(8, os.cpu_count() or 4)
    if todo and len(todo) >= 40 and workers > 1:
        try:
            from concurrent.futures import ProcessPoolExecutor, as_completed
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(scan_file_stats, b.path): b for b in todo}
                for fut in as_completed(futs):
                    b = futs[fut]
                    try:
                        apply(b, fut.result())
                    except Exception:
                        pass
        except Exception:
            todo = [b for b in todo if b.stats is None]
            for b in todo:
                try:
                    apply(b, scan_file_stats(b.path))
                except Exception:
                    pass
    else:
        for b in todo:
            try:
                apply(b, scan_file_stats(b.path))
            except Exception:
                pass
    return bots


# ==================================================== 绘图工具 ==========
def blend(c1, c2, t):
    t = max(0.0, min(1.0, t))
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def round_pts(w, h, r, n=6, dy=0.0):
    r = max(1.0, min(r, w / 2.0, h / 2.0))
    pts = []
    for cx, cy, a0 in ((w - r, r, -90), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180)):
        for k in range(n + 1):
            a = math.radians(a0 + 90.0 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a) + dy))
    return pts


def _rgb(s):
    s = str(s).lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def _lum(s):
    try:
        r, g, b = _rgb(s)
        return 0.299 * r + 0.587 * g + 0.114 * b
    except Exception:
        return 255


def _mix(a, b, t):
    """两色按 t(0→a, 1→b) 混合，返回 #rrggbb。"""
    try:
        ra, ga, ba = _rgb(a)
        rb, gb, bb = _rgb(b)
        return "#%02x%02x%02x" % (int(ra * (1 - t) + rb * t),
                                  int(ga * (1 - t) + gb * t),
                                  int(ba * (1 - t) + bb * t))
    except Exception:
        return a


def vsep(master, color=None):
    """1px 竖向分隔线，用来给同排按钮分组。"""
    return tk.Frame(master, width=1, bg=color or LINE)


class RoundButton(tk.Canvas):

    def __init__(self, master, text, command=None, width=None, height=28,
                 fill=None, fg=None, font=None, radius=8, padx=14,
                 accent=False, tip=None, kind=None):
        try:
            bg = master.cget("background")
        except Exception:
            bg = PANEL
        super().__init__(master, bg=bg, highlightthickness=0, bd=0,
                         height=height, width=width or 20)
        kind = kind or ("primary" if accent else "secondary")
        if fill is not None and not accent:
            kind = "secondary"
        self._kind = kind
        self._fill = fill
        self._font = font or ("Microsoft YaHei", 9)
        self._cmd = command
        self._radius = radius
        self._text = text
        self._tip = tip
        self._apply(kind)
        f = tkfont.Font(family=self._font[0], size=self._font[1],
                        weight=self._font[2] if len(self._font) > 2 else "normal")
        w = width or (f.measure(text) + padx * 2)
        self._bw = max(24, w)
        self._bh = int(height)
        self.configure(width=self._bw, height=self._bh)
        self._draw(self._base)
        self.bind("<Enter>", lambda e: self._draw(self._hover))
        self.bind("<Leave>", lambda e: self._draw(self._base))
        self.bind("<Button-1>", self._click)
        self.configure(cursor="hand2")

    def _apply(self, kind):
        bg = self.cget("background")
        if kind == "primary":
            self._base = ORANGE
            self._fg = "#ffffff"
            self._hover = blend(ORANGE, "#ffffff", 0.13)
        elif kind == "ghost":
            self._base = bg
            self._fg = SUB
            self._hover = PANEL2
        elif kind == "danger":
            self._base = bg
            self._fg = RED
            self._hover = blend(bg, RED, 0.12)
        elif kind == "selected":
            self._base = PANEL3
            self._fg = ORANGE2
            self._hover = PANEL3
        else:
            base = PANEL3 if self._fill is None else self._fill
            self._base = base
            self._fg = FG
            self._hover = blend(base, "#ffffff" if _lum(base) < 110 else "#000000", 0.10)

    def set_kind(self, kind):
        if kind == self._kind:
            return
        self._kind = kind
        self._apply(kind)
        self._draw(self._base)

    def _draw(self, color):
        self.delete("all")
        self.create_polygon(round_pts(self._bw, self._bh, self._radius),
                            fill=color, outline="")
        self.create_text(self._bw / 2.0, self._bh / 2.0,
                         text=self._text, fill=self._fg, font=self._font)

    def _click(self, _e):
        if self._cmd:
            self._cmd()

    def set_text(self, text):
        self._text = text
        self._draw(self._base)


class PillSelect(RoundButton):
    """胶囊下拉：外观与 RoundButton 一致，点开时弹 tk.Menu。"""

    def __init__(self, master, var, values=("全部",), width=96, height=H_SM,
                 on_change=None, font=None, radius=8):
        self._var = var
        self._values = list(values)
        self._on_change = on_change
        self._menu_font = font or ("Microsoft YaHei", 9)
        super().__init__(master, self._label(var.get()), None, width=width,
                         height=height, font=font, radius=radius, kind="secondary")
        self._cmd = self._popup
        self._menu = tk.Menu(self, tearoff=0, bg=PANEL2, fg=FG, bd=0, relief="flat",
                             activebackground=ORANGE, activeforeground="#ffffff",
                             font=self._menu_font)

    @staticmethod
    def _label(v):
        return "%s   ▾" % v

    def _popup(self):
        self._menu.delete(0, "end")
        for v in self._values:
            self._menu.add_command(label="  %s  " % v,
                                   command=lambda v=v: self._pick(v))
        try:
            self._menu.tk_popup(self.winfo_rootx(),
                                self.winfo_rooty() + self._bh - 2)
        finally:
            self._menu.grab_release()

    def _pick(self, v):
        self._var.set(v)
        self.set_text(self._label(v))
        if self._on_change:
            self._on_change(v)

    def set_values(self, values):
        self._values = list(values)

    def config(self, **kw):
        if "values" in kw:
            self.set_values(kw.pop("values"))
        if kw:
            tk.Canvas.config(self, **kw)


def draw_gradient(canvas, w, h, c1, c2, horizontal=False):
    steps = int(w if horizontal else h)
    for i in range(steps):
        color = blend(c1, c2, i / float(max(1, steps - 1)))
        if horizontal:
            canvas.create_line(i, 0, i, h, fill=color)
        else:
            canvas.create_line(0, i, w, i, fill=color)


# ==================================================== 曲线图 ============
class BotChart(tk.Canvas):
    PAD_L, PAD_R, PAD_T, PAD_B = 54, 58, 26, 26

    def __init__(self, master, app):
        super().__init__(master, bg=CHART_BG, highlightthickness=0)
        self.app = app
        self.bot = None
        self.sel = None
        self.hover_i = None
        self._press_t = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", lambda e: self.clear_selection())

    # 坐标 ---------------------------------------------------------------
    def _plot(self):
        w, h = self.winfo_width(), self.winfo_height()
        x0, y0 = self.PAD_L, self.PAD_T
        x1, y1 = w - self.PAD_R, h - self.PAD_B
        if x1 - x0 < 60 or y1 - y0 < 60:
            return None
        # 上部 72% 功率/速度，下部海拔剖面
        ye = y0 + (y1 - y0) * 0.72
        return x0, y0, x1, y1, ye

    def _maxes(self):
        st = self.bot.states
        pmax = max(s["power"] for s in st) or 1
        smax = max(s["speed"] / 1e6 for s in st) or 1
        cmin = min(s["climbing"] for s in st)
        cmax = max(s["climbing"] for s in st)
        if cmax - cmin < 10:
            cmax = cmin + 10
        return pmax, smax, cmin, cmax

    def set_bot(self, bot):
        self.bot = bot
        self.sel = None
        self.hover_i = None
        self.redraw()

    def redraw(self):
        self.delete("all")
        plot = self._plot()
        if plot is None:
            return
        x0, y0, x1, y1, ye = plot
        if not self.bot or not self.bot.states:
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            App._zone_strip(self, cx - 46, cy - 44, 92, 4)
            self.create_text(cx, cy - 18, text="在这一侧选一个机器人",
                             fill=FG, font=self.app.f_ui(12, True))
            self.create_text(cx, cy + 6, text="左侧列表按「世界号 · 记录时间」排序，点任意一行即可看曲线",
                             fill=DIM, font=self.app.f_ui(9))
            self.create_text(cx, cy + 26, text="拖拽框选区间 → 在下方页签里缩放 / 平滑 / 重采样",
                             fill=DIM, font=self.app.f_ui(9))
            return
        st = self.bot.states
        times = self.bot.times or elapsed_times(st)[0]
        tmax = max(times[-1], 1.0)
        pmax, smax, cmin, cmax = self._maxes()

        def tx(t):
            return x0 + (t / tmax) * (x1 - x0)

        def typ(p):
            return ye - min(max(p, 0), pmax) / float(pmax) * (ye - y0) * 0.94

        def tys(kmh):
            return ye - min(max(kmh, 0), smax) / float(smax) * (ye - y0) * 0.94

        def tyc(c):
            return y1 - (c - cmin) / float(cmax - cmin) * (y1 - ye) * 0.86 - 3

        # 网格：中性发丝线，刻度走弱文字色，颜色留给数据本身
        for i in range(5):
            yy = y0 + (ye - y0) * i / 4.0
            self.create_line(x0, yy, x1, yy, fill=CHART_GRID)
            self.create_text(x0 - 8, yy, text="%d" % round(pmax * (1 - i / 4.0)),
                             fill=DIM, anchor="e", font=self.app.f_num(8))
            self.create_text(x1 + 8, yy, text="%.1f" % (smax * (1 - i / 4.0)),
                             fill=DIM, anchor="w", font=self.app.f_num(8))
        self.create_text(x0 - 8, y0 - 12, text="W", fill=SUB, anchor="e",
                         font=self.app.f_num(8, True))
        self.create_text(x1 + 8, y0 - 12, text="km/h", fill=SUB, anchor="w",
                         font=self.app.f_num(8, True))
        self.create_text(x0 - 8, ye + 6, text="m", fill=SUB, anchor="e",
                         font=self.app.f_num(8, True))
        self.create_line(x0, ye, x1, ye, fill=LINE)

        n = len(st)
        step = max(1, n // max(240, int((x1 - x0) / 1.6)))
        idxs = list(range(0, n, step))
        if idxs[-1] != n - 1:
            idxs.append(n - 1)

        # 海拔剖面：中性表面阶，不当第二条彩色曲线
        elev = []
        for i in idxs:
            elev += [tx(times[i]), tyc(st[i]["climbing"])]
        self.create_polygon([x0, y1] + elev + [x1, y1],
                            fill=blend(PANEL2, BG, 0.35), outline="")
        self.create_line(elev, fill=blend(SUB, BG, 0.55), width=1)

        # 功率：一层很淡的中性面积 + 单根橙色主线（不再做橙色渐变光晕）
        top = []
        for i in idxs:
            top += [tx(times[i]), typ(st[i]["power"] or 0)]
        self.create_polygon([x0, ye] + top + [x1, ye],
                            fill=blend(PANEL2, BG, 0.55), outline="")

        # 速度线：细冷蓝，压在功率线上方
        sp = []
        for i in idxs:
            sp += [tx(times[i]), tys(st[i]["speed"] / 1e6)]
        self.create_line(sp, fill=CYAN, width=1)

        # 功率线：一根主线，赤橙，2px
        pw = []
        for i in idxs:
            pw += [tx(times[i]), typ(st[i]["power"] or 0)]
        self.create_line(pw, fill=ORANGE, width=2)

        # 时间刻度
        for i in range(6):
            tt = tmax * i / 5.0
            xx = tx(tt)
            self.create_line(xx, y1, xx, y1 + 4, fill=LINE)
            self.create_text(xx, y1 + 8, text=fmt_dur(tt), fill=DIM,
                             anchor="n", font=self.app.f_num(8))

        # 图例
        self._legend(x0 + 4, y0 - 13)

        # 选区：极淡底 + 橙色发丝边（选中是唯一允许用橙的地方）
        if self.sel:
            a, b = tx(min(self.sel)), tx(max(self.sel))
            self.create_rectangle(a, y0, b, y1, outline=ORANGE, width=1,
                                  fill=blend(ORANGE, BG, 0.92))

        # 悬停
        if self.hover_i is not None and 0 <= self.hover_i < n:
            i = self.hover_i
            x = tx(times[i])
            self.create_line(x, y0, x, y1, fill=blend(FG, BG, 0.45))
            text = "%s   %d W   %.1f km/h   %d m" % (
                fmt_dur(times[i]), st[i]["power"], st[i]["speed"] / 1e6, st[i]["climbing"])
            tw = len(text) * 6.4 + 16
            bx = min(max(x + 12, x0), x1 - tw)
            pts = round_pts(tw, 22, 6)
            self.create_polygon([(bx + p[0], y0 + 8 + p[1]) for p in pts],
                                fill=PANEL2, outline=LINE)
            self.create_text(bx + 8, y0 + 19, text=text, fill=FG, anchor="w",
                             font=self.app.f_num(9))

    def _legend(self, x, y):
        # 签名细节：功率标用 Zwift 区间色，其余两项走中性
        self.app._zone_strip(self, x, y - 4, 36, 8)
        x += 40
        self.create_text(x, y, text="功率 W", fill=SUB, anchor="w",
                         font=self.app.f_ui(8))
        x += 52
        for label, color in (("速度 km/h", CYAN), ("海拔 m", SUB)):
            self.create_line(x, y, x + 7, y, fill=color, width=2)
            self.create_text(x + 12, y, text=label, fill=SUB, anchor="w",
                             font=self.app.f_ui(8))
            x += 74

    # 交互 ---------------------------------------------------------------
    def _time_at(self, px):
        plot = self._plot()
        if not plot or not self.bot:
            return None
        x0, _y0, x1, _y1, _ye = plot
        tmax = max((self.bot.times or [1])[-1], 1.0)
        return max(0.0, min(tmax, (px - x0) / float(x1 - x0) * tmax))

    def _index_at(self, px):
        t = self._time_at(px)
        if t is None or not self.bot:
            return None
        times = self.bot.times
        best, bd = None, None
        for i, tt in enumerate(times):
            d = abs(tt - t)
            if bd is None or d < bd:
                best, bd = i, d
        return best

    def _on_press(self, e):
        self._press_t = self._time_at(e.x)

    def _on_drag(self, e):
        if self._press_t is None:
            return
        t = self._time_at(e.x)
        if t is not None:
            self.sel = (self._press_t, t)
            self.redraw()
            self.app.on_selection_changed()

    def _on_release(self, e):
        if self.sel and abs(self.sel[1] - self.sel[0]) < 2:
            self.sel = None
        self._press_t = None
        self.redraw()
        self.app.on_selection_changed()

    def _on_motion(self, e):
        i = self._index_at(e.x)
        if i != self.hover_i:
            self.hover_i = i
            self.redraw()

    def _on_leave(self, _e):
        if self.hover_i is not None:
            self.hover_i = None
            self.redraw()

    def clear_selection(self):
        self.sel = None
        self.redraw()
        self.app.on_selection_changed()

    def sel_indices(self):
        if not self.sel or not self.bot:
            return None
        t0, t1 = sorted(self.sel)
        idx = [i for i, t in enumerate(self.bot.times) if t0 <= t <= t1]
        if len(idx) < 2:
            return None
        return idx[0], idx[-1], t0, t1


BGO = blend(ORANGE, BG, 0.82)

PREFS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".studio_prefs.json")


def prefs_load():
    try:
        with open(PREFS_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def prefs_set(key, value):
    d = prefs_load()
    if value in (None, ""):
        d.pop(key, None)
    else:
        d[key] = value
    try:
        with open(PREFS_PATH, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


# ==================================================== 主窗口 ============
class App(tk.Tk):
    def __init__(self, storage=None):
        super().__init__()
        pal, self._theme_mode, real = current_palette()
        self._theme_real = real
        apply_palette(pal)
        self.title(APP_TITLE)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1520, sw - 60), min(940, sh - 92)
        self.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), 20))
        self.minsize(min(1180, sw - 80), min(720, sh - 120))
        self.configure(bg=BG)
        self.storage = storage or find_storage()
        self.bots = []
        self.filtered = []
        self.current = None
        self._sort = (None, False)
        self._riders = []
        self._rider_path = ""
        self._riders_dirty = False
        self._sel_rider = None
        self._syncing = False
        self._cell_editor = None
        self._flag_cache = {}
        self._stats_cache = {}
        self._pick_fonts()

        self._init_style()
        self._build_header()
        self._build_body()
        self._build_status()
        self.after(120, self._place_sash)
        self.after(900, self._place_sash)
        self.after(2200, self._place_sash)
        if os.environ.get("BS_DUMP"):
            self.after(2500, self._dump_geom)
        self.after(150, self.scan)
        self.bind("<Control-s>", lambda e: self.save_current())
        self.bind("<F5>", lambda e: self.scan())
        self._sys_light = studio_theme.system_is_light()
        self.after(4000, self._watch_system)

    def _watch_system(self):
        """跟随系统模式下，系统切深浅色时自动跟着换。"""
        try:
            if self._theme_mode == "system":
                sl = studio_theme.system_is_light()
                if sl != self._sys_light:
                    self._sys_light = sl
                    self.set_theme("system", persist=False)
        except Exception:
            pass
        finally:
            try:
                self.after(4000, self._watch_system)
            except Exception:
                pass

    def _dump_geom(self):
        lines = ["win %d %d" % (self.winfo_width(), self.winfo_height())]
        try:
            lines.append("sashpos %d" % self._vpaned.sashpos(0))
        except Exception as ex:
            lines.append("sashpos err %r" % (ex,))
        for nm in ("_vpaned", "notebook", "_rider_tab", "_rider_body", "_rider_card",
                   "rider_tree", "chart"):
            w = getattr(self, nm, None)
            try:
                lines.append("%-14s %5d %5d @%5d  req %5d %5d" % (
                    nm, w.winfo_width(), w.winfo_height(), w.winfo_x(),
                    w.winfo_reqwidth(), w.winfo_reqheight()))
            except Exception:
                pass
        try:
            with open(os.path.join(os.environ.get("TEMP", "."), "bs_geom.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write("\n".join(lines))
        except Exception:
            pass

    def _place_sash(self):
        """按当前页签分配上下高度：车手名单不需要曲线，就把曲线让出来。"""
        try:
            h = self._vpaned.winfo_height()
            tab = 0
            try:
                tab = self.notebook.index(self.notebook.select())
            except Exception:
                tab = int(os.environ.get("BS_TAB", "0"))
            ratio = {0: 0.52, 1: 0.45, 2: 0.36, 3: 0.50}.get(tab, 0.45)
            if h > 200:
                self._vpaned.sash_place(0, 0, int(h * ratio))
        except Exception:
            pass
        try:
            if not getattr(self, "_tab_restored", False):
                self.notebook.select(int(os.environ.get("BS_TAB", "0")))
                self._tab_restored = True
        except Exception:
            pass

    def _on_tab_changed(self, _e=None):
        self._place_sash()

    # 字体 ---------------------------------------------------------------
    def _pick_fonts(self):
        fams = set(tkfont.families(self))
        self.FONT = "Bahnschrift" if "Bahnschrift" in fams else (
            "Segoe UI" if "Segoe UI" in fams else "Microsoft YaHei")
        self.FONT_NUM = "Bahnschrift" if "Bahnschrift" in fams else "Consolas"

    def f_ui(self, size=9, bold=False):
        return (self.FONT, size, "bold") if bold else (self.FONT, size)

    def f_num(self, size=9, bold=False):
        return (self.FONT_NUM, size, "bold") if bold else (self.FONT_NUM, size)

    # 样式 ---------------------------------------------------------------
    def _init_style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0),
                    lightcolor=BG, darkcolor=BG)
        st.configure("TNotebook.Tab", background=BG, foreground=SUB,
                     padding=[14, 7], borderwidth=0, font=self.f_ui(9), focuswidth=0)
        st.map("TNotebook.Tab",
               background=[("selected", PANEL)],
               foreground=[("selected", FG)])
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                     rowheight=26, borderwidth=0, font=self.f_ui(9))
        st.configure("Treeview.Heading", background=PANEL, foreground=DIM,
                     relief="flat", font=self.f_ui(8), borderwidth=0)
        st.map("Treeview.Heading", background=[("active", PANEL2)])
        st.map("Treeview", background=[("selected", PANEL3)],
               foreground=[("selected", FG)])
        st.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=BG2,
                     bordercolor=BG2, darkcolor=PANEL2, lightcolor=PANEL2,
                     arrowcolor=SUB, arrowsize=9, width=9, borderwidth=0,
                     relief="flat", gripcount=0)
        st.configure("Horizontal.TScrollbar", background=PANEL2, troughcolor=BG2,
                     bordercolor=BG2, darkcolor=PANEL2, lightcolor=PANEL2,
                     arrowcolor=SUB, arrowsize=9, borderwidth=0,
                     relief="flat", gripcount=0)
        st.configure("TCombobox", fieldbackground=PANEL3, background=PANEL3,
                     foreground=FG, arrowcolor=SUB, borderwidth=1, padding=3,
                     font=self.f_ui(9))
        st.map("TCombobox",
               fieldbackground=[("readonly", PANEL3), ("disabled", PANEL3)],
               background=[("readonly", PANEL3), ("active", PANEL2)],
               foreground=[("readonly", FG)],
               arrowcolor=[("readonly", SUB)])
        self.option_add("*TCombobox*Listbox*Background", PANEL3)
        self.option_add("*TCombobox*Listbox*Foreground", FG)

    # 通用控件 -----------------------------------------------------------
    def card(self, master, pad=0):
        f = tk.Frame(master, bg=PANEL, highlightbackground=LINE, highlightthickness=1, bd=0)
        return f

    def btn(self, master, text, cmd, accent=False, width=None, height=H_MD, fill=None, kind=None):
        return RoundButton(master, text, cmd, width=width, height=height,
                           fill=fill, accent=accent, font=self.f_ui(9), kind=kind)


    @staticmethod
    def _zone_strip(cv, x, y, w, h=3):
        zones = ZWIFT_POWER_ZONES
        seg = w / float(len(zones))
        for i, c in enumerate(zones):
            cv.create_rectangle(x + i * seg, y, x + (i + 1) * seg, y + h,
                                fill=c, outline="")

    def label(self, master, text, color=None, size=9, bold=False, bg=None):
        return tk.Label(master, text=text, font=self.f_ui(size, bold),
                        fg=color or FG, bg=bg or master["bg"])

    def entry(self, master, width=10, text="", font=None):
        e = tk.Entry(master, width=width, font=font or self.f_num(10),
                     bg=PANEL3, fg=FG, insertbackground=ORANGE2, relief="flat",
                     highlightthickness=1, highlightbackground=LINE,
                     highlightcolor=ORANGE, bd=0)
        if text != "":
            e.insert(0, text)
        return e

    # 顶栏 ---------------------------------------------------------------
    def _build_header(self):
        bar = tk.Frame(self, bg=BG2, height=60)
        bar.pack(side="top", fill="x")
        bar.pack_propagate(False)

        logo = tk.Canvas(bar, width=34, height=34, bg=BG2, highlightthickness=0)
        logo.pack(side="left", padx=(16, 12), pady=13)
        logo.create_polygon(round_pts(34, 34, 8), fill=ORANGE, outline="")
        logo.create_text(17, 17, text="Z", fill="#12161b", font=(self.FONT, 17, "bold"))

        titles = tk.Frame(bar, bg=BG2)
        titles.pack(side="left", pady=(11, 0))
        trow = tk.Frame(titles, bg=BG2)
        trow.pack(anchor="w")
        self.label(trow, "BOT STUDIO", FG, 17, True).pack(side="left")
        # 版本号：安静的小字，不做成徽章
        self.label(trow, "v%s" % APP_VERSION, DIM, 8).pack(side="left", padx=(8, 0))
        self._build_signature(trow)
        srow = tk.Frame(titles, bg=BG2)
        srow.pack(anchor="w", pady=(2, 0))
        self.label(srow, "ZOFFLINE · GHOST EDITOR", DIM, 8).pack(side="left")
        zs = tk.Canvas(srow, width=54, height=3, bg=BG2, highlightthickness=0)
        zs.pack(side="left", padx=(10, 0), pady=(2, 0))
        self._zone_strip(zs, 0, 0, 54, 3)

        tools = tk.Frame(bar, bg=BG2)
        tools.pack(side="left", padx=24, pady=14)
        self.btn(tools, "选择目录", self.choose_storage, height=H_LG, kind="ghost").pack(side="left")
        self.btn(tools, "重新扫描", self.scan, height=H_LG).pack(side="left", padx=(4, 0))
        self.btn(tools, "保存当前", self.save_current, accent=True,
                 height=H_LG).pack(side="left", padx=(8, 0))
        self.btn(tools, "保存全部", self.save_all, height=H_LG).pack(side="left", padx=(4, 0))
        self._theme_btn = self.btn(tools, self._theme_text(), self.cycle_theme,
                                   height=H_LG, kind="ghost")
        self._theme_btn.pack(side="left", padx=(12, 0))

        info = tk.Frame(bar, bg=BG2)
        info.pack(side="right", padx=(0, 16), pady=10)
        self.count_chip = tk.Canvas(info, width=96, height=40, bg=BG2, highlightthickness=0)
        self.count_chip.pack(side="right")

        self.path_label = tk.Label(bar, text=self.storage or "未找到 storage",
                                   bg=BG2, fg=DIM, font=self.f_num(8), anchor="e",
                                   justify="right", wraplength=460)
        self.path_label.pack(side="right", padx=(0, 8))

        tk.Frame(self, bg=LINE, height=1).pack(side="top", fill="x")

    # ---------------- 署名徽章 / 主题 ----------------
    SIG_FS = 9

    def _sig_font(self):
        """徽章文字用中文字体（主字体 Bahnschrift 没有汉字，回退字重会让字压到边）。"""
        fams = set(tkfont.families(self))
        fam = ("Microsoft YaHei UI" if "Microsoft YaHei UI" in fams else
               "Microsoft YaHei" if "Microsoft YaHei" in fams else "Segoe UI")
        f = tkfont.Font(self, family=fam, size=self.SIG_FS, weight="bold")
        tw = f.measure("浅墨殇影")
        ls = f.metrics("linespace")
        return fam, tw, ls

    def _build_signature(self, parent):
        """「浅墨殇影」= 参考图那种浅桃底 + 橙色粗字的圆角小徽章。"""
        _fam, tw, ls = self._sig_font()
        self.SIG_W = max(tw + 26, 64)
        self.SIG_H = ls + 8
        c = tk.Canvas(parent, width=self.SIG_W, height=self.SIG_H, bg=BG2,
                      highlightthickness=0)
        c.pack(side="left", padx=(9, 0), pady=(1, 0))
        self.sig_canvas = c
        self._paint_signature()

    def _paint_signature(self, flat=False):
        """用 PIL 画圆角小牌再贴到 canvas：Tk 多边形圆角在高 DPI 下会变成斜切角。"""
        c = self.sig_canvas
        W, H = self.SIG_W, self.SIG_H
        R = min(7.0, H / 2 - 2)
        dark = _lum(BG2) < 120
        c.configure(bg=BG2)
        c.delete("all")
        try:
            from PIL import Image, ImageDraw, ImageFont, ImageTk
            s = 2
            pl = Image.new("RGB", (W * s, H * s), _rgb(BG2))
            d = ImageDraw.Draw(pl)
            rr = int(R * s)
            if dark:
                # 暗色：深墨底 + 浅桃橙字，先叠一层暗投影让牌子浮起来
                d.rounded_rectangle([0, int(2.2 * s), W * s - 1, H * s - 1 + int(1.4 * s)],
                                    radius=rr, fill=_rgb(_mix(BG2, "#000000", 0.5)))
            d.rounded_rectangle([0, 0, W * s - 1, H * s - 1],
                                radius=rr, fill=_rgb(SIG_BG),
                                outline=_rgb(SIG_LINE), width=int(1.1 * s))
            # 文字：微软雅黑粗体，按牌面留白自动定字号
            txt = "浅墨殇影"
            path = None
            for p in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc"):
                if os.path.exists(p):
                    path = p
                    break
            fs = max(8, int(H * s * 0.42))
            if path:
                f = ImageFont.truetype(path, fs)
                bx0, by0, bx1, by1 = d.textbbox((0, 0), txt, font=f)
                tw, th = bx1 - bx0, by1 - by0
                lim = (W - 2 * (R + 2)) * s
                while tw > lim and fs > 6:
                    fs -= 1
                    f = ImageFont.truetype(path, fs)
                    bx0, by0, bx1, by1 = d.textbbox((0, 0), txt, font=f)
                    tw, th = bx1 - bx0, by1 - by0
                d.text(((W * s - tw) / 2 - bx0, (H * s - th) / 2 - by0 - 1.0 * s),
                       txt, font=f, fill=_rgb(SIG_FG))
            else:
                d.text((W * s / 2, H * s / 2), txt, fill=_rgb(SIG_FG), anchor="mm")
            img = pl.resize((W, H), Image.LANCZOS)
            self._sig_photo = ImageTk.PhotoImage(img)
            c.create_image(0, 0, image=self._sig_photo, anchor="nw")
        except Exception:
            # 兜底：PIL 不可用时退回 canvas 绘制
            card = [(x + 0.75, y + 0.75) for x, y in round_pts(W - 1.5, H - 1.5, R)]
            if dark:
                c.create_polygon([(x, y + 1.4) for x, y in card],
                                 fill=_mix(BG2, "#000000", 0.55), outline="")
            c.create_polygon(card, fill=SIG_BG, outline=SIG_LINE, width=1)
            fam, _tw, _ls = self._sig_font()
            c.create_text(W / 2, H / 2, text="浅墨殇影", fill=SIG_FG,
                          font=(fam, self.SIG_FS, "bold"), anchor="center")

    def _theme_text(self):
        return "主题：%s" % studio_theme.MODE_LABEL.get(self._theme_mode, "跟随系统")

    def cycle_theme(self):
        order = ("system", "light", "dark")
        i = order.index(self._theme_mode) if self._theme_mode in order else 0
        self.set_theme(order[(i + 1) % len(order)])

    def set_theme(self, mode, persist=True):
        pal, real = studio_theme.palette_for(mode)
        self._theme_mode = mode
        self._theme_real = real
        if persist:
            config_write(theme=mode)
        apply_palette(pal)
        self._rebuild_ui()

    def _rebuild_ui(self):
        """换色后整窗重建（控件颜色都是创建时取的全局色）。"""
        kw = world = route = ""
        tabtx = ""
        world, route, kw = "全部", "全部", ""
        try:
            kw = self.filter_var.get()
            world = self.world_var.get()
            route = self.route_var.get()
        except Exception:
            pass
        try:
            tabtx = self.notebook.tab(self.notebook.select(), "text").strip()
        except Exception:
            pass
        cur = self.current
        for w in self.winfo_children():
            w.destroy()
        self.configure(bg=BG)
        self._init_style()
        self._build_header()
        self._build_body()
        self._build_status()
        self.after(60, self._place_sash)
        self.after(450, self._place_sash)
        try:
            worlds = sorted({b.world for b in self.bots}, key=lambda x: (len(x), x))
            self.world_cb.config(values=["全部"] + worlds)
            routes = sorted({b.route for b in self.bots if b.route})
            self.route_cb.config(values=["全部"] + routes)
            self.world_var.set(world if world in ["全部"] + worlds else "全部")
            self.route_var.set(route if route in ["全部"] + routes else "全部")
            self.filter_var.set(kw)
        except Exception:
            pass
        self.apply_filter()
        self._paint_chip(len(self.bots), sum(1 for b in self.bots if b.dirty))
        if tabtx:
            for i in self.notebook.tabs():
                if tabtx in self.notebook.tab(i, "text"):
                    self.notebook.select(i)
                    break
        if cur is not None:
            self._select_bot(cur)
        if self._riders:
            try:
                nm = os.path.basename(self._rider_path) if self._rider_path else "bot_teams.txt"
                self.rider_path_label.config(text="%s   ·   %d 人" % (nm, len(self._riders)))
                self._render_riders()
                if self._riders_dirty:
                    self.rider_dirty_label.config(text="● 未保存")
                if self._sel_rider is not None and self.rider_tree.exists(str(self._sel_rider)):
                    self.rider_tree.selection_set(str(self._sel_rider))
                    self._refresh_detail()
            except Exception:
                pass
        self._theme_btn = getattr(self, "_theme_btn", None)

    def _paint_chip(self, n_bots, n_dirty=0):
        """右上角计数：数字用主文字色，橙色只留给真正要强调的那一个地方。"""
        c = self.count_chip
        c.delete("all")
        c.create_text(94, 10, text="%d" % n_bots, fill=FG, anchor="e",
                      font=self.f_num(17, True))
        c.create_text(94, 28, text="个机器人", fill=DIM, anchor="e", font=self.f_ui(8))
        if n_dirty:
            c.create_oval(30, 30, 36, 36, fill=YELLOW, outline="")
            c.create_text(24, 28, text="%d 处未保存" % n_dirty, fill=YELLOW, anchor="e",
                          font=self.f_ui(8))

    def _build_status(self):
        s = tk.Frame(self, bg=BG2, height=28)
        s.pack(side="bottom", fill="x")
        s.pack_propagate(False)
        tk.Frame(s, bg=LINE, height=1).pack(side="top", fill="x")
        self.status = tk.Label(s, text="就绪", bg=BG2, fg=SUB, anchor="w",
                               font=self.f_ui(9), padx=16)
        self.status.pack(side="left", fill="both", expand=True)
        self.hint = tk.Label(s, text="F5 重扫    Ctrl+S 保存    曲线拖拽框选    v%s" % APP_VERSION,
                             bg=BG2, fg=DIM, font=self.f_num(8), padx=16)
        self.hint.pack(side="right")

    def set_status(self, text):
        self.status.config(text=text)
        self.update_idletasks()

    # 主体 ---------------------------------------------------------------
    def _build_body(self):
        pw = tk.PanedWindow(self, orient="horizontal", bg=BG, sashwidth=10,
                            bd=0, sashrelief="flat")
        pw.pack(fill="both", expand=True, padx=16, pady=(12, 12))
        self._paned = pw

        left = self.card(pw)
        pw.add(left, minsize=470, width=548)
        self._build_left(left)

        right = tk.Frame(pw, bg=BG)
        pw.add(right, minsize=640)
        self._build_right(right)

    def _build_left(self, parent):
        head = tk.Frame(parent, bg=PANEL, height=36)
        head.pack(fill="x", padx=16, pady=(12, 8))
        head.pack_propagate(False)
        self.label(head, "机器人", FG, 11, True).pack(side="left", pady=(6, 0))
        self.list_count = self.label(head, "", DIM, 8)
        self.list_count.pack(side="left", padx=(8, 0), pady=(8, 0))
        self.btn(head, "只看已改", self.show_dirty, height=H_SM, kind="ghost").pack(side="right")

        fbar = tk.Frame(parent, bg=PANEL)
        fbar.pack(fill="x", padx=16, pady=(0, 8))
        self.filter_var = tk.StringVar()
        box = tk.Frame(fbar, bg=PANEL3, highlightbackground=LINE, highlightthickness=1,
                       height=32)
        box.pack(side="left", fill="x", expand=True)
        box.pack_propagate(False)
        self.label(box, "搜索", DIM, 8, bg=PANEL3).pack(side="left", padx=(10, 6))
        e = tk.Entry(box, textvariable=self.filter_var, bg=PANEL3, fg=FG,
                     insertbackground=ORANGE2, relief="flat", bd=0,
                     font=self.f_ui(9), highlightthickness=0)
        e.pack(side="left", fill="both", expand=True, pady=6, padx=(0, 10))
        self.filter_var.trace_add("write", lambda *a: self.apply_filter())
        e.bind("<Escape>", lambda ev: self.filter_var.set(""))

        wbar = tk.Frame(parent, bg=PANEL)
        wbar.pack(fill="x", padx=16, pady=(0, 12))
        self.label(wbar, "世界", DIM, 8).pack(side="left", padx=(2, 6))
        self.world_var = tk.StringVar(value="全部")
        self.world_cb = PillSelect(wbar, self.world_var, width=104, height=H_SM,
                                   font=self.f_num(8),
                                   on_change=lambda v: self.apply_filter())
        self.world_cb.pack(side="left")
        self.label(wbar, "路线", DIM, 8).pack(side="left", padx=(16, 6))
        self.route_var = tk.StringVar(value="全部")
        self.route_cb = PillSelect(wbar, self.route_var, width=140, height=H_SM,
                                   font=self.f_num(8),
                                   on_change=lambda v: self.apply_filter())
        self.route_cb.pack(side="left")

        wrap = tk.Frame(parent, bg=PANEL)
        wrap.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        cols = ("name", "points", "dur", "avgp", "maxp", "kmh", "climb", "gaps")
        heads = ("文件", "点数", "时长", "均功率", "峰值", "均速", "爬升", "断档")
        widths = (132, 44, 54, 52, 46, 48, 44, 40)
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="extended")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h, command=lambda cc=c: self.sort_by(cc))
            self.tree.column(c, width=w, anchor="w" if c == "name" else "e",
                             stretch=(c == "name"))
        vs = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tree.tag_configure("dirty", foreground=YELLOW)
        self.tree.tag_configure("bad", foreground=RED)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)

    def _build_right(self, parent):
        vp = tk.PanedWindow(parent, orient="vertical", bg=BG, sashwidth=10,
                            bd=0, sashrelief="flat")
        vp.pack(fill="both", expand=True)
        self._vpaned = vp

        chart_card = self.card(vp)
        vp.add(chart_card, minsize=320, height=480)
        head = tk.Frame(chart_card, bg=PANEL, height=36)
        head.pack(fill="x", padx=16, pady=(14, 2))
        head.pack_propagate(False)
        self.chart_title = tk.Label(head, text="未选择机器人", bg=PANEL, fg=FG,
                                    font=self.f_num(11, True), anchor="w")
        self.chart_title.pack(side="left", pady=(4, 0))
        self.sel_label = tk.Label(head, text="", bg=PANEL, fg=ORANGE2,
                                  font=self.f_ui(9), anchor="w")
        self.sel_label.pack(side="left", padx=12, pady=(6, 0))
        self.btn(head, "清除选区", lambda: self.chart.clear_selection(),
                 height=H_SM, kind="ghost").pack(side="right", pady=(2, 0))
        self.chart_stats = tk.Label(chart_card, text="", bg=PANEL, fg=SUB,
                                    font=self.f_num(9), anchor="w")
        self.chart_stats.pack(fill="x", padx=16, pady=(0, 6))

        self.chart = BotChart(chart_card, self)
        self.chart.pack(fill="both", expand=True, padx=8, pady=(0, 12))

        nb = ttk.Notebook(vp)
        vp.add(nb, minsize=300)
        self.notebook = nb
        self._build_tab_edit(nb)
        self._build_tab_batch(nb)
        self._build_tab_riders(nb)
        self._build_tab_tools(nb)
        nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _tab(self, nb, title):
        f = tk.Frame(nb, bg=PANEL)
        nb.add(f, text="  %s  " % title)
        return f

    # ---------------- 曲线编辑 ----------------
    def _group(self, master, title):
        """页签里的分组块：一条说明 + 一组控件，块内间距小于块间。"""
        wrap = tk.Frame(master, bg=PANEL2, highlightbackground=LINE, highlightthickness=1)
        self.label(wrap, title, DIM, 8, bg=PANEL2).pack(anchor="w", padx=12, pady=(8, 6))
        body = tk.Frame(wrap, bg=PANEL2)
        body.pack(fill="x", padx=12, pady=(0, 12))
        return wrap, body

    def _build_tab_edit(self, nb):
        f = self._tab(nb, "曲线编辑")
        cols = tk.Frame(f, bg=PANEL)
        cols.pack(fill="x", padx=16, pady=(12, 8))
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=1)

        gp, bp = self._group(cols, "功率")
        gp.grid(row=0, column=0, sticky="new", padx=(0, 8))
        r1 = tk.Frame(bp, bg=PANEL2)
        r1.pack(fill="x")
        self.f_power_scale = self._pair(r1, "缩放 ×", 6, "1.00", "应用",
                                        self.apply_power_scale, padx=(0, 8))
        self.f_target_p = self._pair(r1, "目标均功率", 5, "", "应用",
                                     self.apply_target_power, unit="W")
        r2 = tk.Frame(bp, bg=PANEL2)
        r2.pack(fill="x", pady=(8, 0))
        self.f_smooth = self._pair(r2, "平滑窗口", 4, "5", "平滑",
                                   self.apply_smooth, padx=(0, 8), unit="点")
        self.f_cap = self._pair(r2, "上限", 5, "", "限幅", self.apply_cap, unit="W")

        gs, bs = self._group(cols, "速度")
        gs.grid(row=0, column=1, sticky="new")
        r3 = tk.Frame(bs, bg=PANEL2)
        r3.pack(fill="x")
        self.f_speed_scale = self._pair(r3, "显示 ×", 6, "1.00", "应用",
                                        self.apply_speed_scale, padx=(0, 8))
        self.f_target_s = self._pair(r3, "目标均速", 5, "", "应用",
                                     self.apply_target_speed, unit="km/h")
        r4 = tk.Frame(bs, bg=PANEL2)
        r4.pack(fill="x", pady=(8, 0))
        self.f_speed_play = self._pair(r4, "实际移动", 6, "1.00", "重采样",
                                       self.apply_playback_speed, unit="×")

        acts = tk.Frame(f, bg=PANEL)
        acts.pack(fill="x", padx=16, pady=(0, 8))
        self.btn(acts, "截取选区", self.trim_to_sel).pack(side="left")
        self.btn(acts, "删除选区", self.delete_sel, kind="danger").pack(side="left", padx=(4, 0))
        self.btn(acts, "撤销修改", self.revert_current, kind="ghost").pack(side="left", padx=(12, 0))
        self.btn(acts, "从磁盘重载", self.reload_current, kind="ghost").pack(side="left", padx=(4, 0))
        self.btn(acts, "导出 CSV", self.export_csv, kind="ghost").pack(side="left", padx=(12, 0))
        self.btn(acts, "另存 .bin", self.save_as).pack(side="left")

        hsep = tk.Frame(f, bg=LINE, height=1)
        hsep.pack(side="bottom", fill="x", padx=16, pady=(6, 0))
        self.edit_hint = tk.Label(f, text="", bg=PANEL, fg=DIM, font=self.f_ui(8),
                                  anchor="w", justify="left", wraplength=980)
        self.edit_hint.pack(side="bottom", fill="x", padx=16, pady=(8, 12))
        self.edit_hint.config(
            text="功率与海拔直接写进 .bin 的 power / climbing 字段，游戏内仪表立刻变化。"
                 "速度只影响游戏里显示的数字；机器人真实移动快慢由采样密度决定"
                 "（约每 3 秒推进一条记录）。所有改动只作用于框选区间。")

        # 选区读数：框选后实时刷新
        gsel, bsel = self._group(f, "当前选区")
        gsel.pack(fill="x", padx=16, pady=(0, 8))
        cells = tk.Frame(bsel, bg=PANEL2)
        cells.pack(fill="x", pady=(0, 2))
        self.sel_cells = {}
        for key, cap in (("span", "区间"), ("pts", "点数"),
                         ("avg", "均值功率"), ("max", "峰值功率"), ("dur", "时长")):
            box = tk.Frame(cells, bg=PANEL2)
            box.pack(side="left", padx=(0, 34))
            self.label(box, cap, DIM, 8, bg=PANEL2).pack(anchor="w")
            val = tk.Label(box, text="—", bg=PANEL2, fg=FG,
                           font=self.f_num(15, True), anchor="w")
            val.pack(anchor="w")
            self.sel_cells[key] = val

    def _pair(self, master, text, width, default, btn_text, cmd, fill=None,
              padx=(12, 8), unit=None):
        self.label(master, text, DIM, 8, bg=master["bg"]).pack(side="left", padx=padx)
        e = self.entry(master, width, default)
        e.pack(side="left", ipady=3)
        if unit:
            self.label(master, unit, DIM, 8, bg=master["bg"]).pack(side="left", padx=(6, 0))
        b = self.btn(master, btn_text, cmd, height=H_SM, fill=fill)
        b.pack(side="left", padx=(8, 0))
        return e

    # ---------------- 批量 ----------------
    def _build_tab_batch(self, nb):
        f = self._tab(nb, "批量处理")
        cols = tk.Frame(f, bg=PANEL)
        cols.pack(fill="x", padx=16, pady=(12, 8))
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=1, minsize=560)

        g1, b1 = self._group(cols, "筛选条件（留空即不限）")
        g1.grid(row=0, column=0, sticky="new", padx=(0, 8))
        r1 = tk.Frame(b1, bg=PANEL2)
        r1.pack(fill="x")
        self.b_min_n = self._batch_field(r1, "点数 <", 5)
        self.b_min_dur = self._batch_field(r1, "时长 <", 5)
        self.b_max_p = self._batch_field(r1, "均功率 >", 5)
        r1b = tk.Frame(b1, bg=PANEL2)
        r1b.pack(fill="x", pady=(8, 0))
        self.b_max_s = self._batch_field(r1b, "均速 >", 5)
        self.b_max_c = self._batch_field(r1b, "爬升 >", 5)
        self.b_gaps = self._batch_field(r1b, "断档 ≥", 3, "2")
        r1c = tk.Frame(b1, bg=PANEL2)
        r1c.pack(fill="x", pady=(8, 0))
        self.btn(r1c, "预览匹配", self.batch_preview, accent=True).pack(side="left")
        self.batch_count = self.label(r1c, "—", SUB, 9, bg=PANEL2)
        self.batch_count.pack(side="left", padx=(12, 0))

        g2, b2 = self._group(cols, "批量操作（写盘前自动留 .bak）")
        g2.grid(row=0, column=1, sticky="new")
        r2 = tk.Frame(b2, bg=PANEL2)
        r2.pack(fill="x")
        self.b_power_scale = self._batch_field(r2, "功率 ×", 5, "1.00", padx=(0, 6))
        self.btn(r2, "缩放", self.batch_power_scale, height=H_SM).pack(side="left")
        self.b_target_p = self._batch_field(r2, "目标功率", 5)
        self.btn(r2, "应用", self.batch_target_power, height=H_SM).pack(side="left")
        self.b_smooth = self._batch_field(r2, "平滑", 3, "5")
        self.btn(r2, "平滑", self.batch_smooth, height=H_SM).pack(side="left")
        r2b = tk.Frame(b2, bg=PANEL2)
        r2b.pack(fill="x", pady=(8, 0))
        self.b_cap = self._batch_field(r2b, "上限", 5, padx=(0, 6))
        self.btn(r2b, "限幅", self.batch_cap, height=H_SM).pack(side="left")
        self.b_play = self._batch_field(r2b, "采样 ×", 5)
        self.btn(r2b, "重采样", self.batch_resample, height=H_SM).pack(side="left")
        self.b_apply_all = tk.BooleanVar(value=False)
        cb = tk.Checkbutton(r2b, text="不限筛选结果", variable=self.b_apply_all,
                            bg=PANEL2, fg=SUB, selectcolor=PANEL3, activebackground=PANEL2,
                            activeforeground=FG, font=self.f_ui(8), bd=0,
                            highlightthickness=0)
        cb.pack(side="left", padx=(12, 0))

        r3 = tk.Frame(f, bg=PANEL)
        r3.pack(fill="x", padx=16, pady=(0, 8))
        self.btn(r3, "导出匹配汇总 CSV", self.batch_export_csv, kind="ghost").pack(side="left")
        self.btn(r3, "移到回收目录", self.batch_recycle, kind="danger").pack(side="left", padx=(4, 0))

        pv = tk.Frame(f, bg=PANEL)
        pv.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        ph = tk.Frame(pv, bg=PANEL)
        ph.pack(fill="x", pady=(0, 6))
        self.label(ph, "匹配明细", FG, 9).pack(side="left")
        self.batch_hint = self.label(ph, "设置条件后点「预览匹配」", DIM, 8)
        self.batch_hint.pack(side="left", padx=8)

        pcols = ("name", "points", "dur", "avgp", "kmh", "climb", "gaps")
        pheads = ("文件", "点数", "时长", "均功率", "均速", "爬升", "断档")
        pw = (210, 60, 66, 62, 58, 54, 48)
        self.batch_tree = ttk.Treeview(pv, columns=pcols, show="headings", height=5)
        for c, h, w in zip(pcols, pheads, pw):
            self.batch_tree.heading(c, text=h)
            self.batch_tree.column(c, width=w, anchor="w" if c == "name" else "e",
                                   stretch=(c == "name"))
        bvs = ttk.Scrollbar(pv, orient="vertical", command=self.batch_tree.yview)
        self.batch_tree.configure(yscrollcommand=bvs.set)
        bvs.pack(side="right", fill="y")
        self.batch_tree.pack(side="left", fill="both", expand=True)
        self.batch_tree.bind("<<TreeviewSelect>>", self.on_batch_select)

    def _batch_field(self, master, text, width, default="", padx=(12, 6)):
        lb = self.label(master, text, DIM, 8, bg=master["bg"])
        lb.configure(width=6, anchor="w")
        lb.pack(side="left", padx=padx)
        e = self.entry(master, width, default)
        e.pack(side="left", ipady=3)
        return e

    # ---------------- 车手名单 ----------------
    def _build_tab_riders(self, nb):
        f = self._tab(nb, "车手名单")

        top = tk.Frame(f, bg=PANEL, height=32)
        top.pack(fill="x", padx=16, pady=(12, 4))
        top.pack_propagate(False)
        self.rider_path_label = tk.Label(top, text="未加载", bg=PANEL, fg=DIM,
                                         font=self.f_num(8), anchor="w")
        self.rider_path_label.pack(side="left", pady=(8, 0))
        self.rider_dirty_label = tk.Label(top, text="", bg=PANEL, fg=YELLOW,
                                          font=self.f_ui(8))
        self.rider_dirty_label.pack(side="left", padx=8, pady=(8, 0))
        self.btn(top, "导出 JSON", self.export_riders_json, height=H_SM,
                 kind="ghost").pack(side="right", pady=(2, 0))
        self.btn(top, "保存名单", self.save_riders_as, height=H_SM,
                 accent=True).pack(side="right", padx=(0, 8), pady=(2, 0))
        self.btn(top, "覆盖保存", self.save_riders, height=H_SM).pack(side="right", padx=(0, 4), pady=(2, 0))
        vsep(top).pack(side="right", padx=8, pady=(8, 0))
        self.btn(top, "重新加载", self.load_riders, height=H_SM,
                 kind="ghost").pack(side="right", padx=(0, 4), pady=(2, 0))
        self.btn(top, "默认名单", self.riders_use_default, height=H_SM,
                 kind="ghost").pack(side="right", padx=(0, 4), pady=(2, 0))
        self.btn(top, "加载名单", self.riders_choose_file, height=H_SM).pack(side="right", padx=(0, 4), pady=(2, 0))

        cols = tk.Frame(f, bg=PANEL)
        cols.pack(fill="x", padx=16, pady=(4, 10))
        cols.columnconfigure(0, weight=0, minsize=330)
        cols.columnconfigure(1, weight=1)

        g1, b1 = self._group(cols, "选中行")
        g1.grid(row=0, column=0, sticky="new", padx=(0, 8))
        r1 = tk.Frame(b1, bg=PANEL2)
        r1.pack(fill="x")
        self.btn(r1, "+ 添加", self.riders_add, height=H_SM).pack(side="left")
        self.btn(r1, "复制", self.riders_duplicate, height=H_SM).pack(side="left", padx=(4, 0))
        self.btn(r1, "删除", self.riders_delete, height=H_SM,
                 kind="danger").pack(side="left", padx=(4, 0))
        self.btn(r1, "取选中行装备", self.riders_unify_equipment, height=H_SM,
                 kind="ghost").pack(side="left", padx=(12, 0))

        g2, b2 = self._group(cols, "批量设置")
        g2.grid(row=0, column=1, sticky="new")
        r2 = tk.Frame(b2, bg=PANEL2)
        r2.pack(fill="x")
        self.label(r2, "队名后缀", DIM, 8, bg=PANEL2).pack(side="left")
        self.r_suffix = self.entry(r2, 7)
        self.r_suffix.pack(side="left", padx=(6, 0), ipady=3)
        self.btn(r2, "应用", self.riders_add_suffix, height=H_SM).pack(side="left", padx=(6, 0))
        vsep(r2).pack(side="left", padx=12, pady=(2, 0))
        self.label(r2, "国家", DIM, 8, bg=PANEL2).pack(side="left")
        self.btn(r2, "选择 ▾", self.riders_pick_country, height=H_SM).pack(side="left", padx=(6, 0))
        self.r_country = self.entry(r2, 5)
        self.r_country.pack(side="left", padx=(6, 0), ipady=3)
        self.btn(r2, "统一", self.riders_set_country, height=H_SM).pack(side="left", padx=(6, 0))

        body = tk.Frame(f, bg=PANEL)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self._rider_body = body
        self._rider_tab = f

        # 先放右侧固定宽度的详情卡，再让表格占满剩余空间
        self._build_rider_detail(body)

        cols = ("idx", "sex", "first", "last", "jersey", "frame")
        heads = ("#", "性别", "名", "姓 / 队", "骑行服", "车架")
        widths = (30, 38, 84, 126, 88, 92)
        header_widths = (58,)
        try:
            ttk.Style(self).configure("Rider.Treeview", rowheight=28)
        except Exception:
            pass
        self.rider_tree = ttk.Treeview(body, columns=cols, show=("tree", "headings"),
                                       selectmode="extended", height=5,
                                       style="Rider.Treeview")
        self.rider_tree.heading("#0", text="国家")
        self.rider_tree.column("#0", width=58, anchor="center", stretch=False)
        for c, h, w in zip(cols, heads, widths):
            self.rider_tree.heading(c, text=h, command=lambda cc=c: self.riders_sort(cc))
            self.rider_tree.column(c, width=w, anchor="w" if c in ("first", "last") else "center",
                                   stretch=(c == "last"))
        vs = ttk.Scrollbar(body, orient="vertical", command=self.rider_tree.yview)
        self.rider_tree.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.rider_tree.pack(side="left", fill="both", expand=True)
        self.rider_tree.bind("<<TreeviewSelect>>", self.on_rider_select)
        self.rider_tree.bind("<Button-1>", self.on_rider_click)

    def _build_rider_detail(self, parent):
        card = tk.Frame(parent, bg=PANEL2, width=352, highlightbackground=LINE,
                        highlightthickness=1)
        card.pack(side="right", fill="y", padx=(12, 0))
        card.pack_propagate(False)
        self._rider_card = card
        inner = tk.Frame(card, bg=PANEL2)
        inner.pack(fill="both", expand=True, padx=14, pady=12)
        inner.columnconfigure(0, minsize=34)
        inner.columnconfigure(1, weight=1)
        inner.columnconfigure(2, minsize=44)
        inner.columnconfigure(3, weight=1)

        self.badge = tk.Canvas(inner, width=72, height=46, bg=PANEL2, highlightthickness=0)
        self.badge.grid(row=0, column=0, rowspan=2, sticky="w")
        self.d_name = tk.Label(inner, text="选择车手", bg=PANEL2, fg=FG,
                               font=self.f_ui(11, True), anchor="w", wraplength=220,
                               justify="left")
        self.d_name.grid(row=0, column=1, columnspan=3, sticky="w", padx=(10, 0))
        self.d_sub = tk.Label(inner, text="", bg=PANEL2, fg=DIM, font=self.f_num(8), anchor="w")
        self.d_sub.grid(row=1, column=1, columnspan=3, sticky="w", padx=(10, 0),
                        pady=(0, 6))

        self.d_first = self._detail_field(inner, 2, 0, "名")
        self.d_last = self._detail_field(inner, 2, 2, "姓")
        self.label(inner, "国家", DIM, 8, bg=PANEL2).grid(row=3, column=0, sticky="w", pady=2)
        self.d_country = tk.Button(inner, text="", bg=PANEL3, fg=FG, activebackground=PANEL3,
                                   activeforeground=FG, relief="flat", bd=0, anchor="w",
                                   font=self.f_num(8), padx=6, pady=2, cursor="hand2",
                                   highlightthickness=1, highlightbackground=LINE,
                                   command=self.riders_pick_country)
        self.d_country.grid(row=3, column=1, sticky="we", pady=2, padx=(2, 10))
        self.d_jersey = self._detail_field(inner, 3, 2, "骑行服")
        self.d_frame = self._detail_field(inner, 4, 0, "车架")
        self.d_wf = self._detail_field(inner, 4, 2, "前轮")
        self.d_wr = self._detail_field(inner, 5, 0, "后轮")

        self.label(inner, "性别", DIM, 8, bg=PANEL2).grid(row=5, column=2, sticky="w", pady=2)
        gbox = tk.Frame(inner, bg=PANEL2)
        gbox.grid(row=5, column=3, sticky="w", pady=2)
        self.g_male = RoundButton(gbox, "男", lambda: self.set_gender(True), width=32, height=24,
                                  font=self.f_ui(8), radius=6, padx=4)
        self.g_male.pack(side="left")
        self.g_female = RoundButton(gbox, "女", lambda: self.set_gender(False), width=32, height=24,
                                    font=self.f_ui(8), radius=6, padx=4)
        self.g_female.pack(side="left", padx=(6, 0))

        self.btn(inner, "打开车库 · 装备图形", self.open_garage, height=H_LG,
                 accent=True).grid(row=6, column=0, columnspan=4, sticky="we", pady=(10, 0))

    def _detail_field(self, parent, row, col, label_text):
        self.label(parent, label_text, DIM, 8, bg=PANEL2).grid(
            row=row, column=col, sticky="w", pady=2)
        e = tk.Entry(parent, width=8, font=self.f_num(8), bg=PANEL3, fg=FG,
                     insertbackground=ORANGE, relief="flat", highlightthickness=1,
                     highlightbackground=LINE, highlightcolor=ORANGE, bd=0)
        e.grid(row=row, column=col + 1, sticky="we", pady=2,
               padx=(2, 10 if col == 0 else 0), ipady=2)
        e.bind("<Return>", lambda ev: self.commit_detail())
        e.bind("<FocusOut>", lambda ev: self.commit_detail())
        return e

    # ---------------- 工具 ----------------
    def _build_tab_tools(self, nb):
        f = self._tab(nb, "设置 · 工具")
        cols = tk.Frame(f, bg=PANEL)
        cols.pack(fill="x", padx=16, pady=(12, 8))
        cols.columnconfigure(0, weight=1, minsize=420)
        cols.columnconfigure(1, weight=1)

        g1, b1 = self._group(cols, "机器人倍数 · enable_bots.txt")
        g1.grid(row=0, column=0, sticky="new", padx=(0, 8))
        r1 = tk.Frame(b1, bg=PANEL2)
        r1.pack(fill="x")
        self.mult_entry = self.entry(r1, 5, "10")
        self.mult_entry.pack(side="left", ipady=3)
        self.btn(r1, "写入倍数", self.write_multiplier, height=H_SM).pack(side="left", padx=(8, 0))
        self.btn(r1, "关闭机器人", self.disable_bots, height=H_SM,
                 kind="danger").pack(side="left", padx=(4, 0))
        self.mult_state = self.label(r1, "", DIM, 8, bg=PANEL2)
        self.mult_state.pack(side="left", padx=(12, 0))

        g2, b2 = self._group(cols, "体检与备份")
        g2.grid(row=0, column=1, sticky="new")
        r2 = tk.Frame(b2, bg=PANEL2)
        r2.pack(fill="x")
        self.btn(r2, "扫描过短 / 断档", self.audit_bots, height=H_SM).pack(side="left")
        self.btn(r2, "清理过短（<200 点）", self.purge_short, height=H_SM,
                 kind="danger").pack(side="left", padx=(4, 0))
        self.btn(r2, "备份 storage", self.backup_storage, height=H_SM).pack(side="left", padx=(4, 0))

        th = tk.Frame(f, bg=PANEL)
        th.pack(fill="x", padx=16, pady=(0, 6))
        self.label(th, "输出", FG, 9).pack(side="left")
        self.label(th, "首次改写自动存 .bak", DIM, 8).pack(side="left", padx=8)
        self.btn(th, "清空", lambda: self.tools_log.delete("1.0", "end"),
                 height=22, kind="ghost").pack(side="right")

        self.tools_log = tk.Text(f, height=4, bg=PANEL2, fg=SUB, relief="flat",
                                 font=self.f_num(9), padx=12, pady=10,
                                 highlightthickness=1, highlightbackground=LINE,
                                 insertbackground=ORANGE)
        self.tools_log.pack(fill="both", expand=True, padx=16, pady=(0, 12))

    # ================================================== 扫描 / 列表 ======
    def choose_storage(self):
        p = filedialog.askdirectory(title="选择 zoffline 的 storage 目录",
                                    initialdir=self.storage or SCRIPT_DIR)
        if not p:
            return
        p = norm_storage(p)
        if not os.path.isdir(os.path.join(p, "bots", "ghosts")):
            messagebox.showwarning(APP_TITLE, "该目录下没有 bots/ghosts，可能不是 zoffline 的 storage。")
        self.storage = p
        save_config(p)
        self.scan()

    def scan(self):
        if not self.storage or not os.path.isdir(self.storage):
            self.set_status("未找到 storage，请点击「选择目录」")
            return
        self.path_label.config(text=self.storage)
        self.set_status("扫描中…")
        self.config(cursor="watch")
        cnt = [0]

        def prog(b):
            cnt[0] += 1
            if cnt[0] % 60 == 0:
                self.set_status("解析 %d 个…" % cnt[0])
                self.update()

        try:
            self._stats_cache = load_stats_cache()
            self.bots = scan_bots(self.storage, prog, self._stats_cache)
            save_stats_cache(self._stats_cache)
        except Exception:
            traceback.print_exc()
        self.config(cursor="")
        worlds = sorted({b.world for b in self.bots}, key=lambda x: (len(x), x))
        self.world_cb.config(values=["全部"] + worlds)
        self.route_cb.config(values=["全部"] + sorted({b.route for b in self.bots if b.route}))
        self.current = None
        self.chart.set_bot(None)
        self.chart_title.config(text="未选择机器人")
        self.chart_stats.config(text="")
        self.apply_filter()
        self.load_riders()
        self.load_multiplier()
        self._paint_chip(len(self.bots), 0)
        self.set_status("扫描完成：%d 个机器人 · %s" % (len(self.bots), self.storage))
        if os.environ.get("BS_AUTOSEL") and self.filtered:
            self.after(300, lambda: self._autosel())
        self.tools_welcome()

    def _autosel(self):
        iid = str(id(self.filtered[0]))
        if self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.tree.see(iid)

    def apply_filter(self):
        kw = self.filter_var.get().strip().lower()
        world = self.world_var.get()
        route = self.route_var.get()
        rows = []
        for b in self.bots:
            if world != "全部" and b.world != world:
                continue
            if route != "全部" and b.route != route:
                continue
            if kw and kw not in ("%s %s %s" % (b.world, b.route, b.name)).lower():
                continue
            rows.append(b)
        if self._sort[0]:
            key, rev = self._sort

            def sk(b):
                s = b.stats or {}
                if key == "name":
                    return b.name.lower()
                return s.get({"points": "n", "dur": "dur", "avgp": "avg_p", "maxp": "max_p",
                              "kmh": "avg_kmh", "climb": "climb", "gaps": "gaps"}.get(key, "n"), 0)
            rows.sort(key=sk, reverse=rev)
        self.filtered = rows
        self._render_rows()
        self.list_count.config(text="%d / %d" % (len(rows), len(self.bots)))

    def _render_rows(self):
        tree = self.tree
        keep = set(tree.selection())
        tree.delete(*tree.get_children())
        for b in self.filtered:
            s = b.stats or compute_stats(b.states or [])
            tag = "bad" if s.get("n", 0) < 200 else ("dirty" if b.dirty else "")
            iid = str(id(b))
            tree.insert("", "end", iid=iid, values=(
                short_label(b),
                s.get("n", 0), fmt_dur(s.get("dur", 0)), "%d" % round(s.get("avg_p", 0)),
                "%d" % s.get("max_p", 0), "%.1f" % s.get("avg_kmh", 0),
                "%d" % s.get("climb", 0), s.get("gaps", 0)),
                tags=(tag,) if tag else ())
            if iid in keep:
                tree.selection_add(iid)
        self._paint_chip(len(self.bots), sum(1 for b in self.bots if b.dirty))

    def sort_by(self, key):
        self._sort = (key, not self._sort[1]) if self._sort[0] == key else (key, key not in ("name",))
        self.apply_filter()

    def show_dirty(self):
        rows = [b for b in self.filtered if b.dirty]
        self.filtered = rows
        self._render_rows()
        self.set_status("已改未存：%d 个" % len(rows))

    def _bot_by_iid(self, iid):
        return next((b for b in self.filtered if str(id(b)) == iid), None)

    def _select_bot(self, bot):
        iid = str(id(bot))
        if self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.see(iid)
        self.load_and_show(bot)

    def on_tree_select(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        bot = next((b for b in self.filtered if str(id(b)) == iid), None)
        if bot:
            self.load_and_show(bot)

    def load_and_show(self, bot):
        try:
            bot.load()
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "读取失败：%s" % ex)
            return
        self.current = bot
        s = bot.stats
        self.chart_title.config(text="%s · %s · %s" % (bot.world, bot.route, bot.name))
        self.chart_stats.config(
            text="%d 点   %s   均 %d W   峰 %d W   均 %.1f km/h   爬升 %d m   间隔 %.1f s   断档 %d%s"
                 % (s["n"], fmt_dur(s["dur"]), round(s["avg_p"]), s["max_p"],
                    s["avg_kmh"], s["climb"], s["step"], s["gaps"],
                    "   ● 未保存" if bot.dirty else ""))
        self.chart.set_bot(bot)
        self.on_selection_changed()

    def on_selection_changed(self):
        rng = self.chart.sel_indices()
        if not rng:
            self.sel_label.config(text="")
            self._set_sel_cells(None)
            return
        i0, i1, t0, t1 = rng
        self.sel_label.config(text="选区 %s → %s · %d 点" % (fmt_dur(t0), fmt_dur(t1), i1 - i0 + 1))
        bot = self.chart.bot
        if bot:
            st = bot.states[i0:i1 + 1]
            p = [x.get("power", 0) for x in st]
            self._set_sel_cells({"span": "%s → %s" % (fmt_dur(t0), fmt_dur(t1)),
                                 "pts": str(i1 - i0 + 1),
                                 "avg": "%d W" % round(sum(p) / float(len(p))),
                                 "max": "%d W" % max(p),
                                 "dur": fmt_dur(t1 - t0)})

    def _set_sel_cells(self, data):
        cells = getattr(self, "sel_cells", None)
        if not cells:
            return
        for k, lb in cells.items():
            lb.config(text=(data or {}).get(k, "—"))

    # ================================================== 编辑 ============
    def _cur_range(self):
        rng = self.chart.sel_indices()
        return (rng[0], rng[1]) if rng else None

    def _apply_edit(self, fn, label):
        bot = self.current
        if not bot or not bot.states:
            messagebox.showinfo(APP_TITLE, "请先选择一个机器人")
            return
        i0, i1 = (0, len(bot.states) - 1)
        rng = self._cur_range()
        if rng:
            i0, i1 = rng
        try:
            fn(bot.states, i0, i1)
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "操作失败：%s" % ex)
            return
        bot.dirty = True
        bot.reload_stats()
        self.load_and_show(bot)
        self._render_rows()
        self.set_status("%s → %s%s" % (label, bot.name,
                                       "（选区 %d 点）" % (i1 - i0 + 1) if rng else "（全段）"))

    def _num(self, entry, name, default=None):
        t = entry.get().strip()
        if not t:
            if default is not None:
                return default
            messagebox.showinfo(APP_TITLE, "请输入%s" % name)
            return None
        try:
            return float(t)
        except Exception:
            messagebox.showinfo(APP_TITLE, "%s 需要是数字" % name)
            return None

    def apply_power_scale(self):
        f = self._num(self.f_power_scale, "功率倍数")
        if f is not None:
            self._apply_edit(lambda st, a, b: scale_power(st, a, b, f), "功率 ×%.2f" % f)

    def apply_target_power(self):
        t = self._num(self.f_target_p, "目标均功率")
        if t is not None:
            self._apply_edit(lambda st, a, b: target_power(st, a, b, t), "均功率→%dW" % t)

    def apply_smooth(self):
        w = self._num(self.f_smooth, "平滑窗口", 5)
        if w is not None:
            self._apply_edit(lambda st, a, b: smooth_power(st, a, b, int(w)), "平滑 %d 点" % int(w))

    def apply_cap(self):
        c = self._num(self.f_cap, "功率上限")
        if c is not None:
            self._apply_edit(lambda st, a, b: cap_power(st, a, b, c), "上限 %dW" % c)

    def apply_speed_scale(self):
        f = self._num(self.f_speed_scale, "速度倍数")
        if f is not None:
            self._apply_edit(lambda st, a, b: scale_speed(st, a, b, f), "显示速度 ×%.2f" % f)

    def apply_target_speed(self):
        t = self._num(self.f_target_s, "目标均速")
        if t is not None:
            self._apply_edit(lambda st, a, b: target_speed(st, a, b, t), "均速→%.1f km/h" % t)

    def apply_playback_speed(self):
        f = self._num(self.f_speed_play, "实际速度倍率")
        if not f or f <= 0:
            return
        bot = self.current
        if not bot:
            return
        if not messagebox.askyesno(
                APP_TITLE,
                "重采样会改变记录点数（%d 点），并按新密度重排 worldTime。\n"
                "这是机器人真实移动速度的唯一控制项。继续？" % len(bot.states)):
            return
        resample(bot, f)
        bot.dirty = True
        bot.reload_stats()
        self.load_and_show(bot)
        self._render_rows()
        self.set_status("实际速度 ×%.2f → %d 点" % (f, len(bot.states)))

    def trim_to_sel(self):
        rng = self._cur_range()
        if not rng:
            messagebox.showinfo(APP_TITLE, "请先在曲线上框选区间")
            return
        bot = self.current
        i0, i1 = rng
        bot.states = bot.states[i0:i1 + 1]
        rebase_times(bot.states)
        bot.dirty = True
        bot.reload_stats()
        self.load_and_show(bot)
        self._render_rows()
        self.set_status("截取 %d 点" % len(bot.states))

    def delete_sel(self):
        rng = self._cur_range()
        if not rng:
            messagebox.showinfo(APP_TITLE, "请先框选要删除的区间")
            return
        bot = self.current
        i0, i1 = rng
        if i1 - i0 + 1 >= len(bot.states) - 10:
            messagebox.showinfo(APP_TITLE, "不能删除几乎全部数据")
            return
        if not messagebox.askyesno(APP_TITLE,
                                   "删除中间段会让机器人位置出现跳跃（轨迹断裂），仍继续？"):
            return
        gap_ms = (bot.states[i1].get("worldTime") or 0) - (bot.states[i0].get("worldTime") or 0)
        removed = i1 - i0 + 1
        del bot.states[i0:i1 + 1]
        for s in bot.states[i0:]:
            wt = s.get("worldTime")
            if wt:
                s.set("worldTime", wt - gap_ms)
        bot.dirty = True
        bot.reload_stats()
        self.load_and_show(bot)
        self._render_rows()
        self.set_status("删除 %d 点（时间已回填 %d ms）" % (removed, gap_ms))

    def revert_current(self):
        if self.current:
            self.current.undo()
            self.load_and_show(self.current)
            self._render_rows()
            self.set_status("已撤销未保存的修改")

    def reload_current(self):
        if self.current:
            self.current.states = None
            self.load_and_show(self.current)
            self._render_rows()
            self.set_status("已从磁盘重载")

    # ================================================== 保存 ============
    def _write_bot(self, bot):
        if not bot.states or bot.outer is None:
            return
        path = bot.path
        bak = path + ".bak"
        if not os.path.exists(bak):
            try:
                shutil.copy2(path, bak)
            except Exception:
                pass
        data = build_ghost(bot.outer, bot.states)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        bot.original = [s.copy() for s in bot.states]
        bot.reload_stats()
        bot.dirty = False
        self._stats_cache.pop(path, None)

    def save_current(self):
        bot = self.current
        if not bot:
            messagebox.showinfo(APP_TITLE, "请先选择一个机器人")
            return
        try:
            self._write_bot(bot)
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "保存失败：%s" % ex)
            return
        self.load_and_show(bot)
        self._render_rows()
        self.set_status("已保存 %s" % os.path.basename(bot.path))

    def save_all(self):
        dirty = [b for b in self.bots if b.dirty]
        if not dirty:
            self.set_status("没有需要保存的修改")
            return
        ok = 0
        for b in dirty:
            try:
                if b.states is not None:
                    self._write_bot(b)
                    ok += 1
            except Exception as ex:
                print("save fail", b.path, ex)
        self._render_rows()
        self.set_status("已保存 %d 个" % ok)

    def save_as(self):
        bot = self.current
        if not bot:
            return
        p = filedialog.asksaveasfilename(defaultextension=".bin", initialfile=bot.name,
                                         filetypes=[("Bot binary", "*.bin")])
        if not p:
            return
        with open(p, "wb") as f:
            f.write(build_ghost(bot.outer, bot.states))
        self.set_status("已导出 %s" % p)

    def export_csv(self):
        bot = self.current
        if not bot:
            return
        p = filedialog.asksaveasfilename(defaultextension=".csv",
                                         initialfile=bot.name.replace(".bin", "") + ".csv",
                                         filetypes=[("CSV", "*.csv")])
        if not p:
            return
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["elapsed_s", "power_w", "speed_kmh", "climbing_m",
                        "worldTime", "roadTime", "roadPosition"])
            for i, s in enumerate(bot.states):
                w.writerow(["%.2f" % bot.times[i], s["power"], "%.2f" % (s["speed"] / 1e6),
                            s["climbing"], s.get("worldTime", 0), s.get("roadTime", 0),
                            s.get("roadPosition", 0)])
        self.set_status("导出 %s" % p)

    # ================================================== 批量 ============
    def _batch_targets(self):
        return list(self.bots) if self.b_apply_all.get() else self._batch_match()

    def _batch_match(self):
        def num(entry):
            t = entry.get().strip()
            if not t:
                return None
            try:
                return float(t)
            except Exception:
                messagebox.showinfo(APP_TITLE, "筛选条件需要数字：%s" % t)
                return None
        min_n = num(self.b_min_n)
        min_dur = num(self.b_min_dur)
        max_p = num(self.b_max_p)
        max_s = num(self.b_max_s)
        max_c = num(self.b_max_c)
        gaps = num(self.b_gaps)
        out = []
        for b in self.bots:
            s = b.stats or {}
            if min_n is not None and s.get("n", 0) >= min_n:
                continue
            if min_dur is not None and s.get("dur", 0) >= min_dur:
                continue
            if max_p is not None and s.get("avg_p", 0) <= max_p:
                continue
            if max_s is not None and s.get("avg_kmh", 0) <= max_s:
                continue
            if max_c is not None and s.get("climb", 0) <= max_c:
                continue
            if gaps is not None and s.get("gaps", 0) < gaps:
                continue
            out.append(b)
        return out

    def batch_preview(self):
        m = self._batch_match()
        self.batch_count.config(text="%d 个" % len(m))
        usable = [str(id(b)) for b in m if str(id(b)) in self.tree.get_children()]
        self.tree.selection_set(usable[:1200])
        t = self.batch_tree
        t.delete(*t.get_children())
        for b in m[:400]:
            s = b.stats or {}
            t.insert("", "end", iid=str(id(b)), values=(
                short_label(b), s.get("n", 0), fmt_dur(s.get("dur", 0)),
                "%d" % round(s.get("avg_p", 0)), "%.1f" % s.get("avg_kmh", 0),
                "%d" % s.get("climb", 0), s.get("gaps", 0)))
        self.batch_hint.config(text="已列出 %d 个（最多显示 400）" % min(len(m), 400))
        self.set_status("匹配 %d 个" % len(m))

    def on_batch_select(self, event=None):
        sel = self.batch_tree.selection()
        if not sel:
            return
        bot = self._bot_by_iid(sel[0])
        if bot is not None:
            self._select_bot(bot)

    def _batch_run(self, fn, label):
        targets = self._batch_targets()
        if not targets:
            messagebox.showinfo(APP_TITLE, "没有匹配的机器人，先设置筛选条件")
            return
        if len(targets) == len(self.bots) and not self.b_apply_all.get():
            if not messagebox.askyesno(APP_TITLE, "将影响全部 %d 个机器人，继续？" % len(targets)):
                return
        ok = 0
        for b in targets:
            try:
                b.load()
                fn(b.states, 0, len(b.states) - 1)
                b.dirty = True
                b.reload_stats()
                self._write_bot(b)
                ok += 1
            except Exception as ex:
                print("batch fail", b.path, ex)
            if ok % 25 == 0:
                self.set_status("%s … %d/%d" % (label, ok, len(targets)))
                self.update()
        self._render_rows()
        if self.current:
            self.load_and_show(self.current)
        if self.batch_tree.get_children():
            self.batch_preview()
        self.set_status("%s 完成：%d/%d" % (label, ok, len(targets)))

    def batch_power_scale(self):
        f = self._num(self.b_power_scale, "功率倍数")
        if f is not None:
            self._batch_run(lambda st, a, b: scale_power(st, a, b, f), "批量功率 ×%.2f" % f)

    def batch_target_power(self):
        t = self._num(self.b_target_p, "目标功率")
        if t is not None:
            self._batch_run(lambda st, a, b: target_power(st, a, b, t), "批量均功率→%dW" % t)

    def batch_smooth(self):
        w = self._num(self.b_smooth, "平滑窗口", 5)
        if w is not None:
            self._batch_run(lambda st, a, b: smooth_power(st, a, b, int(w)), "批量平滑")

    def batch_cap(self):
        c = self._num(self.b_cap, "功率上限")
        if c is not None:
            self._batch_run(lambda st, a, b: cap_power(st, a, b, c), "批量限幅")

    def batch_resample(self):
        f = self._num(self.b_play, "采样倍率")
        if not f or f <= 0:
            return
        targets = self._batch_targets()
        if not targets:
            return
        if not messagebox.askyesno(APP_TITLE,
                                   "将按 ×%.2f 重采样 %d 个机器人（改动点数与轨迹密度），继续？"
                                   % (f, len(targets))):
            return
        ok = 0
        for b in targets:
            try:
                b.load()
                f2 = f
                n0 = len(b.states)
                f2 = max(0.25, min(8.0, f))
                resample(b, f2)
                b.dirty = True
                b.reload_stats()
                self._write_bot(b)
                ok += 1
            except Exception as ex:
                print("resample fail", b.path, ex)
        self._render_rows()
        self.set_status("重采样完成 %d/%d" % (ok, len(targets)))

    def batch_export_csv(self):
        targets = self._batch_targets()
        if not targets:
            messagebox.showinfo(APP_TITLE, "没有匹配的机器人")
            return
        p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="bots_summary.csv",
                                         filetypes=[("CSV", "*.csv")])
        if not p:
            return
        with open(p, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["world", "route", "file", "points", "duration_s", "avg_power",
                        "max_power", "avg_kmh", "climb_m", "gaps", "step_s", "path"])
            for b in targets:
                s = b.stats or {}
                w.writerow([b.world, b.route, b.name, s.get("n"), round(s.get("dur", 0), 1),
                            round(s.get("avg_p", 0), 1), s.get("max_p"),
                            round(s.get("avg_kmh", 0), 2), s.get("climb"), s.get("gaps"),
                            round(s.get("step", 0), 2), b.path])
        self.set_status("导出汇总 %d 行" % len(targets))

    def batch_recycle(self):
        targets = self._batch_targets()
        if not targets:
            messagebox.showinfo(APP_TITLE, "没有匹配的机器人")
            return
        if not messagebox.askyesno(APP_TITLE, "把 %d 个 .bin 移到 storage/bots/_recycled？" % len(targets)):
            return
        dest_root = os.path.join(self.storage, "bots", "_recycled")
        moved = 0
        for b in targets:
            try:
                rel = os.path.relpath(b.path, os.path.join(self.storage, "bots", "ghosts"))
                dest = os.path.join(dest_root, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                if os.path.exists(dest):
                    dest += ".%d" % int(datetime.datetime.now().timestamp())
                shutil.move(b.path, dest)
                moved += 1
            except Exception as ex:
                print("move fail", b.path, ex)
        self.bots = [b for b in self.bots if b not in targets]
        if self.current in targets:
            self.current = None
            self.chart.set_bot(None)
            self.chart_title.config(text="未选择机器人")
            self.chart_stats.config(text="")
        self.apply_filter()
        self.set_status("移入回收目录 %d 个" % moved)

    # ================================================== 车手名单 ========
    def load_riders(self, path=None):
        if not self.storage:
            return
        if not path:
            cands = [os.path.join(self.storage, "bot.txt"),
                     os.path.join(self.storage, "bot_teams.txt")]
            last = prefs_load().get("rider_file")
            if last and os.path.exists(last):
                cands.insert(0, last)
            path = next((p for p in cands if os.path.exists(p)), None)
        if not path or not os.path.exists(path):
            self.rider_path_label.config(text="未找到 bot.txt / bot_teams.txt，可点「加载名单…」手动选")
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                seq = data
            elif isinstance(data, dict):
                seq = data.get("riders") or data.get("bots") or []
            else:
                seq = []
            self._riders = [dict(r) for r in seq]
            self._rider_path = path
            self._riders_dirty = False
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "名单解析失败（%s）：\n%s" % (os.path.basename(path), ex))
            return
        self.rider_path_label.config(text="%s   ·   %d 人" % (os.path.basename(path), len(self._riders)))
        self.rider_dirty_label.config(text="")
        self._render_riders()
        if self._riders:
            self._sel_rider = 0
            self.rider_tree.selection_set("0")
            self._refresh_detail()
        else:
            self._sel_rider = None
            self._refresh_detail()
        self._prefetch_flags()

    def riders_choose_file(self):
        """手动挑选 bot.txt / bot_teams.txt（可指向任意目录的名单文件）。"""
        if self._riders_dirty and not messagebox.askyesno(
                APP_TITLE, "当前名单有未保存的修改，切换文件会丢弃，继续？"):
            return
        cur = self._rider_path or (os.path.join(self.storage, "bot_teams.txt") if self.storage else "")
        init_dir = os.path.dirname(cur) if cur else (self.storage or os.getcwd())
        p = filedialog.askopenfilename(
            title="选择车手名单文件（bot.txt / bot_teams.txt）",
            initialdir=init_dir,
            initialfile=os.path.basename(cur) if cur else "bot_teams.txt",
            filetypes=[("名单文件", "*.txt *.json"), ("JSON", "*.json"), ("文本", "*.txt"), ("所有文件", "*.*")])
        if not p:
            return
        prefs_set("rider_file", p)
        self.load_riders(p)
        if self._riders:
            self.set_status("已加载名单 %s（%d 人）" % (p, len(self._riders)))

    def riders_use_default(self):
        """切回 storage 目录下的默认名单。"""
        if not self.storage:
            return
        prefs_set("rider_file", "")
        self.load_riders()
        self.set_status("已切回默认名单")

    # ---- 国旗 ----
    def _flag_photo(self, iso):
        if iso in self._flag_cache:
            return self._flag_cache[iso]
        ph = None
        if has_flag(iso):
            try:
                from PIL import Image, ImageTk
                im = Image.open(flag_path(iso)).convert("RGBA")
                im = im.resize((FLAG_W, FLAG_H), Image.LANCZOS)
                pad = Image.new("RGBA", (56, 28), (0, 0, 0, 0))
                pad.paste(im, ((56 - FLAG_W) // 2, (28 - FLAG_H) // 2), im)
                ph = ImageTk.PhotoImage(pad, master=self)
            except Exception:
                try:
                    ph = tk.PhotoImage(master=self, file=flag_path(iso))
                except Exception:
                    ph = None
        self._flag_cache[iso] = ph
        return ph

    def _prefetch_flags(self):
        """优先从客户端 flags.wad 本地导出（离线可用），缺失的再联网补。"""
        if not self._riders:
            return
        codes = []
        for r in self._riders:
            iso = country_info(r.get("country_code", 0))[0]
            if iso != "??" and iso not in codes:
                codes.append(iso)
        missing = [c for c in codes if not has_flag(c)]
        if missing:
            self.set_status("从客户端提取国旗…")
            extract_client_flags(self._log)
            self._flag_cache.clear()
            self._render_riders()
            self._refresh_detail()
            missing = [c for c in codes if not has_flag(c)]
        if not missing:
            return
        self.set_status("缺少 %d 面国旗，正在联网补充…" % len(missing))

        def work():
            ok, fail = 0, []
            for iso in missing:
                try:
                    download_flag(iso, size="w80")
                    ok += 1
                except Exception:
                    fail.append(iso)
            try:
                self.after(0, lambda: self._flags_ready(ok, fail))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def _flags_ready(self, ok, fail):
        self._flag_cache.clear()
        self._render_riders()
        self._refresh_detail()
        if ok:
            self.set_status("已补齐 %d 面国旗（存于 tools\\flags）" % ok)
        if fail:
            self._log("国旗下载失败：%s" % ", ".join(fail))

    def _render_riders(self):
        t = self.rider_tree
        t.delete(*t.get_children())
        for i, r in enumerate(self._riders):
            iso = country_info(r.get("country_code", 0))[0]
            t.insert("", "end", iid=str(i), image=self._flag_photo(iso) or "",
                     values=self._rider_values(i, r))

    def _rider_values(self, i, r):
        return (i + 1,
                "男" if r.get("is_male", True) else "女",
                r.get("first_name", ""), r.get("last_name", ""),
                r.get("ride_jersey", ""), r.get("bike_frame", ""))

    def _update_rider_row(self, idx):
        iid = str(idx)
        if not self.rider_tree.exists(iid):
            return
        self.rider_tree.item(iid, values=self._rider_values(idx, self._riders[idx]),
                             image=self._flag_photo(
                                 country_info(self._riders[idx].get("country_code", 0))[0]) or "")

    def _mark_riders_dirty(self):
        self._riders_dirty = True
        self.rider_dirty_label.config(text="● 未保存")

    def riders_sort(self, key):
        if not self._riders:
            return
        rev = getattr(self, "_rider_sort_rev", False)
        if getattr(self, "_rider_sort_key", None) == key:
            rev = not rev
        else:
            rev = False
        self._rider_sort_key, self._rider_sort_rev = key, rev
        keymap = {"country": lambda r: country_info(r.get("country_code", 0))[1],
                  "sex": lambda r: not r.get("is_male", True),
                  "first": lambda r: str(r.get("first_name", "")).lower(),
                  "last": lambda r: str(r.get("last_name", "")).lower(),
                  "jersey": lambda r: r.get("ride_jersey", 0),
                  "frame": lambda r: r.get("bike_frame", 0),
                  "idx": lambda r: 0}
        if key in keymap:
            keyfn = keymap[key]
            if key == "idx":
                return
            keep = self._sel_rider
            self._riders.sort(key=keyfn, reverse=rev)
            self._render_riders()
            self._sel_rider = keep

    def on_rider_select(self, _e=None):
        sel = self.rider_tree.selection()
        if not sel:
            return
        self._sel_rider = int(sel[0])
        self._refresh_detail()

    def on_rider_click(self, e):
        """单击单元格直接原地编辑；国家/性別特殊处理。"""
        if self.rider_tree.identify_region(e.x, e.y) != "cell":
            return
        item = self.rider_tree.identify_row(e.y)
        col = self.rider_tree.identify_column(e.x)
        if not item:
            return
        idx = int(item)
        self._sel_rider = idx
        keymap = {"#2": "is_male", "#3": "first_name",
                  "#4": "last_name", "#5": "ride_jersey", "#6": "bike_frame"}
        key = keymap.get(col)
        if not key:
            return
        if key == "is_male":
            self._riders[idx]["is_male"] = not self._riders[idx].get("is_male", True)
            self._update_rider_row(idx)
            self._mark_riders_dirty()
            self._refresh_detail()
            self.after(30, lambda: self.rider_tree.selection_set(str(idx)))
            return "break"

        bbox = self.rider_tree.bbox(item, col)
        if not bbox:
            return
        x, y, w, h = bbox
        self._open_cell_editor(idx, key, x, y, w, h)
        return "break"

    def _open_cell_editor(self, idx, key, x, y, w, h):
        if self._cell_editor:
            self._cell_editor.destroy()
        cur = self._riders[idx].get(key, "")
        e = tk.Entry(self.rider_tree, font=self.f_num(9), bg=PANEL3, fg=FG,
                     insertbackground=ORANGE2, relief="flat", highlightthickness=1,
                     highlightbackground=ORANGE, highlightcolor=ORANGE, bd=0)
        e.insert(0, str(cur))
        e.place(x=x, y=y, width=max(w, 90), height=h)
        e.focus_set()
        e.select_range(0, "end")
        self._cell_editor = e
        committed = [False]

        def commit(_e=None):
            if committed[0]:
                return
            committed[0] = True
            val = e.get().strip()
            self._commit_cell(idx, key, val)
            try:
                e.destroy()
            except Exception:
                pass
            self._cell_editor = None
        e.bind("<Return>", commit)
        e.bind("<FocusOut>", commit)
        e.bind("<Escape>", lambda ev: (e.destroy(), setattr(self, "_cell_editor", None)))

    def _commit_cell(self, idx, key, val):
        r = self._riders[idx]
        if key == "country_code":
            code = resolve_country(val)
            if code is None:
                messagebox.showinfo(APP_TITLE, "国家码无效：可用 705 / SI / Slovenia")
                return
            r["country_code"] = code
        elif key in ("first_name", "last_name"):
            r[key] = val
        else:
            try:
                r[key] = int(float(val))
            except Exception:
                messagebox.showinfo(APP_TITLE, "%s 需要数字（Zwift 资产 ID）" % key)
                return
        self._update_rider_row(idx)
        self._mark_riders_dirty()
        self._refresh_detail()

    # ---- 详情卡 ----
    def _refresh_detail(self):
        idx = self._sel_rider
        self._syncing = True
        if idx is None or not (0 <= idx < len(self._riders)):
            self.d_name.config(text="未选择车手")
            self.d_sub.config(text="")
            for e in (self.d_first, self.d_last, self.d_country, self.d_jersey,
                      self.d_frame, self.d_wf, self.d_wr):
                e.delete(0, "end")
            self.badge.delete("all")
            self._syncing = False
            return
        r = self._riders[idx]
        code = r.get("country_code", 0)
        iso, name = country_info(code)
        self.d_name.config(text=("%s %s" % (r.get("first_name", ""), r.get("last_name", ""))).strip())
        self.d_sub.config(text="第 %d 位 · %s %s · %d" % (idx + 1, iso, name, code))
        for e, key in ((self.d_first, "first_name"), (self.d_last, "last_name"),
                       (self.d_jersey, "ride_jersey"), (self.d_frame, "bike_frame"),
                       (self.d_wf, "bike_wheel_front"), (self.d_wr, "bike_wheel_rear")):
            e.delete(0, "end")
            e.insert(0, str(r.get(key, "")))
        self.d_country.configure(text="%s / %d  ▾" % (iso, code))
        # 徽章：真实国旗 + 国家码
        self.badge.delete("all")
        self.badge.create_polygon(round_pts(72, 46, 8), fill=PANEL3, outline=LINE)
        ph = self._flag_photo(iso)
        if ph is not None:
            self.badge.create_image(36, 18, image=ph)
        else:
            self.badge.create_text(36, 18, text=iso, fill=FG,
                                   font=(self.FONT_NUM, 15, "bold"))
        self.badge.create_text(36, 37, text=iso, fill=DIM, font=(self.FONT_NUM, 7))
        m = r.get("is_male", True)
        self.g_male.set_kind("selected" if m else "secondary")
        self.g_female.set_kind("secondary" if m else "selected")
        self._syncing = False

    def commit_detail(self):
        if self._syncing or self._sel_rider is None:
            return
        idx = self._sel_rider
        r = self._riders[idx]
        r["first_name"] = self.d_first.get().strip()
        r["last_name"] = self.d_last.get().strip()
        for e, key in ((self.d_jersey, "ride_jersey"), (self.d_frame, "bike_frame"),
                       (self.d_wf, "bike_wheel_front"), (self.d_wr, "bike_wheel_rear")):
            t = e.get().strip()
            if t:
                try:
                    r[key] = int(float(t))
                except Exception:
                    pass
        self._update_rider_row(idx)
        self._mark_riders_dirty()

    def set_gender(self, male):
        if self._sel_rider is None:
            return
        self._riders[self._sel_rider]["is_male"] = male
        self._update_rider_row(self._sel_rider)
        self._mark_riders_dirty()
        self._refresh_detail()

    # ---- 车库（装备可视化） ----
    GEAR_FIELDS = {"frame": ("bike_frame",), "wheel": ("bike_wheel_front", "bike_wheel_rear"),
                   "jersey": ("ride_jersey",), "helmet": ("ride_helmet_type",),
                   "glasses": ("glasses_type",), "shoes": ("ride_shoes_type",),
                   "socks": ("ride_socks_type",)}

    def _gear_db(self):
        if getattr(self, "_gear", None) is None:
            try:
                import gear_db
            except Exception as ex:
                messagebox.showerror(APP_TITLE, "缺少 gear_db.py / zwift_assets.py：%s" % ex)
                return None
            self._gear = gear_db.GearDB(SCRIPT_DIR, progress=self._gear_progress)
            if self._gear.error:
                messagebox.showerror(APP_TITLE, self._gear.error)
                return None
        return self._gear

    # ---- 打开车库：自动扫描客户端资源（不卡界面） ----
    def _gear_progress(self, msg):
        splash = getattr(self, "_scan_splash", None)
        if splash is not None:
            try:
                splash.msg.config(text=msg)
            except Exception:
                pass
        self.set_status(msg)

    def open_garage(self):
        if self._sel_rider is None or not (0 <= self._sel_rider < len(self._riders)):
            messagebox.showinfo(APP_TITLE, "先在名单里选中一位车手")
            return
        if getattr(self, "_gear", None) is not None:
            self._open_garage_window()
            return
        self._start_gear_scan()

    def _start_gear_scan(self):
        try:
            import gear_db, zwift_assets
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "缺少 gear_db.py / zwift_assets.py：%s" % ex)
            return
        root = zwift_assets.find_zwift_root()
        sp = tk.Toplevel(self)
        sp.title("扫描客户端资源")
        sp.configure(bg=BG2)
        sp.transient(self)
        sp.resizable(False, False)
        wdt, hgt = 420, 132
        sp.geometry("%dx%d+%d+%d" % (wdt, hgt,
                                     self.winfo_rootx() + (self.winfo_width() - wdt) // 2,
                                     self.winfo_rooty() + (self.winfo_height() - hgt) // 3))
        tk.Label(sp, text="正在自动加载 Zwift 客户端资源", bg=BG2, fg=FG,
                 font=self.f_ui(10, True)).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(sp, text=(root or "未找到客户端目录，将使用默认路径 D:\\Zwift"),
                 bg=BG2, fg=DIM, font=self.f_ui(8)).pack(anchor="w", padx=16)
        msg = tk.Label(sp, text="读取 assets 下 wad / data 下缩略图…", bg=BG2, fg=SUB,
                       font=self.f_ui(8), wraplength=380, justify="left")
        msg.pack(anchor="w", padx=16, pady=(6, 0))
        bar = ttk.Progressbar(sp, mode="indeterminate", length=388)
        bar.pack(padx=16, pady=10)
        bar.start(12)
        sp.msg = msg
        sp.bar = bar
        sp.root_path = root
        self._scan_splash = sp
        self._gear_progress("正在扫描客户端资源…")

        def work():
            err = None
            db = None
            try:
                db = gear_db.GearDB(SCRIPT_DIR, progress=lambda m: self.after(
                    0, lambda: self._gear_progress(m)))
            except Exception as ex:
                err = ex
            self.after(0, lambda: self._scan_finished(db, err))

        threading.Thread(target=work, daemon=True).start()

    def _scan_finished(self, db, err):
        sp = getattr(self, "_scan_splash", None)
        if sp is not None:
            try:
                sp.bar.stop()
                sp.destroy()
            except Exception:
                pass
            self._scan_splash = None
        if err is not None or db is None:
            messagebox.showerror(APP_TITLE, "扫描失败：%s" % err)
            return
        if db.error:
            messagebox.showerror(APP_TITLE, db.error)
            return
        self._gear = db
        n = len(getattr(db.store, "index", {}) or {})
        self._log("已扫描客户端资源：索引 %d 条，装备来源 %s" % (n, db.assets_root))
        self.set_status("资源就绪（%d 条索引），打开车库…" % n)
        self._open_garage_window()

    def _open_garage_window(self):
        db = getattr(self, "_gear", None)
        if db is None:
            return
        try:
            from gear_ui import GarageWindow
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "缺少 gear_ui.py：%s" % ex)
            return
        if self._sel_rider is None or not (0 <= self._sel_rider < len(self._riders)):
            return
        r = self._riders[self._sel_rider]
        iso, cname = country_info(r.get("country_code", 0))
        label = "%s %s · %s %s" % (r.get("first_name", ""), r.get("last_name", ""), iso, cname)
        self.set_status("打开车库…")
        GarageWindow(self, db, r, on_apply=self.apply_gear, rider_label=label)
        self.set_status("车库已打开")

    def apply_gear(self, cat, item):
        idx = self._sel_rider
        if idx is None:
            return
        fields = self.GEAR_FIELDS.get(cat, ())
        for f in fields:
            self._riders[idx][f] = item["id"]
        self._update_rider_row(idx)
        self._mark_riders_dirty()
        self._refresh_detail()
        self._log("车手 #%d 装备 → %s（%s）" % (idx + 1, item["name"], item["id"]))
        self.set_status("已应用：%s" % item["name"])

    # ---- 名单批量 ----
    def riders_add(self):
        base = dict(self._riders[self._sel_rider]) if self._sel_rider is not None \
            and self._sel_rider < len(self._riders) else {
                "country_code": 705, "is_male": True, "first_name": "New",
                "last_name": "Rider", "ride_jersey": 1751349769,
                "bike_frame": 3628259811, "bike_wheel_front": 2223270801,
                "bike_wheel_rear": 3835575171}
        base["first_name"] = "New"
        base["last_name"] = "Rider %d" % (len(self._riders) + 1)
        self._riders.append(base)
        self._render_riders()
        self._sel_rider = len(self._riders) - 1
        self.rider_tree.selection_set(str(self._sel_rider))
        self.rider_tree.see(str(self._sel_rider))
        self._refresh_detail()
        self._mark_riders_dirty()

    def riders_duplicate(self):
        sel = [int(i) for i in self.rider_tree.selection()] or (
            [self._sel_rider] if self._sel_rider is not None else [])
        for i in sel:
            self._riders.append(dict(self._riders[i]))
        self._render_riders()
        self._mark_riders_dirty()
        self.set_status("复制 %d 位" % len(sel))

    def riders_delete(self):
        sel = sorted((int(i) for i in self.rider_tree.selection()), reverse=True)
        if not sel:
            return
        if not messagebox.askyesno(APP_TITLE, "删除选中 %d 位车手？" % len(sel)):
            return
        for i in sel:
            del self._riders[i]
        self._render_riders()
        self._sel_rider = min(len(self._riders) - 1, self._sel_rider or 0) if self._riders else None
        if self._sel_rider is not None:
            self.rider_tree.selection_set(str(self._sel_rider))
        self._refresh_detail()
        self._mark_riders_dirty()

    def riders_add_suffix(self):
        suf = self.r_suffix.get().strip()
        if not suf:
            return
        sel = [int(i) for i in self.rider_tree.selection()]
        targets = sel if sel else range(len(self._riders))
        for i in targets:
            last = str(self._riders[i].get("last_name", ""))
            if suf not in last:
                self._riders[i]["last_name"] = (last + " " + suf).strip()
        self._render_riders()
        self._mark_riders_dirty()
        self.set_status("后缀「%s」应用到 %d 位" % (suf, len(list(targets))))

    def riders_pick_country(self):
        """旗帜列表选择国家，写入选中的行（没选行就作用于全部）。"""
        sel = [int(i) for i in self.rider_tree.selection()]
        targets = sel if sel else list(range(len(self._riders)))
        if not targets:
            messagebox.showinfo(APP_TITLE, "车手名单是空的")
            return
        cur = self._riders[targets[0]].get("country_code", 0)

        def picked(code, iso, name):
            for i in targets:
                if 0 <= i < len(self._riders):
                    self._riders[i]["country_code"] = int(code)
            self._render_riders()
            self._refresh_detail()
            self._mark_riders_dirty()
            self.set_status("国家改为 %s（%s），%d 位" % (name, iso, len(targets)))

        CountryPicker(self, self, picked, current=cur)

    def riders_set_country(self):
        code = resolve_country(self.r_country.get())
        if code is None:
            messagebox.showinfo(APP_TITLE, "国家无效：可填 705 / SI / Slovenia")
            return
        sel = [int(i) for i in self.rider_tree.selection()]
        targets = sel if sel else range(len(self._riders))
        for i in targets:
            self._riders[i]["country_code"] = code
        self._render_riders()
        self._refresh_detail()
        self._mark_riders_dirty()
        self.set_status("国家统一为 %s，%d 位" % (country_info(code)[1], len(list(targets))))

    def riders_unify_equipment(self):
        if self._sel_rider is None or self._sel_rider >= len(self._riders):
            messagebox.showinfo(APP_TITLE, "先选中一位作为装备模板")
            return
        src = self._riders[self._sel_rider]
        if not messagebox.askyesno(APP_TITLE,
                                   "把所有车手的骑行服/车架/轮组统一为「%s %s」？"
                                   % (src.get("first_name", ""), src.get("last_name", ""))):
            return
        for r in self._riders:
            for k in ("ride_jersey", "bike_frame", "bike_wheel_front", "bike_wheel_rear"):
                if k in src:
                    r[k] = src[k]
        self._render_riders()
        self._mark_riders_dirty()
        self.set_status("装备已统一")

    def save_riders(self, path=None):
        """直接写当前绑定文件；传 path 则写指定路径（另存）。"""
        if not self._riders:
            return False
        path = path or self._rider_path or os.path.join(self.storage, "bot.txt")
        try:
            if os.path.exists(path) and not os.path.exists(path + ".bak"):
                shutil.copy2(path, path + ".bak")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"riders": self._riders}, f, ensure_ascii=False, indent=2)
            self._riders_dirty = False
            self._rider_path = path
            self.rider_dirty_label.config(text="已保存")
            self.rider_path_label.config(text="%s   ·   %d 人"
                                         % (os.path.basename(path), len(self._riders)))
            self.set_status("名单已写入 %s" % path)
            return True
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "保存失败：%s" % ex)
            return False

    def save_riders_as(self):
        """另存：弹保存对话框，自己选目录和文件名。"""
        if not self._riders:
            return
        cur = self._rider_path or os.path.join(self.storage, "bot_teams.txt")
        name = os.path.basename(cur) or "bot_teams.txt"
        p = filedialog.asksaveasfilename(
            title="名单保存到…（可自己选目录与文件名）",
            initialdir=os.path.dirname(cur) or (self.storage or os.getcwd()),
            initialfile=name,
            defaultextension=".txt",
            filetypes=[("名单文件", "*.txt"), ("JSON", "*.json"), ("所有文件", "*.*")])
        if not p:
            return
        if self.save_riders(p):
            prefs_set("rider_file", p)
            self.set_status("已另存为 %s" % p)

    def export_riders_json(self):
        if not self._riders:
            return
        p = filedialog.asksaveasfilename(defaultextension=".json", initialfile="bot_riders.json",
                                         filetypes=[("JSON", "*.json")])
        if not p:
            return
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"riders": self._riders}, f, ensure_ascii=False, indent=2)
        self.set_status("导出 %s" % p)

    # ================================================== 设置 / 工具 =====
    def _mult_path(self):
        return os.path.join(self.storage, "enable_bots.txt") if self.storage else ""

    def load_multiplier(self):
        p = self._mult_path()
        if p and os.path.exists(p):
            try:
                v = open(p, encoding="utf-8").read().strip()
                self.mult_entry.delete(0, "end")
                self.mult_entry.insert(0, v)
                self.mult_state.config(text="当前 %s 倍" % v)
            except Exception:
                pass
        else:
            self.mult_state.config(text="未启用")

    def write_multiplier(self):
        p = self._mult_path()
        if not p:
            return
        v = self.mult_entry.get().strip()
        if not v.isdigit():
            messagebox.showinfo(APP_TITLE, "倍数需要整数")
            return
        with open(p, "w", encoding="utf-8") as f:
            f.write(v)
        self.mult_state.config(text="当前 %s 倍" % v)
        self.set_status("enable_bots.txt = %s" % v)

    def disable_bots(self):
        p = self._mult_path()
        if not p or not os.path.exists(p):
            self.set_status("enable_bots.txt 不存在，机器人已关闭")
            return
        if not messagebox.askyesno(APP_TITLE, "删除 enable_bots.txt 关闭机器人？"):
            return
        os.remove(p)
        self.mult_state.config(text="未启用")
        self.set_status("机器人已关闭")

    def tools_welcome(self):
        """首次扫描完成后，在输出区放一段不会误导的说明。"""
        if getattr(self, "_welcome_done", False):
            return
        self._welcome_done = True
        self.tools_log.delete("1.0", "end")
        for line in (
            "数据目录：%s" % self.storage,
            "已载入 %d 个机器人（列表按「世界号 · 记录时间」显示）" % len(self.bots),
            "格式说明：.bin 是 udp_node_msgs.Ghost（player_id + 每点 worldTime、功率、速度、"
            "爬升、坐标等）。",
            "编辑只动功率、速度、爬升、点数，其余字段原样写回，不会破坏机器人的位置数据。",
            "快捷键：F5 重新扫描 · Ctrl+S 保存当前 · 保存前自动生成同名 .bak",
        ):
            self.tools_log.insert("end", line + "\n")

    def _log(self, text):
        self.tools_log.insert("end", text + "\n")
        self.tools_log.see("end")
        self.update_idletasks()

    def audit_bots(self):
        self.tools_log.delete("1.0", "end")
        short = [b for b in self.bots if (b.stats or {}).get("n", 0) < 200]
        gappy = [b for b in self.bots if (b.stats or {}).get("gaps", 0) > 1]
        self._log("机器人 %d 个 · 过短 %d · 断档 %d" % (len(self.bots), len(short), len(gappy)))
        for b in (short + gappy)[:24]:
            self._log("  %s / %s / %s" % (b.world, b.route, b.name))
        self.set_status("体检完成：过短 %d，断档 %d" % (len(short), len(gappy)))

    def purge_short(self):
        short = [b for b in self.bots if (b.stats or {}).get("n", 0) < 200]
        if not short:
            messagebox.showinfo(APP_TITLE, "没有过短机器人")
            return
        if not messagebox.askyesno(APP_TITLE, "把 %d 个过短机器人移到 _recycled_short？" % len(short)):
            return
        dest_root = os.path.join(self.storage, "bots", "_recycled_short")
        cnt = 0
        for b in short:
            try:
                rel = os.path.relpath(b.path, os.path.join(self.storage, "bots", "ghosts"))
                dest = os.path.join(dest_root, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(b.path, dest)
                cnt += 1
            except Exception:
                pass
        self.bots = [b for b in self.bots if b not in short]
        self.apply_filter()
        self.set_status("移出 %d 个" % cnt)

    def backup_storage(self):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        p = os.path.join(self.storage, "backendup_%s.zip" % stamp)
        self.set_status("打包备份中…")
        try:
            with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
                for base, _d, files in os.walk(self.storage):
                    for fn in files:
                        if fn.endswith(".bak"):
                            continue
                        full = os.path.join(base, fn)
                        z.write(full, os.path.relpath(full, self.storage))
            self.set_status("备份完成 %s（%.1f MB）" % (os.path.basename(p),
                                                     os.path.getsize(p) / 1e6))
        except Exception as ex:
            messagebox.showerror(APP_TITLE, "备份失败：%s" % ex)


# ==================================================== 编辑算法 ==========
def scale_power(states, a, b, f):
    for i in range(a, b + 1):
        states[i]["power"] = max(0, int(round(states[i]["power"] * f)))


def target_power(states, a, b, target):
    cur = sum(states[i]["power"] for i in range(a, b + 1)) / float(b - a + 1)
    if cur > 0:
        scale_power(states, a, b, target / cur)


def cap_power(states, a, b, cap):
    for i in range(a, b + 1):
        if states[i]["power"] > cap:
            states[i]["power"] = int(round(cap))


def smooth_power(states, a, b, win):
    win = max(1, int(win))
    if win <= 1:
        return
    seg = [states[i]["power"] for i in range(a, b + 1)]
    n = len(seg)
    half = win // 2
    for k, i in enumerate(range(a, b + 1)):
        lo, hi = max(0, k - half), min(n, k + half + 1)
        states[i]["power"] = max(0, int(round(sum(seg[lo:hi]) / float(hi - lo))))


def scale_speed(states, a, b, f):
    for i in range(a, b + 1):
        states[i]["speed"] = max(0, int(round(states[i]["speed"] * f)))


def target_speed(states, a, b, kmh):
    cur = sum(states[i]["speed"] for i in range(a, b + 1)) / float(b - a + 1) / 1e6
    if cur > 0:
        scale_speed(states, a, b, kmh / cur)


def rebase_times(states):
    """按 worldTime 重新计算总时长，写入末点 time 字段（不影响轨迹坐标）。"""
    if not states:
        return
    wt0 = states[0].get("worldTime")
    wt1 = states[-1].get("worldTime")
    if wt0 and wt1 and wt1 > wt0:
        states[-1].set("time", int(round((wt1 - wt0) / 1000.0)))


class CountryPicker(tk.Toplevel):
    """Zwift 风格的「国家 / 地区」选择面板：旗帜 + 国名，可搜索、可滚动。"""

    ROW = 46

    def __init__(self, master, app, on_pick, current=None):
        super().__init__(master)
        self.app = app
        self.on_pick = on_pick
        self.current = current
        self.configure(bg=BG)
        self.title("国家 / 地区")
        self.geometry("460x660")
        self.transient(master)
        self.resizable(False, False)
        top = self.winfo_toplevel()
        try:
            self.geometry("+%d+%d" % (top.winfo_rootx() + 320, top.winfo_rooty() + 120))
        except Exception:
            pass

        hd = tk.Frame(self, bg=BG2, height=54)
        hd.pack(fill="x")
        hd.pack_propagate(False)
        tk.Label(hd, text="国 家 / 地 区", bg=BG2, fg=FG,
                 font=("Segoe UI", 11, "bold")).pack(side="left", padx=14)
        self.count_lb = tk.Label(hd, text="", bg=BG2, fg=DIM, font=("Segoe UI", 8))
        self.count_lb.pack(side="right", padx=14)

        sw = tk.Frame(self, bg=BG2)
        sw.pack(fill="x", padx=10, pady=(8, 8))
        self.q = tk.Entry(sw, bg=PANEL, fg=FG, insertbackground=ORANGE2, relief="flat",
                          bd=0, highlightthickness=1, highlightbackground=LINE,
                          highlightcolor=ORANGE, font=("Segoe UI", 10))
        self.q.pack(fill="x", ipady=6, padx=2)
        self.q.bind("<KeyRelease>", lambda e: self._rebuild())

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.cv = tk.Canvas(body, bg=BG, highlightthickness=0)
        vs = ttk.Scrollbar(body, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=vs.set)
        vs.pack(side="right", fill="y")
        self.cv.pack(side="left", fill="both", expand=True)
        self.cv.bind("<Button-1>", self._click)
        self.cv.bind("<MouseWheel>", lambda e: self.cv.yview_scroll(-1 * (e.delta // 120), "units"))

        self._all = sorted(((v[1], v[0], k) for k, v in COUNTRY.items()), key=lambda t: t[0].lower())
        self._rows = self._all
        self._ph = []
        self._rebuild()
        self.bind("<Escape>", lambda e: self.destroy())
        self.q.focus_set()

    def _rebuild(self):
        text = self.q.get().strip().lower()
        if text:
            rows = [t for t in self._all if text in t[0].lower() or text == t[1].lower()
                    or text in str(t[2]) or text in t[1].lower()]
        else:
            rows = self._all
        self._rows = rows
        self.count_lb.configure(text="%d / %d" % (len(rows), len(self._all)))
        cv = self.cv
        cv.delete("all")
        self._ph = []
        for i, (name, iso, code) in enumerate(rows):
            y0 = i * self.ROW
            bg = "#1a222b" if i % 2 == 0 else "#151c24"
            sel = (self.current is not None and int(code) == int(self.current))
            cv.create_rectangle(0, y0, 4000, y0 + self.ROW, fill=bg, outline="")
            if sel:
                cv.create_rectangle(0, y0, 4, y0 + self.ROW, fill=ORANGE, outline="")
            ph = self.app._flag_photo(iso)
            if ph is not None:
                self._ph.append(ph)
                cv.create_image(18, y0 + self.ROW // 2, image=ph, anchor="w")
            else:
                cv.create_rectangle(18, y0 + 10, 74, y0 + 30, fill="#2a333d", outline="")
            cv.create_text(86, y0 + self.ROW // 2, text=name, anchor="w", fill=FG,
                           font=("Segoe UI", 11, "bold"))
            cv.create_text(330, y0 + self.ROW // 2, text="%s" % iso, anchor="w",
                           fill=SUB if sel else DIM, font=("Segoe UI", 8))
            cv.create_text(378, y0 + self.ROW // 2, text="%d" % code, anchor="w",
                           fill=SUB if sel else DIM, font=("Segoe UI", 8))
            cv.create_line(0, y0 + self.ROW, 4000, y0 + self.ROW, fill="#121a22")
        cv.configure(scrollregion=(0, 0, 4000, max(1, len(rows) * self.ROW)))
        cv.yview_moveto(0)

    def _click(self, e):
        if not self._rows:
            return
        idx = int(self.cv.canvasy(e.y) // self.ROW)
        if idx < 0 or idx >= len(self._rows):
            return
        name, iso, code = self._rows[idx]
        self.on_pick(int(code), iso, name)
        self.destroy()


def resample(bot, factor):
    """factor>1 抽稀（更快），factor<1 加密（更慢）。"""
    states = bot.states
    step_ms = bot.stats.get("step", 3.0) * 1000.0
    if factor >= 1.0:
        k = max(1, int(round(factor)))
        if k == 1:
            return
        k = min(k, 8)
        bot.states = [s.copy() for s in states[::k]]
    else:
        k = max(1, min(8, int(round(1.0 / factor))))
        new = []
        for s in states:
            for j in range(k):
                cp = s.copy()
                wt = cp.get("worldTime")
                if wt:
                    cp.set("worldTime", wt + int(j * step_ms / k))
                new.append(cp)
        bot.states = new
    rebase_times(bot.states)


def _hsl(h, s, l):
    c = (1 - abs(2 * l - 1)) * s
    x = c * (1 - abs((h / 60.0) % 2 - 1))
    m = l - c / 2
    r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h // 60) % 6]
    return "#%02x%02x%02x" % (int((r + m) * 255), int((g + m) * 255), int((b + m) * 255))


def _log_crash(tb):
    """把异常写进 tools\\_bot_studio_error.log，双击运行也能留证据。"""
    try:
        with open(os.path.join(SCRIPT_DIR, "_bot_studio_error.log"), "a", encoding="utf-8") as f:
            f.write("[%s]\n%s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tb))
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser(description="Zoffline 机器人可视化编辑器")
    ap.add_argument("--storage", help="zoffline storage 目录")
    args = ap.parse_args()
    sys.excepthook = lambda t, v, tb: (
        _log_crash("".join(traceback.format_exception(t, v, tb))), sys.__excepthook__(t, v, tb))
    try:
        app = App(args.storage)

        def _cb(exc, val, tb):
            text = "".join(traceback.format_exception(exc, val, tb))
            _log_crash(text)
            print(text, file=sys.stderr)
        app.report_callback_exception = _cb
        # 首帧兜底：确保窗口真的可见（有些环境首次 map 后不重绘）
        app.after(120, lambda: (app.update_idletasks(), app.deiconify(), app.lift()))
        app.mainloop()
    except Exception:
        _log_crash(traceback.format_exc())
        traceback.print_exc()
        try:
            messagebox.showerror(APP_TITLE, traceback.format_exc()[-1500:])
        except Exception:
            pass


if __name__ == "__main__":
    main()




