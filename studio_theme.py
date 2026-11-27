# -*- coding: utf-8 -*-
"""BOT STUDIO 主题：暗色（默认，保持原样）+ 明亮（Zwift 官网页风格）。

风格定义放在这里，bot_studio / gear_ui 各自把同名模块级变量交给
apply_palette() 覆盖即可；两者的绘制代码都是在用的时候读模块变量，
所以换色后重建窗口即可生效。
"""

DARK = {
    "BG": "#080b0f",
    "BG2": "#0d1218",
    "PANEL": "#11161d",
    "PANEL2": "#181f27",
    "PANEL3": "#202932",
    "LINE": "#2b3641",
    "FG": "#f4f7fa",
    "SUB": "#8d9bab",
    "DIM": "#5d6b7a",
    "ORANGE": "#fc4c02",
    "ORANGE2": "#ff8a3d",
    "CYAN": "#24a9ff",
    "BLUE": "#24a9ff",
    "GREEN": "#3fd07f",
    "YELLOW": "#ffc94d",
    "RED": "#ff5a5f",
    # 车库卡片（Zwift 车库本来就是浅灰卡，两种主题都保持浅色）
    "TILE": "#e9ebee",
    "TILE2": "#dfe3e6",
    "LABELBAR": "#171d24",
    "CAP_FG": "#cfd8e2",
    "CAP_YEAR": "#8c98a6",
    "CAP_DIM": "#9aa5b1",
    "CHART_BG": "#0a0e13",
    "CHART_GRID": "#1a222b",
}

# 明亮：Zwift.com 那种白底 + 浅灰分区 + 橙色主色 + 深灰蓝文字
LIGHT = {
    "BG": "#f1f3f6",
    "BG2": "#ffffff",
    "PANEL": "#ffffff",
    "PANEL2": "#f7f9fb",
    "PANEL3": "#eef2f6",
    "LINE": "#d9e0e7",
    "FG": "#1b2430",
    "SUB": "#5f6b78",
    "DIM": "#8d98a5",
    "ORANGE": "#fc4c02",
    "ORANGE2": "#e8500f",
    "CYAN": "#1a73e8",
    "BLUE": "#1a73e8",
    "GREEN": "#15a34a",
    "YELLOW": "#c07c0a",
    "RED": "#d93b3b",
    "TILE": "#ffffff",
    "TILE2": "#eef1f4",
    "LABELBAR": "#e8eef5",
    "CAP_FG": "#33404d",
    "CAP_YEAR": "#7b8794",
    "CAP_DIM": "#8b96a3",
    "CHART_BG": "#ffffff",
    "CHART_GRID": "#e5ebf1",
}

MODES = ("system", "light", "dark")
MODE_LABEL = {"system": "跟随系统", "light": "明亮", "dark": "暗色"}


def system_is_light():
    """Windows：读注册表 AppsUseLightTheme；其它平台按暗色处理。"""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        winreg.CloseKey(k)
        return bool(int(v))
    except Exception:
        return False


def palette_for(mode):
    mode = mode if mode in MODES else "system"
    if mode == "system":
        mode = "light" if system_is_light() else "dark"
    return LIGHT if mode == "light" else DARK, mode


def apply_palette(namespace, pal):
    """把 pal 里同名变量写进给定模块的 globals()。返回是否发生了改变。"""
    target = namespace if isinstance(namespace, dict) else namespace.__dict__
    changed = False
    for k, v in pal.items():
        if k in target and target[k] != v:
            target[k] = v
            changed = True
    return changed

