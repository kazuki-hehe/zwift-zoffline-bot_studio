# -*- coding: utf-8 -*-
"""zwift_3d —— 用 Zwift 客户端自带的 .gde 网格 + .ztx 贴图做实时 3D 预览。

.gde 结构（逆向所得，客户端 bikes/Humans 下通用）：
  - 文件由若干「块」串联：24 字节块头 {u32 索引起点, 0, 0, u32 索引数量, 0, 3}
  - 紧跟 u16 索引数组（**三角带 strip**，奇偶三角形顶点顺序交替）
  - 索引之后按 16 字节对齐，是该块的顶点数组，**每顶点 36 字节**：
        float3 位置 | u32(-1) | float2 UV | u16×6（第二套 UV / 打包法线）
  - 顶点数量 = (下一个块头 / 文件尾 - 顶点起点) // 36
  - 贴图路径以字符串形式写在文件头附近（.htx 名，磁盘上是同名 .ztx）
"""
import os
import re

import numpy as np
from PIL import Image, ImageChops, ImageDraw

VERT_DTYPE = np.dtype({
    "names": ["pos", "w", "uv", "t"],
    "formats": [("<f4", (3,)), "<u4", ("<f4", (2,)), ("<u2", (6,))],
    "offsets": [0, 12, 16, 24],
    "itemsize": 36,
})

_FALLBACK = (170, 170, 175)


def _norm(s):
    return re.sub(r"[^0-9a-z]", "", (s or "").lower())


# ---------------------------------------------------------------- gde 解析
def _scan_headers(raw):
    """找出每个子网格的索引描述块 {u32 数据起点, 0, 0, u32 数量, 0, 3}。"""
    n = len(raw)
    u = np.frombuffer(raw[:n // 4 * 4], dtype="<u4")
    if len(u) < 8:
        return []
    a, b, c, d, e, f = (u[0:-5], u[1:-4], u[2:-3], u[3:-2], u[4:-1], u[5:])
    ok = (b == 0) & (c == 0) & (e == 0) & (f == 3) & (a > 64) & (a < n) & (d > 0) & (d * 2 < n)
    idx = np.nonzero(ok)[0]
    out = []
    for i in idx:
        start = int(u[i])
        cnt = int(u[i + 3])
        if start + cnt * 2 > n:
            continue
        off = int(i) * 4
        if out and off - out[-1][0] < 48:
            continue
        out.append((off, start, cnt))
    return out


def _mesh_record(raw, istart):
    """给定索引数据起点，找到子网格描述记录，返回 (顶点起点, 顶点数)。"""
    n = len(raw)
    u = np.frombuffer(raw[:n // 4 * 4], dtype="<u4")
    for delta in (64, 48, 32, 80):
        target = istart - delta
        if target <= 0:
            continue
        hit = np.nonzero(u == target)[0]
        for i in hit:
            p = i * 4
            if p + 0x40 > n:
                continue
            voff = int(u[(p + 0x28) // 4])
            vcnt = int(u[(p + 0x3c) // 4])
            if 0 < voff < n and 3 <= vcnt <= 40000 and voff + 36 * vcnt <= n:
                return voff, vcnt
    return 0, 0



def _parse_tex_paths(raw):
    seen = []
    for m in re.finditer(rb"[ -~]{8,}\.htx", raw[:40000]):
        s = m.group().decode("latin1")
        if "_d" in s.lower() or "diffuse" in s.lower():
            if s not in seen:
                seen.append(s)
    if not seen:
        for m in re.finditer(rb"[ -~]{8,}\.htx", raw[:40000]):
            seen.append(m.group().decode("latin1"))
            break
    return seen


def parse_gde(path):
    """返回 {verts, uv, tris, tex}；解析失败返回 None。"""
    try:
        raw = open(path, "rb").read()
    except Exception:
        return None
    if len(raw) < 4096:
        return None
    hdrs = _scan_headers(raw)
    if not hdrs:
        return None
    verts, uvs, tris = [], [], []
    vbase = 0
    for (hoff, istart, icnt) in hdrs:
        voff, vcnt = _mesh_record(raw, istart)
        if not vcnt:
            continue
        arr = np.frombuffer(raw, dtype=VERT_DTYPE, count=vcnt, offset=voff)
        I = np.frombuffer(raw, dtype="<u2", count=icnt, offset=istart).astype(np.int64)
        if I.max() >= vcnt or len(I) < 3:
            continue
        a, b, c = I[0:-2], I[1:-1], I[2:]
        T = np.stack([a, b, c], 1)
        flip = (np.arange(len(T)) % 2) == 1
        T[flip] = T[flip][:, [1, 0, 2]]
        P = arr["pos"].astype(np.float64)
        bad = (T[:, 0] == T[:, 1]) | (T[:, 1] == T[:, 2]) | (T[:, 0] == T[:, 2])
        T = T[~bad]
        if len(T) == 0:
            continue
        p0, p1, p2 = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
        area = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
        keep = area > 1e-7
        T = T[keep]
        if len(T) == 0:
            continue
        verts.append(P)
        uvs.append(arr["uv"].astype(np.float64))
        tris.append(T + vbase)
        vbase += vcnt
    if not tris:
        return None
    texs = _parse_tex_paths(raw)
    return {
        "verts": np.vstack(verts),
        "uv": np.vstack(uvs),
        "tris": np.vstack(tris),
        "texs": texs,
        "folder": os.path.basename(os.path.dirname(path)),
        "path": path,
    }


# ---------------------------------------------------------------- 贴图
# 解码一张 1024×1024 的 .ztx（hqx 压缩 → PIL）要 700 ms 左右，而同一张贴图每次开窗都会重解。
# 这里把解码结果落成 PNG 存进 gear_cache\tex，按 路径+大小+修改时间 命名；命中后 ~8 ms。
_TEX_CACHE = {}
_TEX_LRU_MAX = 8
_TEX_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gear_cache", "tex")


def _tex_disk_file(ztx_path):
    try:
        st = os.stat(ztx_path)
    except Exception:
        return ""
    raw = "%s|%d|%d" % (os.path.abspath(ztx_path), st.st_size, int(st.st_mtime))
    import hashlib
    h = hashlib.md5(raw.encode("utf-8")).hexdigest()[:20]
    return os.path.join(_TEX_DIR, h + ".png")


def _tex_from_disk(png):
    try:
        im = Image.open(png)
        im.load()
        return np.asarray(im.convert("RGB"))
    except Exception:
        return None


def _resolve_tex(rel, data_root):
    rel = (rel or "").replace("/", "\\")
    cands = [rel]
    if rel.lower().endswith(".htx"):
        cands.append(rel[:-4] + ".ztx")
        cands.append(rel[:-4] + "_D.ztx")
    base = os.path.basename(rel)
    cands.append(os.path.join("bikes", base))
    for c in cands:
        p = os.path.join(data_root, c)
        if os.path.exists(p):
            return p
    # 同目录同名 ztx 兜底
    return ""


def load_texture(rel, data_root):
    """返回 (H,W,3) uint8 数组或 None；解码结果落盘缓存，重复开窗不再重解。"""
    key = (rel.lower(), data_root)
    if key in _TEX_CACHE:
        _TEX_CACHE[key] = _TEX_CACHE.pop(key)          # 命中即提到最近使用
        return _TEX_CACHE[key]
    arr = None
    try:
        import zwift_assets as za
        p = _resolve_tex(rel, data_root)
        if p:
            disk = _tex_disk_file(p)
            if disk and os.path.exists(disk):
                arr = _tex_from_disk(disk)
            if arr is None:
                raw = open(p, "rb").read()
                tgax = za.ztx_to_tgax(raw)
                try:
                    arr = za.tgax_to_array(tgax)       # numpy 批量解 DXT，快得多
                except Exception:
                    arr = np.asarray(za.tgax_to_image(tgax).convert("RGB"))
                if disk:
                    try:
                        os.makedirs(_TEX_DIR, exist_ok=True)
                        Image.fromarray(arr, "RGB").save(disk, compress_level=1)
                    except Exception:
                        pass
    except Exception:
        arr = None
    _TEX_CACHE[key] = arr
    while len(_TEX_CACHE) > _TEX_LRU_MAX:
        _TEX_CACHE.pop(next(iter(_TEX_CACHE)))
    return arr


def sample_face_colors(scene, data_root):
    tex = load_texture(scene["tex"], data_root)
    tris = scene["tris"]
    if tex is None:
        n = len(tris)
        scene["fcol"] = np.repeat(np.array([_FALLBACK], dtype=np.float64), n, 0)
        return scene
    h, w = tex.shape[:2]
    uv = scene["uv"][tris].mean(1)
    px = np.clip(((uv[:, 0] % 1.0) * (w - 1)), 0, w - 1).astype(np.int32)
    py = np.clip(((uv[:, 1] % 1.0) * (h - 1)), 0, h - 1).astype(np.int32)
    # 取 3×3 均值，避免单点噪声
    cols = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cols.append(tex[np.clip(py + dy, 0, h - 1), np.clip(px + dx, 0, w - 1)])
    scene["fcol"] = np.mean(cols, axis=0).astype(np.float64)
    return scene


# ---------------------------------------------------------------- 场景
_SCENE_CACHE = {}
_MODEL_DIR_CACHE = {}


def find_model_dir(kind, key, data_root):
    """按缩略图键（frame_xxx / wheel_xxx）在客户端里找模型目录。"""
    base = {"frame": os.path.join(data_root, "bikes", "Frames"),
            "wheel": os.path.join(data_root, "bikes", "Wheels")}.get(kind)
    if not base or not os.path.isdir(base):
        return ""
    ck = (kind, key, data_root)
    if ck in _MODEL_DIR_CACHE:
        return _MODEL_DIR_CACHE[ck]
    want = _norm(key.split("_", 1)[1] if "_" in key else key)
    best = ""
    for root, dirs, files in os.walk(base):
        gdes = [f for f in files if f.lower().endswith(".gde")]
        if not gdes:
            continue
        nm = _norm(os.path.basename(root))
        if nm == want:
            best = root
            break
        if want and (nm.startswith(want) or nm.endswith(want)) and len(nm) >= len(want):
            best = best or root
    _MODEL_DIR_CACHE[ck] = best
    return best


def has_model(kind, key, data_root):
    return bool(find_model_dir(kind, key, data_root))


def _fork_offset(fv, kv):
    """把 Fork 的局部原点对到车架头管下端（客户端装配数据没有随文件发布，只能按几何对齐）。"""
    x0, x1 = fv[:, 0].min(), fv[:, 0].max()
    head = fv[:, 0] > x1 - (x1 - x0) * 0.08
    hx, hy = fv[head, 0].mean(), fv[head, 1].min()
    fy = kv[:, 1].max()
    top = kv[kv[:, 1] > fy - 0.8]
    return np.array([hx - top[:, 0].mean(), hy - fy, 0.0])


def _frame_pieces(d):
    """车架目录 → [Frame (+Fork)]，各自挑自己的漫反射贴图。"""
    items = _gde_items(d)
    folder = os.path.basename(d)
    low = [(n.lower(), g, root) for n, g, _p, root in items]
    frames = [t for t in low if "frame" in t[0] and "fork" not in t[0]]
    forks = [t for t in low if "fork" in t[0]]
    tex = _pick_tex([g for _n, g, _r in low], folder, d)
    out = []
    if frames:
        fr = max(frames, key=lambda t: len(t[1]["tris"]))[1]
        out.append((fr["verts"], fr["uv"], fr["tris"], tex))
        if forks:
            fo = max(forks, key=lambda t: len(t[1]["tris"]))[1]
            off = _fork_offset(fr["verts"], fo["verts"])
            ft = _pick_tex([fo], folder, d) or tex
            out.append((fo["verts"] + off, fo["uv"], fo["tris"], ft))
        return out
    if forks:
        fo = max(forks, key=lambda t: len(t[1]["tris"]))[1]
        out.append((fo["verts"], fo["uv"], fo["tris"],
                    _pick_tex([fo], folder, d) or tex))
        return out
    if low:
        g = max(low, key=lambda t: len(t[1]["tris"]))[1]
        out.append((g["verts"], g["uv"], g["tris"], tex))
    return out


def _pick_wheel(items, want):
    """Front / Rear 各挑一只（同一轮组两只共用一个原点，只看几何）。"""
    if not items:
        return None
    for tag in (want, "rear" if want == "front" else "front"):
        hits = [g for n, g, _p, _r in items if tag in n.lower()]
        if hits:
            return max(hits, key=lambda g: len(g["tris"]))
    return max((g for _n, g, _p, _r in items), key=lambda g: len(g["tris"]))


def _wheel_pieces(d, axle, want="front"):
    "轮组目录 → 把那一只轮子平移到轴心位置。"
    items = _gde_items(d)
    g = _pick_wheel(items, want)
    if g is None:
        return []
    P = g["verts"]
    cx = (P[:, 0].min() + P[:, 0].max()) * 0.5
    cy = (P[:, 1].min() + P[:, 1].max()) * 0.5
    off = np.array([axle[0] - cx, axle[1] - cy, 0.0])
    tex = _pick_tex([g], os.path.basename(d), d)
    return [(P + off, g["uv"], g["tris"], tex)]


def _wheel_geo(P, axle):
    """轮子半径（模型平面内到轴心的最大距离），给「选中轮组」时的蓝色描边圈用。"""
    d = np.hypot(P[:, 0] - axle[0], P[:, 1] - axle[1])
    return float(d.max())


def _axles(frame_pieces):
    """从前叉外端与车架后钩爪算出前后轴心（客户端没有装配数据，只能按几何取）。"""
    fv = frame_pieces[0][0]
    front = rear = None
    if len(frame_pieces) > 1:
        kv = frame_pieces[1][0]
        m = kv[:, 1] < kv[:, 1].min() + 1.2
        front = kv[m].mean(0)
    # 后钩爪：车架最靠后的一小撮顶点
    x0 = fv[:, 0].min()
    m2 = fv[:, 0] < x0 + 1.2
    rear = fv[m2].mean(0)
    if front is None:
        front = np.array([fv[:, 0].max(), rear[1], 0.0])
    # 两个轮子统一取同一轴高（前后钩爪高度略有差异）
    ay = float((front[1] + rear[1]) * 0.5)
    return (float(front[0]), ay), (float(rear[0]), ay)


_BIKE_CACHE = {}


def load_bike(frame_key, wheel_key, data_root, cap=14000):
    """整车：车架 + 前叉 +（可选）车手当前轮组，按 Zwift 车库那种整车陈列。"""
    ck = (frame_key, wheel_key, data_root, cap)
    if ck in _BIKE_CACHE:
        return _BIKE_CACHE[ck]
    scene = None
    wheels = []
    fdir = find_model_dir("frame", frame_key, data_root) if frame_key else ""
    pieces = _frame_pieces(fdir) if fdir else []
    if pieces:
        fr_ax, rr_ax = _axles(pieces)
        wdir = find_model_dir("wheel", wheel_key, data_root) if wheel_key else ""
        if wdir:
            wf = _wheel_pieces(wdir, fr_ax, "front")
            wr = _wheel_pieces(wdir, rr_ax, "rear")
            if wf:
                wheels.append((fr_ax[0], fr_ax[1], _wheel_geo(wf[0][0], fr_ax)))
            if wr:
                wheels.append((rr_ax[0], rr_ax[1], _wheel_geo(wr[0][0], rr_ax)))
            pieces += wf + wr
        scene = _compose(pieces, data_root, cap)
    elif wheel_key:
        wdir = find_model_dir("wheel", wheel_key, data_root)
        if wdir:
            items = _gde_items(wdir)
            g = _pick_wheel(items, "front")
            if g is not None:
                scene = _compose([(g["verts"], g["uv"], g["tris"],
                                   _pick_tex([g], os.path.basename(wdir), wdir))],
                                 data_root, cap)
    if scene is not None:
        scene["wheels"] = wheels
        scene["has_wheels"] = bool(wheels)
    _BIKE_CACHE[ck] = scene
    return scene


def load_scene(kind, key, data_root):
    """单件场景（车架 / 轮组），等价于 load_bike 的简化版。"""
    ck = (kind, key, data_root)
    if ck in _SCENE_CACHE:
        return _SCENE_CACHE[ck]
    scene = None
    d = find_model_dir(kind, key, data_root)
    if d:
        if kind == "frame":
            scene = _compose(_frame_pieces(d), data_root, 14000)
        else:
            items = _gde_items(d)
            g = _pick_wheel(items, "front")
            if g is not None:
                scene = _compose([(g["verts"], g["uv"], g["tris"],
                                   _pick_tex([g], os.path.basename(d), d))],
                                 data_root)
    _SCENE_CACHE[ck] = scene
    return scene


def _colors_for(verts, uv, tris, tex_path, data_root):
    """按 UV 逐面从贴图里取色（5×5 均值，压掉贴图上的小字/斑点）。"""
    tex = load_texture(tex_path, data_root) if tex_path else None
    if tex is None:
        return np.repeat(np.array([_FALLBACK], dtype=np.float64), len(tris), 0)
    h, w = tex.shape[:2]
    pts = uv[tris].mean(1)
    px = np.clip(((pts[:, 0] % 1.0) * (w - 1)), 0, w - 1).astype(np.int32)
    py = np.clip(((pts[:, 1] % 1.0) * (h - 1)), 0, h - 1).astype(np.int32)
    cols = []
    for dy in (-2, -1, 0, 1, 2):
        for dx in (-2, -1, 0, 1, 2):
            cols.append(tex[np.clip(py + dy, 0, h - 1), np.clip(px + dx, 0, w - 1)])
    return np.mean(cols, axis=0).astype(np.float64)


def _compose(pieces, data_root, cap=9000):
    """把若干 (verts, uv, tris, tex) 拼成一个场景，各自用自己那张贴图取色。"""
    V, U, T, C = [], [], [], []
    base = 0
    for (pv, pu, pt, tex) in pieces:
        if not len(pt):
            continue
        V.append(pv)
        U.append(pu)
        T.append(pt + base)
        C.append(_colors_for(pv, pu, pt, tex, data_root))
        base += len(pv)
    if not V:
        return None
    scene = {"verts": np.vstack(V), "uv": np.vstack(U),
             "tris": np.vstack(T), "fcol": np.vstack(C), "tex": pieces[0][3]}
    return _decimate(scene, cap)


def _gde_items(d):
    items = []
    for root, _dirs, files in os.walk(d):
        for f in sorted(files):
            if not f.lower().endswith(".gde"):
                continue
            g = parse_gde(os.path.join(root, f))
            if g and len(g["tris"]):
                items.append((os.path.splitext(f)[0], g, os.path.join(root, f), root))
    return items


def _pick_tex(parts, folder, model_dir):
    """挑该模型的漫反射贴图：优先名字和模型一致、以 _D 结尾的。"""
    want = _norm(folder)
    best, best_score = "", -1
    for p in parts:
        for s in p.get("texs", []):
            base = _norm(os.path.splitext(os.path.basename(s))[0])
            score = 0
            if want and (base.startswith(want) or want in base):
                score += 4
            if base.endswith("d") or "diffuse" in base:
                score += 2
            if "normal" in base or base.endswith("n") or base.endswith("nm"):
                score -= 3
            if score > best_score:
                best, best_score = s, score
    # 兜底：模型目录 Textures 下找 *D.ztx
    texdir = os.path.join(model_dir, "Textures")
    if os.path.isdir(texdir):
        for f in sorted(os.listdir(texdir)):
            if f.lower().endswith(".ztx") and f.lower().endswith("d.ztx"):
                return os.path.join(texdir, f)
        if best_score <= 1 and os.path.isdir(texdir):
            for f in sorted(os.listdir(texdir)):
                if f.lower().endswith(".ztx"):
                    return os.path.join(texdir, f)
    return best


def _decimate(scene, cap=5200):
    """面数过多的模型抽掉极小面，保证预览帧率（288px 下看不出）。"""
    T = scene["tris"]
    if len(T) <= cap:
        return scene
    P = scene["verts"]
    p0, p1, p2 = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    area = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    thr = np.partition(area, -cap)[-cap]
    keep = area >= thr
    scene["tris"] = T[keep]
    if "fcol" in scene:
        scene["fcol"] = scene["fcol"][keep]
    return scene


def lite_scene(scene, cap=5600):
    """拖拽/自转用的轻量版（抽掉小面），松手后再用原场景出高质量帧。"""
    if scene is None:
        return None
    ck = "_lite%d" % cap
    hit = scene.get(ck)
    if hit is not None:
        return hit
    T = scene["tris"]
    if len(T) <= cap:
        scene[ck] = scene
        return scene
    P = scene["verts"]
    p0, p1, p2 = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    area = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    keep = area >= np.partition(area, -cap)[-cap]
    lite = {"verts": P, "tris": T[keep], "wheels": scene.get("wheels") or [],
            "has_wheels": scene.get("has_wheels", False)}
    if scene.get("fcol") is not None:
        lite["fcol"] = scene["fcol"][keep]
    scene[ck] = lite
    return lite


def scene_info(scene):
    if not scene:
        return ""
    P = scene["verts"]
    lo, hi = P.min(0), P.max(0)
    return "网格 %d 顶点 / %d 三角带面 · 包围盒 %s" % (
        len(P), len(scene["tris"]), "×".join("%.0f" % (hi[i] - lo[i]) for i in range(3)))


_LIGHT = np.array([-0.42, -0.58, 0.70])
_LIGHT = _LIGHT / np.linalg.norm(_LIGHT)
_LIGHT2 = np.array([0.55, -0.15, 0.82])
_LIGHT2 = _LIGHT2 / np.linalg.norm(_LIGHT2)
_HALF = (_LIGHT + np.array([0.0, 0.0, -1.0]))
_HALF = _HALF / np.linalg.norm(_HALF)

_BG_CACHE = {}


def _gradient_bg(W, H, top, bottom, shadow=False):
    """展厅式底图：竖向渐变 + 中上方一圈柔光（Zwift 车库那种打光展台）。

    软影一并以 `shadow=True` 烤进底图缓存。
    """
    key = (W, H, tuple(top), tuple(bottom), bool(shadow))
    im = _BG_CACHE.get(key)
    if im is not None:
        return im.copy()
    t = np.linspace(0.0, 1.0, H)[:, None]
    a = np.asarray(top, float)[None, :]
    b = np.asarray(bottom, float)[None, :]
    row = a * (1 - t) + b * t
    arr = np.repeat(row[:, None, :], W, axis=1)
    # 中上方柔光：让机身亮面有地方反射，底子不至于死平
    xx = np.linspace(-1.0, 1.0, W)[None, :]
    yy = np.linspace(-1.0, 1.0, H)[:, None]
    rr = np.sqrt((xx * 0.85) ** 2 + ((yy + 0.34) * 1.05) ** 2)
    lift = np.clip(1.0 - rr, 0, 1) ** 1.9
    hl = np.clip(a * 1.12 + 22.0, 0, 255)
    arr = arr + lift[:, :, None] * (hl - arr) * 0.55
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr, "RGB")
    if shadow:
        cx, fy = W * 0.5, H * 0.87
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for i in range(6):
            w = W * (0.17 + i * 0.033)
            h = H * (0.016 + i * 0.007)
            al = int(20 - i * 2.6)
            if al > 2:
                d.ellipse([cx - w, fy - h, cx + w, fy + h], fill=(0, 0, 0, al))
        im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
    if len(_BG_CACHE) > 12:
        _BG_CACHE.clear()
    _BG_CACHE[key] = im
    return im.copy()


def _soft_shadow(im, center, w, h, strength=1.0):
    """在底图上压一枚跟着模型落点走的软椭圆影（单次 alpha_composite，够快）。"""
    RW, RH = im.size
    cx, cy = center
    ov = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    n = 9
    for i in range(n):
        f = 1.0 - i * (0.85 / n)
        wi = w * f
        hi = h * f
        al = int((5.0 + i * 2.3) * strength)
        d.ellipse([cx - wi, cy - hi, cx + wi, cy + hi], fill=(0, 0, 0, al))
    return Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")


def _view_transform(P, c, yaw, pitch):
    """模型坐标（X 前后 / Y 向上 / Z 左右）→ 相机坐标（X 屏右 / Y 屏上 / Z 景深）。"""
    x = P[:, 0] - c[0]
    u = P[:, 1] - c[1]
    d = P[:, 2] - c[2]
    cy, sy = np.cos(yaw), np.sin(yaw)
    cp, sp = np.cos(pitch), np.sin(pitch)
    # 绕竖轴（Y）转 yaw
    x1 = cy * x + sy * d
    d1 = -sy * x + cy * d
    # 再绕屏面横轴抬降俯仰
    u2 = cp * u - sp * d1
    d2 = sp * u + cp * d1
    return np.stack([x1, u2, d2], 1)


def render(scene, size, yaw=0.6, pitch=-0.10, zoom=1.0, bg=(246, 247, 249),
           fov=26.0, spin_light=True, cull=True, ss=1.0, grad=None,
           shadow=True, boost=1.0, rings=False, reflection=True):
    """软件渲染器：超采样 + 背面剔除 + 画家算法 + 贴图逐面色 + 双向光照 + 地面反射。

    `grad` 传 (top, bottom) 两个 RGB 时用展厅渐变底，否则用平涂 `bg`。
    `rings=True` 时返回 (图像, 轮圈列表)；轮圈元素为
    ``{"cx","cy","rx","ry"}``，是输出像素坐标下的椭圆（Zwift 选中轮组时的蓝圈）。
    """
    W, H = size
    k = max(1.0, float(ss))
    RW, RH = int(W * k), int(H * k)
    P = scene["verts"]
    tris = scene["tris"]
    fcol = scene.get("fcol")
    if grad:
        im = _gradient_bg(RW, RH, grad[0], grad[1], False)
    else:
        im = Image.new("RGB", (RW, RH), tuple(bg))
    if not len(tris):
        im2 = im.resize((W, H), Image.LANCZOS) if k > 1 else im
        return (im2, []) if rings else im2
    c = (P.min(0) + P.max(0)) / 2
    R = float(np.linalg.norm(P - c, axis=1).max()) or 1.0
    V = _view_transform(P, c, yaw, pitch)
    f = 1 / np.tan(np.radians(fov) / 2)
    dist = (f * R * 1.02) / max(zoom, 0.2)
    zz = V[:, 2] + dist
    zz[zz < 0.01] = 0.01
    S = np.empty((len(P), 2))
    S[:, 0] = RW / 2 + f * V[:, 0] / zz * RH / 2
    # 透视以竖向尺寸为基准，避免窄视口把模型横向拉宽
    S[:, 1] = RH / 2 - f * V[:, 1] / zz * min(RW, RH) / 2
    # 按投影剪影横向居中；纵向按「接地线」摆——整车坐在约 76% 高处，
    # 底下留出地面，反射和软影才有地方落（Zwift 车库就是这么摆的）。
    bx0, by0, bx1, by1 = S[:, 0].min(), S[:, 1].min(), S[:, 0].max(), S[:, 1].max()
    offx = RW * 0.5 - (bx0 + bx1) * 0.5
    offy = RH * 0.78 - by1
    if by0 + offy < RH * 0.045:                 # 车太高就压回安全区，别切顶
        offy = RH * 0.045 - by0
    S[:, 0] += offx
    S[:, 1] += offy

    p0, p1, p2 = V[tris[:, 0]], V[tris[:, 1]], V[tris[:, 2]]
    n = np.cross(p1 - p0, p2 - p0)
    ln = np.linalg.norm(n, axis=1)
    ln[ln < 1e-9] = 1
    n = n / ln[:, None]
    if cull:
        # 相机在 -Z 方向，法线朝相机才可见（消除三角带缝合出的薄片）
        keep = n[:, 2] < 0
        if keep.sum() < 64:
            keep[:] = True
        tris = tris[keep]
        n = n[keep]
        if fcol is not None:
            fcol = fcol[keep]
    if fcol is None:
        fcol = np.repeat(np.array([_FALLBACK], dtype=np.float64), len(tris), 0)
    if spin_light:
        d1 = np.abs(n @ _LIGHT)
        d2 = np.abs(n @ _LIGHT2)
        spec = np.abs(n @ _HALF) ** 8 * 0.42
        # 上表面更亮一点，模拟展厅顶光
        up = 0.5 - 0.5 * n[:, 1]
        # 边缘轮廓补一盏轮廓光，避免暗底下整车糊成黑块
        rim = (1.0 - np.abs(n[:, 2])) ** 2.5 * 0.34
        sh = 0.34 + 0.56 * d1 + 0.26 * d2 + spec + 0.16 * up + rim
    else:
        sh = np.full(len(tris), 0.9)
    # 落地处压暗（假 AO）：同一辆车，越靠地面越暗，整车才有体积感
    y0_, y1_ = float(P[:, 1].min()), float(P[:, 1].max())
    yn = (P[:, 1] - y0_) / max(y1_ - y0_, 1e-6)
    sh = sh * (0.80 + 0.26 * yn[tris].mean(1))
    if boost != 1.0:
        sh = sh * boost
    col = np.clip(fcol * sh[:, None], 0, 255).astype(np.uint8)

    # 轮圈投影：选中轮组时的蓝圈、双轮接地影，都用这份投影结果
    rgs = []
    for wh in (scene.get("wheels") or []):
        ax, ay, rr = float(wh[0]), float(wh[1]), float(wh[2])
        if rr <= 0:
            continue
        th = np.linspace(0, 2 * np.pi, 32, endpoint=False)
        pts = np.stack([ax + rr * np.cos(th), ay + rr * np.sin(th),
                        np.zeros_like(th)], 1)
        Vp = _view_transform(pts, c, yaw, pitch)
        zp = Vp[:, 2] + dist
        zp[zp < 0.01] = 0.01
        px = RW / 2 + f * Vp[:, 0] / zp * RH / 2 + offx
        py = RH / 2 - f * Vp[:, 1] / zp * min(RW, RH) / 2 + offy
        scl = float(W) / float(RW)
        rgs.append({"cx": float((px.min() + px.max()) / 2) * scl,
                    "cy": float((py.min() + py.max()) / 2) * scl,
                    "rx": float(px.max() - px.min()) / 2 * scl,
                    "ry": float(py.max() - py.min()) / 2 * scl,
                    "gx": float((px.min() + px.max()) / 2),
                    "gy": float(py.max())})

    base = im.convert("RGBA")
    layer = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
    dL = ImageDraw.Draw(layer)
    # 落地线：轮子接地点优先，没有轮组时退回整车最低处
    if rgs:
        gy = float(np.mean([r["gy"] for r in rgs]))
        gx = float(np.mean([r["gx"] for r in rgs]))
    else:
        ylo, yhi = float(P[:, 1].min()), float(P[:, 1].max())
        gm = P[:, 1] < ylo + 0.05 * max(yhi - ylo, 1e-6)
        if gm.sum() >= 3:
            gx = float(np.median(S[gm, 0]))
            gy = float(np.median(S[gm, 1]))
        else:
            gx, gy = RW * 0.5, S[:, 1].max()
    bw = float(S[:, 0].max() - S[:, 0].min())
    sw = max(bw * 0.46, RW * 0.10)

    # 地面反射：模型层上下翻转 + 竖向压缩（透视里地面掠射看到的倒影本来就短），
    # 按落地线对齐、向下渐隐，再轻微虚化 —— Zwift 展厅那种湿地反光。
    if reflection:
        kf = 0.62
        refl = layer.transpose(Image.FLIP_TOP_BOTTOM)
        refl = refl.resize((RW, max(int(RH * kf), 1)), Image.BILINEAR)
        refl = ImageChops.offset(refl, 0, int(gy + kf * gy - kf * (RH - 1)))
        span = max(int(0.26 * RH), 8)
        h_end = int(min(RH, gy + span))
        mask = Image.new("L", (RW, RH), 0)
        md = ImageDraw.Draw(mask)
        for yy in range(int(gy) + 1, h_end):
            t = (yy - gy) / span
            md.line([(0, yy), (RW, yy)], fill=int(238 * (1.0 - t) ** 1.6))
        a = ImageChops.multiply(refl.split()[3], mask)
        a = a.point(lambda v: int(v * 0.74))
        refl.putalpha(a)
        q = max(RW // 2, 1), max(RH // 2, 1)
        refl = refl.resize(q, Image.BOX).resize((RW, RH), Image.BILINEAR)
        base = Image.alpha_composite(base, refl)

    if shadow:
        ov = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
        sd = ImageDraw.Draw(ov)
        # 双轮接地处压紧一点的暗影，轮子才像踩在地上
        for r in rgs:
            rw = r["rx"] * 1.02
            rh = max(rw * 0.20, 3)
            for i in range(5):
                f_ = 1.0 - i * 0.16
                sd.ellipse([r["gx"] - rw * f_, r["gy"] - rh * f_,
                            r["gx"] + rw * f_, r["gy"] + rh * f_],
                           fill=(0, 0, 0, int(12 + i * 7)))
        ov = ov.resize((max(RW // 2, 1), max(RH // 2, 1)), Image.BOX)
        ov = ov.resize((RW, RH), Image.BILINEAR)
        base = Image.alpha_composite(base, ov)

    # 远面先画
    order = np.argsort(-V[tris].mean(1)[:, 2])
    polys = S[tris]
    for idx in order:
        q = polys[idx]
        dL.polygon([(float(q[0, 0]), float(q[0, 1])),
                    (float(q[1, 0]), float(q[1, 1])),
                    (float(q[2, 0]), float(q[2, 1]))],
                   fill=(int(col[idx, 0]), int(col[idx, 1]), int(col[idx, 2]), 255))
    del dL
    base = Image.alpha_composite(base, layer)
    out = base.convert("RGB")
    if k > 1:
        out = out.resize((W, H), Image.LANCZOS)
    return (out, rgs) if rings else out




