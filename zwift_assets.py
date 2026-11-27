# -*- coding: utf-8 -*-
"""Zwift 客户端资源读取：.wad 解包 + .tgax(DXT) 解码为 PIL Image。

仅使用标准库 + Pillow。供 bot_studio.py 的“装备库”页面使用。
"""
import os
import struct
import sys
import threading
import zlib

HEADER_SIZE = 0x100
TABLE_SIZE = 0x2000
ENTRY_NAME_SIZE = 0x60
ENTRY_ALIGN = 0x40

ZWIFT_ASSETS = r"D:\Zwift\assets"


class WadError(Exception):
    pass


# ---------------- wad 解压（QFS/RefPack 风格 LZ） ----------------
def _simple_chunk(src, pos, out):
    length = src[pos]
    pos += 1
    if length:
        length += 2
    else:
        length = src[pos] | (src[pos + 1] << 8)
        pos += 2
    out += src[pos:pos + length]
    return pos + length


def _copy_chunk(src, pos, out):
    b0 = src[pos]
    kind = b0 & 0xE0
    if kind < 0xC0:
        trailing = b0 & 3
        length = (b0 >> 5) + 4
        offset = src[pos + 1] | ((b0 & 0xC) << 6)
        pos += 2
    elif kind == 0xC0:
        b1 = src[pos + 1]
        trailing = b1 & 3
        length = (b0 & 0x1F) + 4
        offset = src[pos + 2] | ((b1 & 0xFC) << 6)
        pos += 3
    elif kind == 0xE0:
        length = (b0 & 0xF) + 3
        if b0 & 0xF:
            b1 = src[pos + 1]
            trailing = b1 & 3
            offset = src[pos + 2] | ((b1 & 0xFC | ((b0 & 0x10) << 4)) << 6)
            pos += 3
        else:
            length = src[pos + 1] + 18
            if length <= 0x12:
                length = src[pos + 3] | (src[pos + 2] << 8)
                trailing = src[pos + 4] & 3
                offset = src[pos + 5] | ((src[pos + 4] & 0xFC | ((b0 & 0x10) << 4)) << 6)
                pos += 6
            else:
                trailing = src[pos + 2] & 3
                offset = src[pos + 3] | ((src[pos + 2] & 0xFC | ((b0 & 0x10) << 4)) << 6)
                pos += 4
    else:
        raise WadError("bad compressed block 0x%02x" % b0)
    start = len(out) - offset
    if start < 0:
        raise WadError("back reference before the start of the data")
    if offset >= length:
        out += out[start:start + length]
    else:
        for i in range(length):
            out.append(out[start + i])
    return pos, trailing


def decompress(src):
    out = bytearray()
    pos = _simple_chunk(src, 0, out)
    size = len(src)
    while pos < size:
        pos, trailing = _copy_chunk(src, pos, out)
        if trailing != 3 and pos < size:
            if trailing:
                out += src[pos:pos + trailing]
                pos += trailing
            else:
                pos = _simple_chunk(src, pos, out)
    return bytes(out)


def read_wad(path):
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"ZWF!":
        raise WadError("%s is not a zwift wad" % path)
    crc, _ver, size, comp_size = struct.unpack_from("<4I", raw, 0xF0)
    data = decompress(raw[HEADER_SIZE:HEADER_SIZE + comp_size])
    actual = zlib.crc32(data, 0xFFFFFFFF)
    if len(data) != size or actual != crc:
        raise WadError("%s: size/crc mismatch" % path)
    return data


def entries(data):
    pos = TABLE_SIZE
    while pos + 4 + ENTRY_NAME_SIZE + 8 + 0x54 <= len(data):
        name = data[pos + 4:pos + 4 + ENTRY_NAME_SIZE].split(b"\0")[0].decode("ascii", "replace")
        size = struct.unpack_from("<I", data, pos + 4 + ENTRY_NAME_SIZE + 4)[0]
        start = pos + 4 + ENTRY_NAME_SIZE + 8 + 0x54
        yield name.replace("\\", "/"), data[start:start + size]
        pos = start + size
        pos += -size % ENTRY_ALIGN


# ---------------- tgax 解码 ----------------
def _rgb565(c):
    r = ((c >> 11) & 0x1F) * 255 // 31
    g = ((c >> 5) & 0x3F) * 255 // 63
    b = (c & 0x1F) * 255 // 31
    return r, g, b


def _decode_dxt1_block(buf, out, ox, oy, w, h):
    c0, c1, bits = struct.unpack_from("<HHI", buf)
    r0, g0, b0 = _rgb565(c0)
    r1, g1, b1 = _rgb565(c1)
    palette = [(r0, g0, b0, 255), (r1, g1, b1, 255)]
    if c0 > c1:
        palette.append(((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3, 255))
        palette.append(((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3, 255))
    else:
        palette.append(((r0 + r1) // 2, (g0 + g1) // 2, (b0 + b1) // 2, 255))
        palette.append((0, 0, 0, 0))
    for py in range(4):
        for px in range(4):
            idx = (bits >> (2 * (py * 4 + px))) & 3
            x, y = ox + px, oy + py
            if x < w and y < h:
                out[y][x] = palette[idx]


def _decode_dxt5_block(buf, out, ox, oy, w, h):
    a0, a1 = buf[0], buf[1]
    abits = struct.unpack_from("<Q", buf, 2)[0]  # 48 bit
    alphas = [a0, a1]
    if a0 > a1:
        for i in range(1, 7):
            alphas.append(((7 - i) * a0 + i * a1) // 7)
        alphas.append(0)
    else:
        for i in range(1, 5):
            alphas.append(((5 - i) * a0 + i * a1) // 5)
        alphas.append(0)
        alphas.append(255)
    c0, c1, bits = struct.unpack_from("<HHI", buf, 8)
    r0, g0, b0 = _rgb565(c0)
    r1, g1, b1 = _rgb565(c1)
    cols = [(r0, g0, b0), (r1, g1, b1),
            ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3),
            ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3)]
    for py in range(4):
        for px in range(4):
            idx = (bits >> (2 * (py * 4 + px))) & 3
            n = py * 4 + px
            if n < 3:
                ai = (abits & 7)
                abits >>= 3
            else:
                ai = (abits & 7)
                abits >>= 3
            r, g, b = cols[idx]
            x, y = ox + px, oy + py
            if x < w and y < h:
                out[y][x] = (r, g, b, alphas[ai])


def export_flags(dest_dir, size=(64, 32)):
    """把客户端 UI/flags/*.tgax|ztx 导出为 PNG（默认 64×32），返回写出数量。"""
    wad = os.path.join(ZWIFT_ASSETS, "UI", "flags", "flags.wad")
    if not os.path.isfile(wad):
        return 0
    rev = {"uk": "gb", "esp": "es", "kor": "kr", "nor": "no", "nzl": "nz",
           "swe": "se", "swz": "ch", "uae": "ae", "usa": "us", "can": "ca"}
    os.makedirs(dest_dir, exist_ok=True)
    cnt = 0
    try:
        for name, content in entries(read_wad(wad)):
            base = os.path.basename(name).rsplit(".", 1)[0].lower()
            if base == "noflag":
                continue
            iso = rev.get(base, base)
            target = os.path.join(dest_dir, iso + ".png")
            if os.path.isfile(target):
                continue
            try:
                if name.lower().endswith(".ztx"):
                    content = ztx_to_tgax(content)
                im = tgax_to_image(content)
            except Exception:
                continue
            im = im.resize(size, 1)
            im.save(target)
            cnt += 1
    except Exception:
        pass
    return cnt


def ztx_to_tgax(data):
    """'.ztx' = 16 字节头（ZHR\\x01 + u64 解压长度 + 4 字节保留）+ zlib 流"""
    if data[:4] != b"ZHR\x01":
        raise WadError("not a ztx stream")
    size = struct.unpack_from("<Q", data, 4)[0]
    body = zlib.decompress(data[16:])
    if size and len(body) != size:
        pass  # 长度以实际解压为准
    return body


def tgax_size(data):
    """返回 (width, height, type, levels)"""
    if len(data) < 18:
        return None
    _d0, _d2, _u0, _u1, w, h, typ = struct.unpack_from("<HHIIHHH", data, 0)
    return w, h, typ, data


def tgax_prefix_len(data):
    """tgax 头第 1 个 u16 是「跳过多少字节才是 DXT 数据」。
    少数贴图（如 Wheel_BlackIncThreeZero2026）这里是 14，不跳过会解成彩色噪声。"""
    if len(data) < 18:
        return 0
    d0 = struct.unpack_from("<H", data, 0)[0]
    return d0 if 0 < d0 <= 64 and 18 + d0 <= len(data) else 0


def tgax_to_image(data):
    """tgax -> PIL.Image (RGBA)。type==24 为 DXT1，其它按 DXT5。"""
    from PIL import Image
    w, h, typ, _ = tgax_size(data)
    if not w or not h or w > 4096 or h > 4096:
        raise ValueError("bad tgax header")
    block_bytes = 8 if typ == 24 else 16
    payload = data[18 + tgax_prefix_len(data):]

    # 计算 mip 层数（同时校验总长度）
    div_candidates = []
    n = 1
    while n <= 12:
        total = 0
        wl, hl = w, h
        for _ in range(n):
            total += block_bytes * ((wl + 3) // 4) * ((hl + 3) // 4)
            wl = max(1, wl >> 1)
            hl = max(1, hl >> 1)
        div_candidates.append((n, total))
        n += 1
    levels = None
    for n, total in div_candidates:
        if total == len(payload):
            levels = n
            break
    if levels is None:
        levels = 1
        for n, total in div_candidates:
            if total <= len(payload):
                levels = n
                break

    img = [[(0, 0, 0, 0)] * w for _ in range(h)]
    off = 0
    decode = _decode_dxt1_block if typ == 24 else _decode_dxt5_block
    wl, hl = w, h
    for lv in range(levels):
        bw = (wl + 3) // 4
        bh = (hl + 3) // 4
        for by in range(bh):
            for bx in range(bw):
                if off + block_bytes > len(payload):
                    break
                if lv == 0:
                    decode(payload[off:off + block_bytes], img, bx * 4, by * 4, w, h)
                off += block_bytes
        wl = max(1, wl >> 1)
        hl = max(1, hl >> 1)

    pil = Image.new("RGBA", (w, h))
    pil.putdata([img[y][x] for y in range(h) for x in range(w)])
    return pil


def _dxt_palette(c0, c1):
    """RGB565 两色 → (n,4,3) 调色板（DXT1 三色模式按 50% 混合近似）。"""
    import numpy as np
    r0 = ((c0 >> 11) & 0x1F).astype(np.int32)
    g0 = ((c0 >> 5) & 0x3F).astype(np.int32)
    b0 = (c0 & 0x1F).astype(np.int32)
    r1 = ((c1 >> 11) & 0x1F).astype(np.int32)
    g1 = ((c1 >> 5) & 0x3F).astype(np.int32)
    b1 = (c1 & 0x1F).astype(np.int32)
    out = []
    for r, g, b in ((r0, g0, b0), (r1, g1, b1)):
        rr = (r << 3) | (r >> 2)
        gg = (g << 2) | (g >> 4)
        bb = (b << 3) | (b >> 2)
        out.append(np.stack([rr, gg, bb], 1))
    p0, p1 = out
    four = (c0 > c1).astype(bool)
    p2 = np.where(four[:, None], (2 * p0 + p1) // 3, (p0 + p1) // 2)
    p3 = np.where(four[:, None], (p0 + 2 * p1) // 3, p0)
    return np.stack([p0, p1, p2, p3], 1).astype(np.uint8)


def tgax_to_array(data):
    """tgax -> (H,W,3) uint8，numpy 批量解 DXT 基础层（比逐块 PIL 拼图快一个量级）。

    只解第一层 mip（预览取色用不到更小的层），也不还原 alpha。
    """
    import numpy as np
    w, h, typ, _ = tgax_size(data)
    if not w or not h or w > 4096 or h > 4096:
        raise ValueError("bad tgax header")
    block = 8 if typ == 24 else 16
    payload = data[18 + tgax_prefix_len(data):]
    bw, bh = (w + 3) // 4, (h + 3) // 4
    n = bw * bh
    if len(payload) < n * block:
        raise ValueError("short tgax payload")
    b = np.frombuffer(payload[:n * block], dtype=np.uint8).reshape(n, block)
    cul = np.ascontiguousarray(b[:, 0:4]).view("<u4").ravel()
    c0 = (cul & 0xFFFF).astype(np.uint16)
    c1 = ((cul >> 16) & 0xFFFF).astype(np.uint16)
    pal = _dxt_palette(c0, c1)                       # (n,4,3)
    off = 4 if typ == 24 else 12
    ib = np.ascontiguousarray(b[:, off:off + 4]).view("<u4").ravel()
    idx = ((ib[:, None] >> (np.arange(16, dtype=np.uint32) * 2)) & 3)   # (n,16)
    cols = pal[np.arange(n)[:, None], idx]           # (n,16,3)
    arr = cols.reshape(bh, bw, 4, 4, 3).transpose(0, 2, 1, 3, 4)
    arr = arr.reshape(bh * 4, bw * 4, 3)[:h, :w]
    return np.ascontiguousarray(arr)


# ---------------- 索引与缓存 ----------------
_INDEX_NAME = "wad_index.json"


def find_zwift_root():
    """自动定位 Zwift 客户端安装根（需同时存在 assets 与 data 子目录）。"""
    cands = [os.environ.get("ZWIFT_ROOT") or ""]
    for d in "CDEFGHIJ":
        cands.append("%s:\\Zwift" % d)
        cands.append("%s:\\Games\\Zwift" % d)
        cands.append("%s:\\Program Files\\Zwift" % d)
    for c in cands:
        c = (c or "").strip()
        if not c:
            continue
        if os.path.isdir(os.path.join(c, "assets")) and os.path.isdir(os.path.join(c, "data")):
            return c
    return ""


def client_signature(assets_root, data_root=None):
    """客户端资源指纹：wad 数量 / ztx 数量 / 根路径，用于判断索引是否需要重建。"""
    wads = ztx = 0
    if assets_root and os.path.isdir(assets_root):
        for dp, _dn, fns in os.walk(assets_root):
            wads += sum(1 for f in fns if f.lower().endswith(".wad"))
    if data_root and os.path.isdir(data_root):
        for dp, _dn, fns in os.walk(data_root):
            ztx += sum(1 for f in fns if f.lower().endswith(".ztx"))
    return {"assets": os.path.abspath(assets_root) if assets_root else "",
            "data": os.path.abspath(data_root) if data_root else "",
            "wads": wads, "ztx": ztx}


def build_index(assets_root=ZWIFT_ASSETS, data_root=None):
    """扫描 assets 下的 UI/Humans/Bikes wad，建立 <基名小写> -> (wad 相对路径, 条目名) 索引。
    另外把客户端 data 目录里已解包的缩略图 PNG 也纳入（以 '@' 开头表示直接文件）。"""
    idx = {}
    roots = ["UI", "Humans", "Bikes"]
    for r in roots:
        base = os.path.join(assets_root, r)
        if not os.path.isdir(base):
            continue
        for dp, _dn, fns in os.walk(base):
            for fn in fns:
                if not fn.lower().endswith(".wad"):
                    continue
                full = os.path.join(dp, fn)
                try:
                    data = read_wad(full)
                    ents = entries(data)
                except Exception:
                    continue
                rel = os.path.relpath(full, assets_root)
                for name, content in ents:
                    if not name.lower().endswith(".tgax"):
                        continue
                    key = os.path.basename(name)[:-5].lower()
                    idx.setdefault(key, [rel.replace("\\", "/"), name, len(content)])
    if data_root and os.path.isdir(data_root):
        for dp, _dn, fns in os.walk(data_root):
            for fn in fns:
                low = fn.lower()
                if low.endswith((".png", ".jpg")):
                    full = os.path.join(dp, fn)
                    key = os.path.splitext(fn)[0].lower()
                    idx[key] = ["@" + full, fn]
                elif low.endswith(".ztx"):
                    # 客户端已解包的 UI 缩略图（Customization 等），直接解码
                    full = os.path.join(dp, fn)
                    key = os.path.splitext(fn)[0].lower()
                    idx.setdefault(key, ["@ztx:" + full, fn])
    return idx


def load_index(cache_path):
    import json
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


class AssetStore:
    """按需读取 wad、解码 tgax 并缓存为 PNG。"""

    def __init__(self, cache_dir, index_path=None, assets_root=ZWIFT_ASSETS, data_root=None):
        self.assets_root = assets_root or ZWIFT_ASSETS
        self.data_root = data_root or os.path.join(os.path.dirname(self.assets_root.rstrip("\\/")), "data")
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.index_path = index_path or os.path.join(cache_dir, _INDEX_NAME)
        self.meta_path = self.index_path[:-5] + "_meta.json"
        self.index = load_index(self.index_path)
        self._wad_cache = {}
        self._lock = threading.Lock()

    def _meta_ok(self):
        """索引是否与当前客户端目录/资源数量一致。"""
        import json
        try:
            with open(self.meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            return False
        return meta == client_signature(self.assets_root, self.data_root)

    def ensure_index(self, progress=None, force=False):
        if self.index and not force and self._meta_ok():
            return self.index
        if progress:
            progress("正在扫描客户端资源（assets 下 wad + data 下缩略图），首次约 30-40 秒…")
        idx = build_index(self.assets_root, self.data_root)
        self.index = idx
        try:
            import json
            with open(self.index_path, "w", encoding="utf-8") as f:
                json.dump(idx, f)
            with open(self.meta_path, "w", encoding="utf-8") as f:
                json.dump(client_signature(self.assets_root, self.data_root), f)
        except Exception:
            pass
        return idx

    def _wad(self, rel):
        with self._lock:
            d = self._wad_cache.get(rel)
        if d is not None:
            return d
        d = read_wad(os.path.join(self.assets_root, *rel.split("/")))
        with self._lock:
            self._wad_cache[rel] = d
            if len(self._wad_cache) > 6:
                self._wad_cache.pop(next(iter(self._wad_cache)))
        return d

    def image(self, key, size=None):
        """返回 PIL Image，或 None。key 为贴图基名（不含扩展名）。"""
        from PIL import Image
        png = os.path.join(self.cache_dir, key.lower() + ".png")
        if os.path.isfile(png):
            try:
                im = Image.open(png)
                im.load()
                return im.convert("RGBA")
            except Exception:
                pass
        ent = (self.index or {}).get(key.lower())
        if not ent:
            return None
        rel, name = ent[0], ent[1]
        if rel.startswith("@ztx:"):
            try:
                with open(rel[5:], "rb") as f:
                    data = ztx_to_tgax(f.read())
                im = tgax_to_image(data)
            except Exception:
                return None
            try:
                im.save(png)
            except Exception:
                pass
            return im.convert("RGBA")
        if rel.startswith("@"):                 # data 目录里已解包的 PNG
            try:
                im = Image.open(rel[1:])
                im.load()
            except Exception:
                return None
            try:
                im.save(png)
            except Exception:
                pass
            return im.convert("RGBA")
        try:
            data = dict(entries(self._wad(rel)))[name]
            if name.lower().endswith(".ztx"):
                data = ztx_to_tgax(data)
            im = tgax_to_image(data)
        except Exception:
            return None
        try:
            im.save(png)
        except Exception:
            pass
        return im
