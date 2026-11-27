# -*- coding: utf-8 -*-
"""BOT STUDIO 主题 v1.6：两套 ink 中性色阶（深色 / 明亮）。

方向：训练台与功率计的仪表感——表面一律走中性灰蓝，颜色只留给数据。
- accent 只有 Zwift 橙 #fc4c02，出现在主操作、选中、一个关键数字；
- 语义色只表达含义（绿=正常/正向，红=破坏性，黄=待保存）；
- 图表里唯一有颜色的地方是功率区间（Z1 灰 → Z6 红），其余走中性阶。

bot_studio / gear_ui 各自把同名模块级变量交给 apply_palette() 覆盖即可。
"""

DARK = {
    # ink 中性阶
    "BG": "#07080d",          # 最底（窗口）
    "BG2": "#0b0d14",         # 顶栏 / 状态栏
    "PANEL": "#11141c",       # 卡片
    "PANEL2": "#161a24",      # 抬升（活动行、分组块）
    "PANEL3": "#1a1e28",      # 输入框 / 按钮
    "LINE": "#232838",        # 发丝线
    "FG": "#eef0f5",          # 主文字
    "SUB": "#a3a9b8",         # 次文字
    "DIM": "#7a8296",         # 弱文字（元信息）
    # 品牌与语义
    "ORANGE": "#fc4c02",      # Zwift 橙（主操作 / 选中）
    "ORANGE2": "#ff7a3d",     # 橙的亮阶（小字用）
    "CYAN": "#68a8e0",        # 速度（冷蓝）
    "BLUE": "#68a8e0",
    "GREEN": "#4cc38a",       # 正向
    "YELLOW": "#e0b341",      # 待保存
    "RED": "#e5484d",         # 破坏性
    # 车库（Zwift 车库本身是浅色卡，暗色下也保持浅卡）
    "TILE": "#e9ebee",
    "TILE2": "#dfe3e6",
    "LABELBAR": "#171d24",
    "CAP_FG": "#cfd8e2",
    "CAP_YEAR": "#8c98a6",
    "CAP_DIM": "#9aa5b1",
    # 图表
    "CHART_BG": "#0b0d14",
    "CHART_GRID": "#1b1f2a",
    # 「浅墨殇影」署名徽章：暗色用对影配色
    "SIG_BG": "#2a1a1e",
    "SIG_LINE": "#7a4128",
    "SIG_FG": "#ffb488",
}

LIGHT = {
    "BG": "#f5f7fa",
    "BG2": "#ffffff",
    "PANEL": "#ffffff",
    "PANEL2": "#f2f5f9",
    "PANEL3": "#e9edf3",
    "LINE": "#dfe4ec",
    "FG": "#111827",
    "SUB": "#4b5565",
    "DIM": "#6b7487",
    "ORANGE": "#fc4c02",
    "ORANGE2": "#c93800",     # 亮底上做文字要压深，保证对比度
    "CYAN": "#1f6fb2",
    "BLUE": "#1f6fb2",
    "GREEN": "#16a34a",
    "YELLOW": "#a16207",
    "RED": "#dc2626",
    "TILE": "#ffffff",
    "TILE2": "#eef1f4",
    "LABELBAR": "#e8eef5",
    "CAP_FG": "#33404d",
    "CAP_YEAR": "#7b8794",
    "CAP_DIM": "#8b96a3",
    "CHART_BG": "#ffffff",
    "CHART_GRID": "#e6ebf2",
    "SIG_BG": "#ffe9df",
    "SIG_LINE": "#f7c9b4",
    "SIG_FG": "#f4510a",
}

MODES = ("system", "light", "dark")
MODE_LABEL = {"system": "跟随系统", "light": "明亮", "dark": "暗色"}


def system_is_light():
    """Windows：读注册表 AppsUseLightTheme；其它平台按暗色处理。"""
    try:
        import winreg
        k = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        winreg.CloseKey(k)
        return bool(v)
    except Exception:
        return False


def palette_for(mode):
    """返回 (调色板, 是否为用户明确选择的主题)。"""
    if mode == "light":
        return LIGHT, True
    if mode == "dark":
        return DARK, True
    return (LIGHT if system_is_light() else DARK), False


def apply_palette(module, pal, names=None):
    """把调色板里同名的键写到目标模块的全局变量上。"""
    for k, v in pal.items():
        if names is not None and k not in names:
            continue
        setattr(module, k, v)
