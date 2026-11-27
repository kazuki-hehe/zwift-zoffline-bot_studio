# -*- coding: utf-8 -*-
"""启动壳：双击 bat → pythonw 运行本文件。

作用：pythonw 没有控制台，一旦导入/启动抛异常就“什么都不显示”。
这里先检查依赖（tkinter / Pillow），缺失时给出可复制的安装命令；
其它异常写进 _bot_studio_error.log 并弹带 traceback 的错误框。
"""
import os
import sys
import traceback
import datetime

D = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, D)
os.chdir(D)


def _log(text):
    try:
        with open(os.path.join(D, "_bot_studio_error.log"), "a", encoding="utf-8") as f:
            f.write("[%s]\n%s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), text))
    except Exception:
        pass


def _alert(title, body):
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror(title, body)
        r.destroy()
    except Exception:
        pass


def _precheck():
    """返回 True 表示依赖齐全。"""
    missing = []
    for mod, name in (("tkinter", "tkinter"), ("PIL", "Pillow")):
        try:
            __import__(mod)
        except Exception:
            missing.append(name)
    if not missing:
        return True
    py = sys.executable
    cmd = '"%s" -m pip install pillow -i https://pypi.tuna.tsinghua.edu.cn/simple' % py
    msg = (
        "当前这个 Python 缺少运行库：%s\n\n"
        "用的解释器：\n%s\n\n"
        "请在命令提示符（Win+R 输入 cmd）里粘贴执行：\n%s\n\n"
        "装完再双击 bat 启动。\n"
        "（也可以改用已装好 Pillow 的 Python 3.12：\n"
        "%s）\n\n"
        "如仍不行，请把本窗口截图发给我。"
        % (
            "、".join(missing),
            py,
            cmd,
            r"C:\Users\Admin\AppData\Local\Programs\Python\Python312\pythonw.exe",
        )
    )
    _log("依赖缺失: %s | 解释器: %s" % ("、".join(missing), py))
    _alert("BOT STUDIO 缺少运行库", msg)
    return False


if __name__ == "__main__":
    if not _precheck():
        sys.exit(2)
    try:
        import bot_studio
        bot_studio.main()
    except SystemExit:
        pass
    except BaseException:
        tb = traceback.format_exc()
        _log(tb)
        _alert("BOT STUDIO 启动失败（详见 _bot_studio_error.log）", tb[-1800:])
