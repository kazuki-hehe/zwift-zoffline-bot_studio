# -*- coding: utf-8 -*-
"""装备库：从 Zwift 客户端 GameDictionary.xml 取装备清单，
并用 assets 里的 wad 缩略图（.tgax/.ztx）做可视化。

对外主要接口：
    GearDB(tools_dir)                  -> .cats, .items_by_cat, .resolve(id)
    db.image_for(item)                -> PIL.Image|None （带磁盘缓存）
"""
import os
import re
import json
import threading
import xml.etree.ElementTree as ET

import zwift_assets as za

DICT_NAME = "GameDictionary.xml"
DICT_URLS = ["http://cdn.zwift.com/gameassets/GameDictionary.xml",
             "https://cdn.zwift.com/gameassets/GameDictionary.xml"]

CATS = [
    ("frame", "车 架", "FRAME", "frame_zwiftcarbon", "bike_frame"),
    ("wheel", "轮 组", "WHEEL", "wheel_bontrager", "bike_wheel_front"),
    ("jersey", "车 衣", "JERSEY", "custom_icon_jersey", "ride_jersey"),
    ("helmet", "头 盔", "HELMET", "zwifthelmet", "ride_helmet_type"),
    ("glasses", "眼 镜", "GLASS", "glasses_generic01", "glass_type"),
    ("shoes", "鞋 子", "SHOE", "zwiftshoe", "ride_shoes_type"),
    ("socks", "袜 子", "SOCK", "custom_icon_socks", "ride_socks_type"),
]

# ISO2 -> Zwift flags.wad 文件名（不规则的那几个）
FLAG_ALIASES = {"gb": "uk", "es": "esp", "kr": "kor", "no": "nor", "nz": "nzl",
                "se": "swe", "ch": "swz", "ae": "uae", "us": "usa", "ca": "can"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def flag_key(iso2):
    iso = (iso2 or "").lower()
    return FLAG_ALIASES.get(iso, iso)


class GearDB:
    def __init__(self, tools_dir, assets_root=None, verbose=False, progress=None):
        self.tools_dir = tools_dir
        if assets_root is None:
            root = za.find_zwift_root()
            assets_root = (os.path.join(root, "assets") if root else za.ZWIFT_ASSETS)
            self.zwift_root = root or os.path.dirname(assets_root.rstrip("\\/"))
        else:
            self.zwift_root = os.path.dirname(str(assets_root).rstrip("\\/"))
        self.assets_root = assets_root
        self.data_root = os.path.join(self.zwift_root, "data")
        self.cache_dir = os.path.join(tools_dir, "gear_cache")
        self.index_path = os.path.join(self.cache_dir, "asset_index_v2.json")
        self.dict_path = os.path.join(self.tools_dir, DICT_NAME)
        self.store = za.AssetStore(self.cache_dir, self.index_path, self.assets_root, self.data_root)
        self.items = {}          # cat -> [item...]
        self.by_id = {}          # 全局 id -> item
        self._img = {}
        self._img_cache = {}
        self._lock = threading.Lock()
        self.error = ""
        self.progress = progress
        self._load_dict(verbose)

    # ---------- 字典 ----------
    def _load_dict(self, verbose=False):
        if not self.assets_root or not os.path.isdir(self.assets_root):
            self.error = ("找不到 Zwift 客户端资源目录（assets）。\n"
                          "可在环境变量 ZWIFT_ROOT 指向客户端根目录，例如 D:\\Zwift。")
            return
        if not os.path.isfile(self.dict_path):
            import urllib.request
            for u in DICT_URLS:
                try:
                    urllib.request.urlretrieve(u, self.dict_path)
                    break
                except Exception:
                    continue
        try:
            root = ET.parse(self.dict_path).getroot()
        except Exception as ex:
            self.error = "装备字典缺失或无法解析：%s" % ex
            return
        idx = self.store.ensure_index(progress=self.progress)
        for cat, _label, tag_front, _icon, _field in CATS:
            tags = {"FRAME": ["BIKEFRAMES"],
                    "WHEEL": ["BIKEFRONTWHEELS", "BIKEREARWHEELS"],
                    "JERSEY": ["JERSEYS"],
                    "HELMET": ["HEADGEARS"],
                    "GLASS": ["GLASSES"],
                    "SHOE": ["BIKESHOES"],
                    "SOCK": ["SOCKS"]}[tag_front]
            rows = []
            seen = set()
            for tag in tags:
                node = root.find(tag)
                if node is None:
                    continue
                for it in node:
                    try:
                        sid = int(it.get("signature") or 0)
                    except Exception:
                        continue
                    if not sid or sid in seen:
                        continue
                    seen.add(sid)
                    name = (it.get("name") or "").strip()
                    brand = (it.get("brand") or "").strip()
                    img = self._resolve_icon(cat, tag, it, idx)
                    rows.append({"id": sid, "name": name, "brand": brand,
                                 "cat": cat, "img": img,
                                 "year": it.get("modelYear") or "",
                                 "cls": it.get("bikeClass") or ""})
            rows.sort(key=lambda r: ((r["brand"] or r["name"]).lower(), r["name"].lower()))
            self.items[cat] = rows
            for r in rows:
                self.by_id.setdefault(r["id"], r)
        if verbose:
            for cat, rows in self.items.items():
                n = sum(1 for r in rows if r["img"])
                print("  %-8s %4d 条, 有图 %4d" % (cat, len(rows), n))

    SRC_HINT = {
        "jersey": ("jersey", "accessories/jerseys"),
        "helmet": ("helmet", "hats", "headgear"),
        "glasses": ("glasses", "accessories/glasses"),
        "shoes": ("shoes", "accessories/shoes", "cyclingshoe"),
        "socks": ("socks", "accessories/socks"),
        "frame": ("frame", "customization/frames"),
        "wheel": ("wheel", "customization/wheels"),
    }

    def _ok_key(self, idx, k, cat=""):
        """过滤掉国旗、材质贴图等会引起张冠李戴的键。"""
        ent = idx.get(k)
        if not ent:
            return False
        src = str(ent[0]).lower().replace("\\", "/")
        if "flags" in src:
            return False
        # 材质贴图（漫反射/法线/DM/NM）不是缩略图
        if k.endswith(("_d", "_n", "_nm", "_dm", "_diffuse", "_normal", "nml", "diffuse")):
            return False
        # 车架/轮组/眼镜只认带类目前缀的缩略图键
        need_prefix = {"frame": "frame_", "wheel": "wheel_", "glasses": "glasses_"}.get(cat)
        if need_prefix and not k.startswith(need_prefix):
            return False
        hints = self.SRC_HINT.get(cat)
        if hints and not need_prefix:
            # 服饰类：来源必须是 UI 缩略图目录，避免命中 diffuse/normal 贴图
            if not any(h in src for h in hints):
                return False
        return True

    def _resolve_icon(self, cat, tag, it, idx):
        img = (it.get("imageName") or "").lower()
        cands_img = []
        if img:
            cands_img = [img, img + "_thumb"]
            if img.endswith("_thumb"):
                cands_img.append(img[:-6])
            cands_img.append(img.replace("_thumb", ""))
        for cand in cands_img:
            if cand in idx and self._ok_key(idx, cand, cat):
                return cand
        brand = it.get("brand") or ""
        name = it.get("name") or ""
        year = (it.get("modelYear") or "").strip()
        # 名称里常把品牌重复进标题，先剥掉
        base = name
        if brand and norm(base).startswith(norm(brand)):
            base = re.sub(r"^\s*" + re.escape(brand) + r"\s*", "", base, flags=re.I)
        m = re.search(r"\b(19|20)\d{2}\b", base)
        if m:
            base = base[:m.start()].strip()
        if not base:
            base = name
        prefix = {"frame": "frame_", "wheel": "wheel_", "glasses": "glasses_"}.get(cat)
        if prefix:
            words = base.split()
            cands = []
            for combo in (brand + base, brand + "".join(words), base,
                          brand, brand + "".join(words[:2])):
                for suf in (norm(year), "") if year else ("",):
                    k = prefix + norm(combo) + suf
                    if len(k) > len(prefix) and k not in cands:
                        cands.append(k)
            for k in cands:
                if k in idx and self._ok_key(idx, k, cat):
                    return k
            toks = norm(brand + base)
            for ln in range(len(toks) - 1, 5, -1):
                k = prefix + toks[:ln]
                if k in idx and self._ok_key(idx, k, cat):
                    return k
            # 年份不一致时退一步：同品牌同型号不同年款（仍以名称前缀为准，取最短的一条）
            if toks:
                hits = [k for k in idx if k.startswith(prefix + toks) and self._ok_key(idx, k, cat)]
                if hits:
                    return min(hits, key=len)
            return None
        # 头盔 / 鞋 / 袜 / 车衣：只认同名（可带年份或 _thumb），绝不模糊，避免张冠李戴
        cats_pool = {"helmet": ["", "helmet_"], "shoes": ["", "shoe_", "cyclingshoe_", "cyclingshoes_"],
                     "socks": ["", "sock_"], "jersey": ["", "jersey_"]}.get(cat, [""])
        toks_all = [norm(brand + base), norm(base), norm(brand + name), norm(name)]
        for p in cats_pool:
            for toks in toks_all:
                if not toks:
                    continue
                for k in (p + toks + norm(year), p + toks, p + toks + "_thumb",
                          p + toks + norm(year) + "_thumb"):
                    if k in idx and self._ok_key(idx, k, cat):
                        return k
        return None

    # ---------- 图片 ----------
    def image(self, key):
        if not key:
            return None
        if key in self._img_cache:
            return self._img_cache[key]
        im = self.store.image(key)
        if im is not None:
            self._img_cache[key] = im
        return im

    @staticmethod
    def _cut_white(im, thresh=232, soft=18):
        from PIL import Image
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

    def _thumb3d(self, item, key):
        """客户端 UI 没有这张车架图时，用 3D 管线现渲一张（和车库里的实时预览同一套模型）。"""
        cat = item.get("cat")
        if cat != "frame":
            return None
        cache = os.path.join(self.cache_dir, "thumb3d")
        path = os.path.join(cache, key + ".png")
        try:
            from PIL import Image
            if os.path.isfile(path):
                im = Image.open(path).convert("RGBA")
                im.info["z3d"] = True
                return im
        except Exception:
            return None
        try:
            import zwift_3d as z3d
            sc = z3d.load_bike(key, None, self.data_root, cap=9000)
            if not sc:
                return None
            im = z3d.render(sc, (240, 200), yaw=0.62, pitch=-0.03, zoom=1.10,
                            bg=(233, 235, 238), ss=1.4, shadow=False, reflection=False,
                            rings=False, boost=1.0)
            im = im.convert("RGB")
            im.info["z3d"] = True
            os.makedirs(cache, exist_ok=True)
            im.save(path)
            return im
        except Exception:
            return None

    def image_for(self, item):
        """装备图。车衣/袜子若拿到的是 UV 贴图（1024² 多联版），裁出左上角单件正面。"""
        if not item:
            return None
        key = item.get("img")
        if not key:
            return None
        ck = "c:" + key
        if ck in self._img_cache:
            return self._img_cache[ck]
        im = self.image(key)
        if im is None or (item.get("cat") == "frame" and self._too_dark(im)):
            im3 = self._thumb3d(item, key)
            if im3 is not None:
                self._img_cache[ck] = im3
                return im3
        if im is None:
            return None
        if item.get("cat") in ("jersey", "socks") and not key.endswith("_thumb"):
            w, h = im.size
            if w >= 512 and h >= 512:
                im = im.crop((0, 0, w // 2, h // 2))
                im = self._cut_white(im)
        self._img_cache[ck] = im
        return im

    @staticmethod
    def _too_dark(im):
        """这张客户端图在浅色卡片上能不能看：过黑、全白线稿、或者几乎是空的，都算不能。"""
        try:
            a = im.convert("RGBA")
            px = list(a.getchannel("A").resize((32, 32)).getdata())
            if min(px) < 250:
                cover = sum(1 for v in px if v > 40) / float(len(px))
                if cover < 0.16:
                    return True
                op = a.convert("RGB").resize((32, 32))
                vals = [sum(p) / 3.0 for p, al in zip(list(op.getdata()), px) if al > 40]
                if not vals:
                    return True
                mean = sum(vals) / len(vals)
                return mean < 26 or mean > 206
            g = im.convert("L").resize((32, 32))
            return (sum(g.getdata()) / 1024.0) < 38
        except Exception:
            return False

    def cat_icon(self, cat):
        icon = next((c[3] for c in CATS if c[0] == cat), None)
        return self.image(icon) if icon else None

    def stats(self):
        out = {}
        for cat, rows in self.items.items():
            out[cat] = (len(rows), sum(1 for r in rows if r["img"]))
        return out
