# -*- coding: utf-8 -*-
"""读写 Zwift 客户端/服务端的玩家档 profile.bin（protobuf PlayerProfile）。

用途：把「车库」里选的装备，按客户端真正认的格式写入 profile.bin；
也能反过来从 profile.bin / bot_teams.txt 里读出车手当前的装备。

protobuf 定义来自 zwift-offline/protobuf/profile.proto：
  bike_frame=24, bike_wheel_front=22, bike_wheel_rear=23, bike_frame_colour=27(64bit)
  glasses_type=16, ride_jersey=20, ride_helmet_type=15,
  ride_shoes_type=17, ride_socks_type=18, ride_gloves=19
"""

import os
import shutil
import sys

PB_ROOT = os.environ.get("ZWIFT_PB_ROOT", r"E:\Github\zwift-offline")


def _import_pb():
    if PB_ROOT not in sys.path:
        sys.path.insert(0, PB_ROOT)
    from protobuf import profile_pb2  # noqa
    return profile_pb2


# 字段映射：编辑器键 -> PlayerProfile 字段
GEAR_TO_PB = {
    "bike_frame": "bike_frame",
    "bike_wheel_front": "bike_wheel_front",
    "bike_wheel_rear": "bike_wheel_rear",
    "bike_frame_colour": "bike_frame_colour",
    "ride_jersey": "ride_jersey",
    "ride_helmet_type": "ride_helmet_type",
    "glasses_type": "glasses_type",
    "ride_shoes_type": "ride_shoes_type",
    "ride_socks_type": "ride_socks_type",
    "ride_gloves": "ride_gloves",
}

CAT_TO_FIELDS = {
    "frame": ["bike_frame"],
    "wheel": ["bike_wheel_front", "bike_wheel_rear"],
    "jersey": ["ride_jersey"],
    "helmet": ["ride_helmet_type"],
    "glasses": ["glasses_type"],
    "shoes": ["ride_shoes_type"],
    "socks": ["ride_socks_type"],
    "gloves": ["ride_gloves"],
}


def read_profile(path):
    """解析 profile.bin，返回 (PlayerProfile 对象, 装备字典)。"""
    pb = _import_pb()
    p = pb.PlayerProfile()
    with open(path, "rb") as f:
        p.ParseFromString(f.read())
    gear = {}
    for k, fld in GEAR_TO_PB.items():
        if p.HasField(fld):
            gear[k] = getattr(p, fld)
    return p, gear


def write_gear(path, gear, backup=True):
    """在原有 profile.bin 上只改装备字段，其它一律保留；先备份 .bak。"""
    pb = _import_pb()
    p = pb.PlayerProfile()
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        with open(path, "rb") as f:
            p.ParseFromString(f.read())
        if backup:
            bak = path + ".bak"
            if not os.path.isfile(bak):
                shutil.copy2(path, bak)
    for k, v in gear.items():
        fld = GEAR_TO_PB.get(k)
        if not fld or v is None:
            continue
        setattr(p, fld, int(v))
    data = p.SerializeToString()
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return len(data)


def summary(gear, name_fn=None):
    """把装备字典排成可读文本。"""
    parts = []
    for k in ("bike_frame", "bike_wheel_front", "bike_wheel_rear", "ride_jersey",
              "ride_helmet_type", "glasses_type", "ride_shoes_type", "ride_socks_type"):
        if k in gear:
            v = gear[k]
            label = name_fn(k, v) if name_fn else str(v)
            parts.append("%s=%s" % (k, label))
    return "; ".join(parts) or "（profile 里没有装备字段）"
