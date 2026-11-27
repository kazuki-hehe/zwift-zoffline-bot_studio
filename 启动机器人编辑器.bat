@echo off
chcp 65001 >nul
title BOT STUDIO · Zoffline 机器人编辑器
cd /d "%~dp0"

set "RUNNER="
for %%V in (315 314 313 312 311 310) do (
    if not defined RUNNER if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
        "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" -c "import tkinter;t=tkinter.Tk();t.destroy()" >nul 2>nul
        if not errorlevel 1 set "RUNNER=%LOCALAPPDATA%\Programs\Python\Python%%V\pythonw.exe"
    )
)
if not defined RUNNER (
    python -c "import tkinter;t=tkinter.Tk();t.destroy()" >nul 2>nul
    if not errorlevel 1 set "RUNNER=pythonw"
)
if not defined RUNNER (
    echo.
    echo   [错误] 没有找到带 tkinter 的 Python 3（3.10+，安装时勾选 tcl/tk）。
    echo.
    pause
    exit /b 1
)

start "" "%RUNNER%" "%~dp0bot_studio.py"
