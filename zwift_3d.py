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
    ok = (b == 0) & (c == 0) & (e == 0) & ((f & 0xFFFF) == 3) & \
        (a > 64) & (a < n) & (d > 0) & (d * 2 < n)
    idx = np.nonzero(ok)[0]
    out = []
    seen = set()
    for i in idx:
        start = int(u[i])
        cnt = int(u[i + 3])
        if start + cnt * 2 > n:
            continue
        if start in seen:            # 同一个块被重复匹配
            continue
        seen.add(start)
        out.append((int(i) * 4, start, cnt))
    return out


def _mesh_record(raw, hoff):
    """给定块头偏移，读出子网格描述里的 (顶点起点, 顶点数)（+0x28 / +0x3c）。"""
    n = len(raw)
    u = np.frombuffer(raw[:n // 4 * 4], dtype="<u4")
    if 0 <= hoff and hoff + 0x40 <= n:
        voff = int(u[(hoff + 0x28) // 4])
        vcnt = int(u[(hoff + 0x3c) // 4])
        if 0 < voff < n and 3 <= vcnt <= 40000 and voff + 36 * vcnt <= n:
            return voff, vcnt
    # 兜底：块头没写全时，按「索引起点前 32–256 字节」找一条合法记录
    istart = int(u[hoff // 4]) if hoff + 4 <= n else 0
    for delta in range(16, 264, 16):
        target = istart - delta
        if target <= 0:
            continue
        for i in np.nonzero(u == target)[0]:
            p = int(i) * 4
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


def _stream_tris(I, vcnt):
    """u16 索引流 → 三角形。0xFFFF 是三角带重启符，每段奇偶交替重新计。"""
    I = np.asarray(I, dtype=np.int64)
    if len(I) < 3:
        return None
    brk = np.nonzero(I >= 0xFFFF)[0]
    segs = []
    if len(brk):
        start = 0
        for b in brk:
            if b - start >= 3:
                segs.append(I[start:b])
            start = int(b) + 1
        if len(I) - start >= 3:
            segs.append(I[start:])
    else:
        segs = [I]
    out = []
    for s in segs:
        a, b, c = s[0:-2], s[1:-1], s[2:]
        T = np.stack([a, b, c], 1)
        flip = (np.arange(len(T)) % 2) == 1
        T[flip] = T[flip][:, [1, 0, 2]]
        keep = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
        out.append(T[keep])
    if not out:
        return None
    T = np.vstack(out)
    return T if len(T) else None


def _group_headers(hdrs):
    """同一个顶点数组下的多条索引流通常前后相邻（间隔几十字节），归成一组。"""
    gs = []
    for h in hdrs:
        if gs and h[0] - gs[-1][-1][0] <= 0x60:
            gs[-1].append(h)
        else:
            gs.append([h])
    return gs


def _group_vertex_record(raw, g):
    """组内任一块头能读出合法的顶点表就用它；读不出就按几何关系推。"""
    n = len(raw)
    for (hoff, _i, _c) in g:
        voff, vcnt = _mesh_record(raw, hoff)
        if vcnt:
            return voff, vcnt
    # 兜底：顶点表紧跟最后一条索引流（16 字节对齐），顶点数 = 最大索引 + 1
    end = max(is_ + ic * 2 for (_h, is_, ic) in g)
    arrs = [np.frombuffer(raw, dtype="<u2", count=ic, offset=is_) for (_h, is_, ic) in g]
    allI = np.concatenate([np.asarray(a, dtype=np.int64) for a in arrs])
    good = allI[allI < 0xFFFF]
    if len(good) < 3:
        return 0, 0
    vcnt = int(good.max()) + 1
    voff = ((end + 15) // 16) * 16
    if voff + 36 * vcnt > n:
        return 0, 0
    return voff, vcnt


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
    for g in _group_headers(hdrs):
        voff, vcnt = _group_vertex_record(raw, g)
        if not vcnt:
            continue
        arr = np.frombuffer(raw, dtype=VERT_DTYPE, count=vcnt, offset=voff)
        P = arr["pos"].astype(np.float64)
        if not np.isfinite(P).all() or np.abs(P).max() > 1e5:
            continue
        tris_added = False
        for (_hoff, istart, icnt) in g:
            if icnt < 3 or istart + icnt * 2 > len(raw):
                continue
            I = np.frombuffer(raw, dtype="<u2", count=icnt, offset=istart).astype(np.int64)
            T = _stream_tris(I, vcnt)
            if T is None:
                continue
            if T.max() >= vcnt:
                continue
            p0, p1, p2 = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
            area = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
            T = T[area > 1e-7]
            if len(T) == 0:
                continue
            tris.append(T + vbase)
            tris_added = True
        if not tris_added:
            continue
        verts.append(P)
        uvs.append(arr["uv"].astype(np.float64))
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
    """把 Fork 的局部原点对到车架（客户端装配数据没随文件发布，只能按几何对齐）。

    竖直方向用「叉脚 = 后钩爪同高」来定：有的 Fork.gde 里还带着车把/把立，
    拿它的最高点当前叉上端会把整组往下压十几二十个单位（CAAD13 等）。
    """
    x0, x1 = fv[:, 0].min(), fv[:, 0].max()
    head = fv[:, 0] > x1 - (x1 - x0) * 0.08
    hx = fv[head, 0].mean()
    rear = fv[fv[:, 0] < x0 + 1.2]
    ry = rear[:, 1].mean()
    # 前叉窄截面柱心：排除车把这类左右很宽的几何
    zc = (kv[:, 2].max() + kv[:, 2].min()) * 0.5
    core = kv[np.abs(kv[:, 2] - zc) <= 6.0]
    if len(core) < 30:
        core = kv
    top = core[core[:, 1] > core[:, 1].max() - 1.0]
    tips = kv[kv[:, 1] < kv[:, 1].min() + 1.0]
    return np.array([hx - top[:, 0].mean(), ry - tips[:, 1].mean(), 0.0])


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
    """按 UV 逐面从贴图里取色。

    贴图是「UV 图集」，面心落在两个岛之间的黑底上就会整块发黑，
    所以取「面心 + 三个顶点」四处各做 3×3 均值，再取中位数。
    """
    tex = (tex_path if isinstance(tex_path, np.ndarray)
           else (load_texture(tex_path, data_root) if isinstance(tex_path, str) and tex_path else None))
    if tex is None:
        return np.repeat(np.array([_FALLBACK], dtype=np.float64), len(tris), 0)
    h, w = tex.shape[:2]
    F = uv[tris]
    anchors = np.concatenate([F.mean(1, keepdims=True), F], 1)   # (n,4,2)
    px = np.clip(((anchors[..., 0] % 1.0) * (w - 1)), 0, w - 1).astype(np.int32)
    py = np.clip(((anchors[..., 1] % 1.0) * (h - 1)), 0, h - 1).astype(np.int32)
    smp = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            smp.append(tex[np.clip(py + dy, 0, h - 1), np.clip(px + dx, 0, w - 1)])
    smp = np.mean(smp, axis=0)                                   # (n,4,3)
    return np.median(smp, axis=1).astype(np.float64)


def _compose(pieces, data_root, cap=9000):
    """把若干 (verts, uv, tris, tex) 拼成一个场景，各自用自己那张贴图取色。

    同时记录每个三角面属于哪张贴图（`tid` + `texes`），渲染时按像素采样。
    """
    V, U, T, C, D, texes = [], [], [], [], [], []
    mirror_cache = {}
    base = 0
    for pc in pieces:
        pv, pu, pt, tex = pc[:4]
        mirror = bool(pc[4]) if len(pc) > 4 else False
        if not len(pt):
            continue
        arr = (tex if isinstance(tex, np.ndarray)
               else (load_texture(tex, data_root) if tex else None))
        if arr is not None and mirror:
            key = id(arr)
            if key not in mirror_cache:
                mirror_cache[key] = np.ascontiguousarray(arr[:, ::-1])
            arr = mirror_cache[key]
        if arr is not None:
            idx = None
            for i, a in enumerate(texes):
                if a is arr:
                    idx = i
                    break
            if idx is None:
                texes.append(arr)
                idx = len(texes) - 1
            D.append(np.full(len(pt), idx, dtype=np.int32))
        else:
            D.append(np.full(len(pt), -1, dtype=np.int32))
        V.append(pv)
        U.append(pu)
        T.append(pt + base)
        C.append(_colors_for(pv, pu, pt, tex, data_root))
        base += len(pv)
    if not V:
        return None
    scene = {"verts": np.vstack(V), "uv": np.vstack(U),
             "tris": np.vstack(T), "fcol": np.vstack(C), "tex": pieces[0][3],
             "tid": np.concatenate(D), "texes": texes}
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
    """挑该模型的漫反射贴图：模型目录自带的涂装优先，其次 gde 里写的贴图名。

    型号名和贴图名对不上是常事（ColnagoV3RS2020 的贴图叫 ColnagoV3RS_D），
    所以用相似度打分而不是精确包含。
    """
    import difflib

    def sim(a, b):
        return difflib.SequenceMatcher(None, a, b).ratio()

    want = _norm(folder)
    # 1) 模型目录 Textures 下的 ztx —— 这才是这件装备的涂装
    texdir = os.path.join(model_dir, "Textures")
    own, own_score = "", 0.55
    if os.path.isdir(texdir):
        for f in sorted(os.listdir(texdir)):
            if not f.lower().endswith(".ztx"):
                continue
            base = _norm(os.path.splitext(f)[0])
            score = sim(want, base) if want else 0.6
            if base.endswith("d") or "diffuse" in base:
                score += 0.06
            if "nm" in base or "normal" in base or base.endswith("n"):
                score -= 0.5
            if score > own_score:
                own, own_score = f, score
    if own:
        return os.path.join(texdir, own)
    # 2) gde 里声明的贴图（组件/链条这类共用贴图）
    best, best_score = "", -1
    for p in parts:
        for s in p.get("texs", []):
            base = _norm(os.path.splitext(os.path.basename(s))[0])
            score = sim(want, base) * 2.0 if want else 0
            if base.endswith("d") or "diffuse" in base:
                score += 2
            if "normal" in base or base.endswith("n") or base.endswith("nm"):
                score -= 3
            if score > best_score:
                best, best_score = s, score
    # 3) 兜底：Textures 下随便一张 ztx
    if os.path.isdir(texdir) and best_score <= 1:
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
    if "tid" in scene:
        scene["tid"] = scene["tid"][keep]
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
    if scene.get("tid") is not None:
        lite["tid"] = scene["tid"][keep]
        lite["uv"] = scene.get("uv")
        lite["texes"] = scene.get("texes")
    scene[ck] = lite
    return lite


def scene_info(scene):
    if not scene:
        return ""
    P = scene["verts"]
    lo, hi = P.min(0), P.max(0)
    return "网格 %d 顶点 / %d 三角带面 · 包围盒 %s" % (
        len(P), len(scene["tris"]), "×".join("%.0f" % (hi[i] - lo[i]) for i in range(3)))


# ---------------------------------------------------------------- 车衣（人体网格）
# Humans 下的 .gde 是蒙皮网格，结构和车架不同：
#   ① 材质表里 96 字节一条的条目：{标记 0x030xxxxx, 0, 索引起点, 0, 顶点起点, 0,
#      索引数量, 0, 顶点数量, 0}
#   ② 顶点每条 44 字节：float3 位置（米） | float2 UV | 24 字节骨骼权重
HUMAN_VS = np.dtype({"names": ["pos", "uv", "rest"],
                     "formats": [("<f4", (3,)), ("<f4", (2,)), ("<u4", (6,))],
                     "offsets": [0, 12, 20], "itemsize": 44})
_SKIN_RGB = (208, 166, 137)      # 客户端没随包发布皮肤贴图，用中性肤色兜底


def human_meshes(path):
    """解析蒙皮人体网格，按材质返回各子网格（同一材质有多档 LOD）。"""
    try:
        raw = open(path, "rb").read()
    except Exception:
        return []
    n = len(raw)
    u = np.frombuffer(raw[:n // 4 * 4], dtype="<u4").astype(np.int64)
    marks = (u >= 0x03000000) & (u < 0x03200000)
    out = []
    for i in np.nonzero(marks)[0]:
        p = int(i) * 4
        if p + 40 > n or u[i + 1] != 0:
            continue
        io, vo = int(u[i + 2]), int(u[i + 4])
        ic, vc = int(u[i + 6]), int(u[i + 8])
        if not (0 < io < n and 0 < vo < n and 2 <= ic <= 60000 and 3 <= vc <= 60000):
            continue
        if io + 2 * ic > n or vo + 44 * vc > n:
            continue
        if ((io + 2 * ic + 15) // 16) * 16 > vo + 64:
            continue
        arr = np.frombuffer(raw, dtype=HUMAN_VS, count=vc, offset=vo)
        P = arr["pos"].astype(np.float64)
        U = arr["uv"].astype(np.float64)
        if not (np.isfinite(P).all() and np.isfinite(U).all()):
            continue
        if np.abs(P).max() > 6 or np.abs(P).max() < 0.02:
            continue
        if U.min() < -0.5 or U.max() > 1.6:
            continue
        I = np.frombuffer(raw, dtype="<u2", count=ic, offset=io)
        T = _stream_tris(np.asarray(I, dtype=np.int64), vc)
        if T is None or T.max() >= vc:
            continue
        out.append({"mat": int(u[i]), "P": P, "U": U, "T": T, "vc": vc})
    return out


def _jersey_dir(data_root):
    return os.path.join(data_root, "Humans", "Jerseys")


_JERSEY_CACHE = {}


def find_jersey(key, data_root):
    """jersey_xxx / 名字 → Humans\\Jerseys 下对应的 .ztx（同名不同年份都能对上）。"""
    if not key:
        return ""
    base = _jersey_dir(data_root)
    if not os.path.isdir(base):
        return ""
    ck = (key, data_root)
    if ck in _JERSEY_CACHE:
        return _JERSEY_CACHE[ck]
    import difflib
    want = _norm(key.split("_", 1)[1] if key.lower().startswith("jersey_") else key)
    want = want.replace("_thumb", "")
    best, best_r = "", 0.60
    for root, _d, files in os.walk(base):
        for f in files:
            if not f.lower().endswith(".ztx"):
                continue
            nm = _norm(os.path.splitext(f)[0]).replace("thumb", "")
            if nm in ("malezwiftmodern", "femalezwiftmodern"):
                continue
            r = difflib.SequenceMatcher(None, want, nm).ratio()
            if r > best_r:
                best, best_r = os.path.join(root, f), r
    _JERSEY_CACHE[ck] = best
    return best


def _pose_arms(P):
    """源文件是 T 字站姿；把手臂按肩关节放成自然下垂（客户端里由骨骼动画完成）。"""
    P = np.array(P, dtype=np.float64, copy=True)
    y, z = P[:, 1], P[:, 2]
    t = np.clip((np.abs(z) - 0.295) / 0.035, 0.0, 1.0)
    sel = t > 1e-4
    if not sel.any():
        return P
    a = np.radians(80.0) * t[sel]
    sg = np.sign(z[sel])
    y0, z0 = 1.40, 0.30 * sg
    dy, dz = y[sel] - y0, z[sel] - z0
    P[sel, 1] = y0 + dy * np.cos(a) - dz * np.sin(a) * sg
    P[sel, 2] = z0 + dy * np.sin(a) * sg + dz * np.cos(a)
    return P


_RIDER_CACHE = {}


def load_rider(jersey_key, data_root, gender="male", cap=14000):
    """车手 + 车衣：上身用客户端车衣贴图，四肢/头用肤色，鞋用鞋贴图。"""
    ck = ("rider", jersey_key, data_root, gender, cap)
    if ck in _RIDER_CACHE:
        return _RIDER_CACHE[ck]
    hp = os.path.join(data_root, "Humans",
                      "Female" if str(gender).lower().startswith("f") else "Male",
                      "FemaleCyclistProp.gde" if str(gender).lower().startswith("f")
                      else "MaleCyclistProp.gde")
    meshes = human_meshes(hp)
    if not meshes:
        _RIDER_CACHE[ck] = None
        return None
    # 同一块几何有多档 LOD（材质编号不同、Y/Z 包围盒一致），只留面数最多的一档
    keep, bbox = [], {}
    for m in meshes:
        P = m["P"]
        lo, hi = P.min(0), P.max(0)
        bb = (round(float(lo[1]), 1), round(float(hi[1]), 1),
              round(float(lo[2]), 1), round(float(hi[2]), 1))
        q = bbox.get(bb)
        if q is not None and q["vc"] >= m["vc"]:
            continue
        if q is not None:
            keep.remove(q)
        bbox[bb] = m
        keep.append(m)
    # 甩掉瓶架/号码牌之类的小挂件（头部的眼镜、头发要留）
    parts = []
    for m in keep:
        P = m["P"]
        lo, hi = P.min(0), P.max(0)
        if (hi[0] - lo[0]) < 0.20 and (hi[2] - lo[2]) < 0.12 and lo[1] < 1.35:
            continue
        parts.append(m)
    jersey = find_jersey(jersey_key, data_root)
    shoe = ""
    for root, _d, files in os.walk(os.path.join(data_root, "Humans", "Accessories", "Shoes", "Textures")):
        for f in files:
            if f.lower().endswith("clr.ztx"):
                shoe = os.path.join(root, f)
                break
        if shoe:
            break
    V, T, C = [], [], []
    base = 0
    for m in sorted(parts, key=lambda x: -len(x["T"])):
        P, U, t = _pose_arms(m["P"]), m["U"], m["T"]
        lo, hi = P.min(0), P.max(0)
        tex = ""
        if hi[1] < 0.42 and shoe:                     # 脚：鞋
            tex = shoe
        elif (hi[1] - lo[1]) > 0.55 and lo[1] > 0.45 and (hi[2] - lo[2]) < 0.7:
            tex = jersey                               # 上身：车衣
        if tex:
            col = _colors_for(P, U, t, tex, data_root)
        else:
            col = np.repeat(np.array([_SKIN_RGB], dtype=np.float64), len(t), 0)
        V.append(P)
        T.append(t + base)
        C.append(col)
        base += m["vc"]
    scene = {"verts": np.vstack(V), "tris": np.vstack(T), "fcol": np.vstack(C),
             "wheels": [], "has_wheels": False, "tex": jersey, "kind": "rider"}
    _RIDER_CACHE[ck] = _decimate(scene, cap)
    return _RIDER_CACHE[ck]


# ======================================================================
# 骑手装配定格（整车 + 车衣 + 车手）：源文件里没有骑行姿态动画，
# 上身沿用原网格并绕髋前倾，腿部按 2-bone IK 程序化生成，
# 这样既能保住车衣原贴图，又能得到客户端车库那种「人坐在车上的定格」。
# ======================================================================
_R_SHORT_RGB = (34, 36, 42)
_R_SHOE_RGB = (240, 240, 244)
_R_KIT_RGB = (40, 56, 104)
_R_HAIR_RGB = (58, 42, 32)
_R_GLASS_RGB = (26, 26, 30)
_R_HEAD_MAT = 0x03010A00
_R_GLASS_MAT = 0x03010B00
_R_HAIR_MAT = (0x030F1000,)
_R_HELMET_DEF = "GiroAriesSpherical2023"
_R_HIP = (-20.0, 96.0)
_R_BB = (-2.0, 26.0)
_R_CRANK = 17.0
_R_HIPZ = 9.0
_R_THIGH = 40.0
_R_SHIN = 40.0


def _solid(rgb):
    """1×1 贴图当纯色材质用，省去给程序化几何写图集。"""
    return np.array(rgb, dtype=np.uint8).reshape(1, 1, 3)


def _tube(p0, p1, r0, r1, seg=14):
    """两点之间的锥形圆管（程序化大腿/小腿/鞋）。"""
    p0 = np.asarray(p0, np.float64)
    p1 = np.asarray(p1, np.float64)
    ax = p1 - p0
    L = float(np.linalg.norm(ax))
    if L < 1e-6:
        return None
    ax = ax / L
    ref = np.array([0.0, 1.0, 0.0]) if abs(ax[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(ax, ref)
    u /= np.linalg.norm(u)
    v = np.cross(ax, u)
    th = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    ring = np.cos(th)[:, None] * u + np.sin(th)[:, None] * v
    V = np.vstack([p0 + ring * r0, p1 + ring * r1, p0[None], p1[None]])
    T = []
    for i in range(seg):
        j = (i + 1) % seg
        T.append([i, seg + j, seg + i])
        T.append([i, j, seg + j])
    c0, c1 = 2 * seg, 2 * seg + 1
    for i in range(seg):
        j = (i + 1) % seg
        T.append([c0, i, j])
        T.append([c1, seg + j, seg + i])
    U = np.full((len(V), 2), 0.5)
    return V, U, np.array(T, dtype=np.int64)


def _ball(c, r, seg=16, rings=6):
    """球（肩头补洞用）：顶部极点 + 中间纬线环 + 底部极点。"""
    c = np.asarray(c, np.float64)
    th = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    V = [c + np.array([0.0, r, 0.0])]
    idx = [[0] * seg]
    for i in range(1, rings):
        phi = np.pi * i / rings
        rr, yy = r * np.sin(phi), r * np.cos(phi)
        base = len(V)
        for j in range(seg):
            V.append(np.array([c[0] + rr * np.cos(th[j]), c[1] + yy,
                               c[2] + rr * np.sin(th[j])]))
        idx.append(list(range(base, base + seg)))
    V = np.vstack(V)
    T = []
    for j in range(seg):
        k = (j + 1) % seg
        T.append([0, idx[1][j], idx[1][k]])
    for i in range(1, rings - 1):
        for j in range(seg):
            k = (j + 1) % seg
            T.append([idx[i][j], idx[i + 1][j], idx[i][k]])
            T.append([idx[i][k], idx[i + 1][j], idx[i + 1][k]])
    bot = len(V)
    V = np.vstack([V, (c - np.array([0.0, r, 0.0]))[None]])
    for j in range(seg):
        k = (j + 1) % seg
        T.append([bot, idx[rings - 1][k], idx[rings - 1][j]])
    U = np.full((len(V), 2), 0.5)
    return V, U, np.array(T, dtype=np.int64)


def _ik_knee(hip, pedal, l1, l2):
    """两节链 IK：髋与踏板已知，膝朝车头方向解出来。"""
    h = np.asarray(hip, np.float64)
    p = np.asarray(pedal, np.float64)
    d = min(float(np.linalg.norm(p - h)), l1 + l2 - 0.5)
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    off = np.sqrt(max(l1 * l1 - a * a, 0.0))
    u = (p - h) / d
    perp = np.array([u[1], -u[0]])
    if perp[0] < 0:
        perp = -perp
    return h + u * a + perp * off


def _upper_only(m, cut=0.92):
    """人体网格按三角面重心切一刀：髋以上保留，髋以下交给程序化腿。"""
    P, U, T = m["P"], m["U"], m["T"]
    sel = P[T][:, :, 1].mean(1) > cut
    if not sel.any():
        return None
    return P, U, T[sel]


def _rot2(P, piv, ang, mask, axes=(0, 1)):
    a, b = axes
    d0 = P[mask, a] - piv[0]
    d1 = P[mask, b] - piv[1]
    c, s = np.cos(ang), np.sin(ang)
    P[mask, a] = piv[0] + d0 * c - d1 * s
    P[mask, b] = piv[1] + d0 * s + d1 * c


def _rot2w(P, piv, ang, w, axes=(0, 1)):
    """带权重的旋转（相当于给每个顶点一格骨骼权重），避免腰部被拉出布条。"""
    a, b = axes
    w = np.clip(w, 0.0, 1.0)
    if not (w > 0).any():
        return
    d0 = P[:, a] - piv[0]
    d1 = P[:, b] - piv[1]
    sa = np.sin(ang * w)
    ca = np.cos(ang * w)
    P[:, a] = piv[0] + d0 * ca - d1 * sa
    P[:, b] = piv[1] + d0 * sa + d1 * ca


def _head_angle(lean):
    """头部只跟随躯干倾角的一部分（客户端靠颈部骨骼保持抬头）。"""
    return np.radians(lean) * 0.45


def _decimate_pieces(V, U, T, cap):
    """把小配件（头盔）的面数压到合理量级，别把整车预算吃掉。"""
    if len(T) <= cap:
        return V, U, T
    p0, p1, p2 = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    area = np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    thr = np.partition(area, -cap)[-cap]
    return V, U, T[area >= thr]


def _helmet_piece(key, data_root, cap=2200):
    """装备里的头盔：Humans\\Accessories\\Helmets\\<型号>.gde。"""
    if not key:
        return None
    hd = os.path.join(data_root, "Humans", "Accessories", "Helmets")
    for f in (key + ".gde", key):
        p = os.path.join(hd, f)
        if os.path.exists(p):
            try:
                g = parse_gde(p)
            except Exception:
                continue
            if not g.get("verts") is not None and len(g.get("tris", [])) == 0:
                continue
            V, U, T = _decimate_pieces(np.asarray(g["verts"], np.float64),
                                       np.asarray(g["uv"], np.float64),
                                       np.asarray(g["tris"], np.int64), cap)
            tex = _pick_tex([g], os.path.basename(p)[:-4], hd)
            return V, U, T, tex
    return None


def _rider_riding_pieces(jersey_key, data_root, gender="male",
                         helmet_key="", lean=-62.0, bar_t=(54.0, 82.0),
                         hip=_R_HIP, bb=_R_BB, crank=_R_CRANK,
                         hipz=_R_HIPZ, thigh=_R_THIGH, shin=_R_SHIN):
    """骑手（骑行姿态）+ 程序化双腿，返回 _compose 用的 pieces。"""
    hp = os.path.join(data_root, "Humans",
                      "Female" if str(gender).lower().startswith("f") else "Male",
                      "FemaleCyclistProp.gde" if str(gender).lower().startswith("f")
                      else "MaleCyclistProp.gde")
    meshes = human_meshes(hp)
    if not meshes:
        return []
    keep, bbox = [], {}
    for m in meshes:
        P = m["P"]
        lo, hi = P.min(0), P.max(0)
        bbd = (round(float(lo[1]), 1), round(float(hi[1]), 1),
               round(float(lo[2]), 1), round(float(hi[2]), 1))
        q = bbox.get(bbd)
        if q is not None and q["vc"] >= m["vc"]:
            continue
        if q is not None:
            keep.remove(q)
        bbox[bbd] = m
        keep.append(m)
    parts = []
    for m in keep:
        P = m["P"]
        lo, hi = P.min(0), P.max(0)
        if (hi[0] - lo[0]) < 0.20 and (hi[2] - lo[2]) < 0.12 and lo[1] < 1.35:
            continue
        got = _upper_only(m)
        if got is not None:
            parts.append(got + (m,))

    jp = find_jersey(jersey_key, data_root) if jersey_key else ""
    kit = jp if jp else _solid(_R_KIT_RGB)
    # 袖子也改成程序化几何（客户端的短袖被前倾权重一扯就是几片布条尖刺），
    # 颜色取车衣贴图的中位色，跟身上的图案同一套料子
    sleeve = _solid(_R_KIT_RGB)
    if jp:
        try:
            arr = load_texture(jp, data_root)
            if arr is not None and arr.size:
                px = arr.reshape(-1, arr.shape[-1])[:, :3]
                ok = px.max(1) < 238                       # 丢掉贴图的白底
                if ok.sum() < 4096:
                    ok = np.ones(len(px), bool)
                sleeve = _solid(tuple(np.mean(px[ok], 0).astype(np.uint8)))
        except Exception:
            pass


    pieces = []
    for P, U, T, m in parts:
        P = np.array(P, np.float64)
        ymin0 = float(P[:, 1].min())
        is_head = ymin0 > 1.44
        # 胳膊：原网格是 T 字站姿、又和躯干共用一条子网格，硬掰会把肩口拉成布条。
        # 这里沿法线（z）方向把肩外的臂/袖整片裁掉，只留躯干轮廓，袖口再用程序化短袖盖住
        z0 = P[:, 2].copy()
        y0 = P[:, 1].copy()
        # 袖口以外的臂整片去掉（网格里的袖子只剩一圈袖管，正好让程序化短袖接管）
        arm_tris = (np.abs(z0[T]).mean(1) > 0.300) & (y0[T].mean(1) > 1.02) \
            & (y0[T].mean(1) < 1.380)
        T = T[~arm_tris]
        T = T[y0[T].mean(1) >= 0.88]
        # 2) 上身绕髋前倾：腰部按权重渐变，避免腰线被扯成一整片
        _rot2w(P, (0.0, 0.95), np.radians(lean),
               np.clip((P[:, 1] - 0.86) / 0.12, 0.0, 1.0) * (0.0 if is_head else 1.0))
        # 3) 头是独立挂件，引擎里靠颈部骨骼抬头：这里只跟 45%，贴到颈根
        if is_head:
            _rot2(P, (0.0, 1.46), np.radians(lean) * 0.45, np.ones(len(P), bool))
            dx = -0.51 * np.sin(np.radians(lean))
            dy = 0.95 + 0.51 * np.cos(np.radians(lean))
            P[:, 0] += dx
            P[:, 1] += (dy - 1.46) - 0.05
        # 4) 米 → 厘米，坐落到车架坐标系
        try:
            # 前倾时被腰线/肩口拉开的长三角会变成布条尖刺，超长的整片丢掉
            _e = [np.linalg.norm(P[T[:, i]] - P[T[:, (i + 1) % 3]], axis=1)
                  for i in range(3)]
            T = T[np.vstack(_e).max(0) < 0.30]
        except Exception:
            pass
        lo, hi = P.min(0), P.max(0)
        mat = int(m.get("mat", 0))
        if mat in _R_HAIR_MAT:
            tex = _solid(_R_HAIR_RGB)
        elif mat == _R_GLASS_MAT:
            tex = _solid(_R_GLASS_RGB)
        elif mat == _R_HEAD_MAT:
            tex = _solid(_SKIN_RGB)
        else:
            tex = kit if hi[1] > 1.0 else _solid(_SKIN_RGB)
        P *= 100.0
        P[:, 0] += hip[0]
        P[:, 1] += hip[1] - 95.0
        if not len(T):
            continue
        pieces.append([P, U, T, tex])

    # 5) 头显：客户端里车手戴头盔，源文件同样有头盔网格，套在头上才像样
    hk = helmet_key or _R_HELMET_DEF
    hp3 = _helmet_piece(hk, data_root)
    if hp3 is not None:
        V, U, T, tex = hp3
        V = V / 100.0                                   # 头盔 gde 是厘米、原点在头心
        V[:, 0] += 0.0
        V[:, 1] += 1.645
        ang = _head_angle(lean)
        _rot2(V, (0.0, 1.46), ang, np.ones(len(V), bool))
        dx = -0.51 * np.sin(np.radians(lean))
        dy = 0.95 + 0.51 * np.cos(np.radians(lean))
        V[:, 0] += dx
        V[:, 1] += (dy - 1.46) - 0.05
        V *= 100.0
        V[:, 0] += hip[0]
        V[:, 1] += hip[1] - 95.0
        pieces.append([V, U, T, tex])

    # 7) 脖子：源文件里没有颈段（肩 1.42 / 下巴 1.49 之间是空的），补一小段皮肤
    nv, nu, nt = _tube((0.0, 1.395, 0.0), (0.0, 1.530, 0.0), 0.060, 0.052, 12)
    _rot2(nv, (0.0, 0.95), np.radians(lean), np.ones(len(nv), bool))
    nv *= 100.0
    nv[:, 0] += hip[0]
    nv[:, 1] += hip[1] - 95.0
    pieces.append([nv, nu, nt, _solid(_SKIN_RGB)])

    # 6) 两条手臂：肩 → 肘 → 腕，程序化圆管，末端压到车把上
    shx = -0.445 * np.sin(np.radians(lean))
    shy = 0.95 + 0.445 * np.cos(np.radians(lean))
    shx = shx * 100.0 + hip[0]
    shy = shy * 100.0 + (hip[1] - 95.0)
    for sgn in (1.0, -1.0):
        sh = np.array([shx, shy, 13.5 * sgn])
        hd = np.array([bar_t[0], bar_t[1], 9.5 * sgn])
        dz = hd - sh
        flat = np.array([dz[0], dz[1]])
        d = float(np.linalg.norm(flat))
        l1 = l2 = 30.0
        d = min(d, l1 + l2 - 1.0)
        a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
        hh = np.sqrt(max(l1 * l1 - a * a, 0.0))
        u = flat / d
        perp = np.array([u[1], -u[0]])
        if perp[1] > 0:
            perp = -perp
        el_xy = np.array([sh[0], sh[1]]) + u * a + perp * hh
        t_el = a / d
        el = np.array([el_xy[0], el_xy[1], sh[2] + dz[2] * t_el])
        # 程序化短袖：从肩内侧压到上臂 40% 处，盖住网格被裁开的袖口缝
        sv = _tube(sh - (el - sh) * 0.26 + np.array([0.0, 0.0, 1.4 * sgn]),
                   sh + (el - sh) * 0.44, 7.9, 5.6, 18)
        if sv:
            pieces.append([sv[0], sv[1], sv[2], sleeve])
        # 肩头补球：球心沿肩线外挪 1cm、抬高 0.4cm，把网格袖口和圆管之间的白缝咬死
        ball = _ball(sh + np.array([0.0, 0.3, 0.9 * sgn]), 7.7, 18, 8)
        if ball:
            pieces.append([ball[0], ball[1], ball[2], sleeve])
        for p0, p1, r0, r1 in ((sh, el, 5.0, 3.8), (el, hd, 3.8, 3.0)):
            t = _tube(p0, p1, r0, r1, 12)
            if t:
                pieces.append([t[0], t[1], t[2], _solid(_SKIN_RGB)])
        t = _tube(hd, np.array([hd[0] + 6.5, hd[1] - 0.5, hd[2]]), 3.6, 2.6, 10)
        if t:
            pieces.append([t[0], t[1], t[2], _solid(_R_GLASS_RGB)])

    # 7) 两条腿：髋 → 膝 → 踝 → 鞋，全部程序化
    for sgn in (1.0, -1.0):
        phase = np.radians(35.0 if sgn > 0 else 215.0)
        pedal = (bb[0] + crank * np.cos(phase), bb[1] + crank * np.sin(phase))
        hip2 = (hip[0], hip[1] - 2.0)
        knee = _ik_knee(hip2, pedal, thigh, shin)
        hp3 = np.array([hip2[0], hip2[1], hipz * sgn])
        kn3 = np.array([knee[0], knee[1], (hipz + 2.5) * sgn])
        an3 = np.array([pedal[0], pedal[1] + 5.0, (hipz + 3.5) * sgn])
        to3 = np.array([pedal[0] + 13.0, pedal[1] + 2.6, (hipz + 3.5) * sgn])
        for seg, a, b, r0, r1, col in (
                (0, hp3, kn3, 7.2, 5.4, _R_SHORT_RGB),
                (1, kn3, an3, 5.4, 3.5, _SKIN_RGB),
                (2, an3, to3, 4.6, 3.6, _R_SHOE_RGB)):
            t = _tube(a, b, r0, r1)
            if t:
                pieces.append([t[0], t[1], t[2], _solid(col)])
    return pieces


_BIKE_RIDER_CACHE = {}


def load_bike_rider(frame_key, wheel_key, jersey_key, data_root, cap=20000):
    """车库那种定格：整车 + 骑手（当前车衣）。"""
    ck = (frame_key, wheel_key, jersey_key, data_root, cap)
    if ck in _BIKE_RIDER_CACHE:
        return _BIKE_RIDER_CACHE[ck]
    pieces, wheels = [], []
    fdir = find_model_dir("frame", frame_key, data_root) if frame_key else ""
    fpieces = _frame_pieces(fdir) if fdir else []
    if fpieces:
        fr_ax, rr_ax = _axles(fpieces)
        pieces += fpieces
        wdir = find_model_dir("wheel", wheel_key, data_root) if wheel_key else ""
        if wdir:
            wf = _wheel_pieces(wdir, fr_ax, "front")
            wr = _wheel_pieces(wdir, rr_ax, "rear")
            if wf:
                wheels.append((fr_ax[0], fr_ax[1], _wheel_geo(wf[0][0], fr_ax)))
            if wr:
                wheels.append((rr_ax[0], rr_ax[1], _wheel_geo(wr[0][0], rr_ax)))
            pieces += wf + wr
    scene = None
    if pieces:
        pieces += _rider_riding_pieces(jersey_key, data_root)
        scene = _compose(pieces, data_root, cap)
        scene["wheels"] = wheels
        scene["has_wheels"] = bool(wheels)
        scene["kind"] = "bike_rider"
    _BIKE_RIDER_CACHE[ck] = scene
    return scene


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


def _vertex_normals(V, tris):
    """顶点法线（面法线按面积累加），贴图渲染时按像素插值，才不会一片片硬折面。"""
    p0, p1, p2 = V[tris[:, 0]], V[tris[:, 1]], V[tris[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)            # 长度≈2×面积，天然带面积权重
    vn = np.zeros_like(V)
    for k in range(3):
        np.add.at(vn, tris[:, k], fn)
    ln = np.linalg.norm(vn, axis=1)
    ln[ln < 1e-9] = 1.0
    return vn / ln[:, None]


def _shade_terms(nx, ny, nz):
    """Zwift 那种三点棚拍光照：主光 + 补光 + 高光 + 顶光 + 轮廓光。"""
    d1 = np.abs(nx * _LIGHT[0] + ny * _LIGHT[1] + nz * _LIGHT[2])
    d2 = np.abs(nx * _LIGHT2[0] + ny * _LIGHT2[1] + nz * _LIGHT2[2])
    hd = np.abs(nx * _HALF[0] + ny * _HALF[1] + nz * _HALF[2])
    spec = hd ** 12 * 0.16
    up = 0.5 - 0.5 * ny
    rim = np.clip(1.0 - np.abs(nz), 0.0, 1.0) ** 3.0 * 0.10
    return np.clip(0.36 + 0.44 * d1 + 0.16 * d2 + spec + 0.10 * up + rim, 0.0, 1.04)


def _raster_textured(S, U, tris, tids, texes, VN, tone, RW, RH, DZ=None):
    """逐像素贴图光栅化：UV 插值 + 最近邻采样 + 逐像素法线光照。

    给了 `DZ`（每个三角面三个顶点的视空间深度）就走 z-buffer，
    车把那种细密曲面才不会互相盖错、糊成条纹。
    """
    buf = np.zeros((RH, RW, 4), dtype=np.uint8)
    zbuf = np.full((RH, RW), np.inf, dtype=np.float32)
    has_z = DZ is not None
    ys_all = np.arange(RH, dtype=np.float32)[:, None] + 0.5
    xs_all = np.arange(RW, dtype=np.float32)[None, :] + 0.5
    P0 = S[tris[:, 0]]
    e1 = S[tris[:, 1]] - P0
    e2 = S[tris[:, 2]] - P0
    det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    ok = np.abs(det) > 1e-6
    for i in np.nonzero(ok)[0]:
        p = P0[i]
        a1, a2 = e1[i], e2[i]
        d = det[i]
        x0 = int(max(np.floor(p[0] + min(0, a1[0], a2[0]) - 0.5), 0))
        x1 = int(min(np.ceil(p[0] + max(0, a1[0], a2[0]) - 0.5) + 1, RW))
        y0 = int(max(np.floor(p[1] + min(0, a1[1], a2[1]) - 0.5), 0))
        y1 = int(min(np.ceil(p[1] + max(0, a1[1], a2[1]) - 0.5) + 1, RH))
        if x1 <= x0 or y1 <= y0:
            continue
        px = xs_all[0, x0:x1] - p[0]
        py = ys_all[y0:y1, 0] - p[1]
        PX = px[None, :]
        PY = py[:, None]
        w1 = (PX * a2[1] - PY * a2[0]) / d
        w2 = (a1[0] * PY - a1[1] * PX) / d
        w0 = 1.0 - w1 - w2
        raster = (w0 >= -0.002) & (w1 >= -0.002) & (w2 >= -0.002)
        if not raster.any():
            continue
        ti = tids[i]
        uv3 = U[tris[i]]
        uu = w0 * uv3[0, 0] + w1 * uv3[1, 0] + w2 * uv3[2, 0]
        vv = w0 * uv3[0, 1] + w1 * uv3[1, 1] + w2 * uv3[2, 1]
        n3 = VN[tris[i]]
        nx = w0 * n3[0, 0] + w1 * n3[1, 0] + w2 * n3[2, 0]
        ny = w0 * n3[0, 1] + w1 * n3[1, 1] + w2 * n3[2, 1]
        nz = w0 * n3[0, 2] + w1 * n3[1, 2] + w2 * n3[2, 2]
        shade = _shade_terms(np.abs(nx), ny, np.abs(nz)) * tone[i]
        if ti >= 0 and texes:
            tex = texes[ti]
            th, tw = tex.shape[:2]
            sx = np.clip(((uu % 1.0) * (tw - 1)).astype(np.int32), 0, tw - 1)
            sy = np.clip(((vv % 1.0) * (th - 1)).astype(np.int32), 0, th - 1)
            col = tex[sy, sx] * shade[..., None]
        else:
            col = np.empty(shade.shape + (3,))
            col[...] = 170.0
            col *= shade[..., None]
        sub = buf[y0:y1, x0:x1]
        win = raster
        if has_z:
            z3 = DZ[i]
            dz = w0 * z3[0] + w1 * z3[1] + w2 * z3[2]
            zb = zbuf[y0:y1, x0:x1]
            win = raster & (dz < zb)
            zb[win] = dz[win]
        sub[win, :3] = np.clip(col[win], 0, 255).astype(np.uint8)
        sub[win, 3] = 255
    return buf


def render(scene, size, yaw=0.6, pitch=-0.10, zoom=1.0, bg=(246, 247, 249),
           fov=26.0, spin_light=True, cull=True, ss=1.0, grad=None,
           shadow=True, boost=1.0, rings=False, reflection=True, textured=True):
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
    uv = scene.get("uv")
    tid = scene.get("tid")
    texes = scene.get("texes") or []
    if cull:
        # 相机在 -Z 方向，法线朝相机才可见（消除三角带缝合出的薄片）
        keep = n[:, 2] < 0
        if keep.sum() < 64:
            keep[:] = True
        tris = tris[keep]
        n = n[keep]
        if fcol is not None:
            fcol = fcol[keep]
        if tid is not None:
            tid = tid[keep]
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
    tone = (0.80 + 0.26 * yn[tris].mean(1)) * (1.0 if boost == 1.0 else boost)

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
    if textured and tid is not None and uv is not None and texes:
        to = tris[order]
        VN = _vertex_normals(V, to)
        arr = _raster_textured(S, uv, to, tid[order], texes, VN, tone[order], RW, RH,
                               DZ=V[to][:, :, 2].astype(np.float32))
        layer = Image.fromarray(arr, "RGBA")
        del dL
        base = Image.alpha_composite(base, layer)
        out = base.convert("RGB")
        if k > 1:
            out = out.resize((W, H), Image.LANCZOS)
        return (out, rgs) if rings else out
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











