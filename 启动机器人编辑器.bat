@echo off
title BOT STUDIO - Zoffline
cd /d "%~dp0"
set "RUNNER="
set "PYEXE="
set "TKONLY="
for %%V in (312 313 314 315 311 310) do call :probe "%%V"
if defined RUNNER goto :go
call :probe_path
if defined RUNNER goto :go

if not defined TKONLY goto :fail
echo.
echo   正在安装 Pillow / numpy（首次运行需要联网，约十几秒）...
"%TKONLY%" -m pip install pillow numpy -i https://pypi.tuna.tsinghua.edu.cn/simple
"%TKONLY%" -c "import tkinter,PIL" >nul 2>nul
if errorlevel 1 goto :fail
set "RUNNER=%TKONLY:python.exe=pythonw.exe%"
set "PYEXE=%TKONLY%"

:go
"%PYEXE%" -c "import numpy" >nul 2>nul
if errorlevel 1 echo   [提示] 缺少 numpy，装备库 3D 预览会自动退回 2D 缩略图。
if errorlevel 1 echo          需要 3D 时执行: "%PYEXE%" -m pip install numpy
if not exist "%~dp0_launch.py" goto :nolaunch
echo   解释器: %PYEXE%
start "BOT STUDIO" "%RUNNER%" "%~dp0_launch.py"
exit /b 0

:fail
echo.
echo   [错误] 没有可用的 Python 3（需 tkinter + Pillow，3.10 以上）
echo   请安装 Python 3.12（勾选 tcl/tk），然后执行: pip install pillow numpy
echo.
pause
exit /b 1

:nolaunch
echo   [错误] 缺少 _launch.py，请把 tools 目录下文件放全后重试
pause
exit /b 1

:probe
if defined RUNNER exit /b
set "EXE=%LOCALAPPDATA%\Programs\Python\Python%~1\python.exe"
if not exist "%EXE%" exit /b
"%EXE%" -c "import tkinter,PIL,numpy" >nul 2>nul
if not errorlevel 1 goto :probe_ok
"%EXE%" -c "import tkinter,PIL" >nul 2>nul
if not errorlevel 1 goto :probe_ok
"%EXE%" -c "import tkinter" >nul 2>nul
if not errorlevel 1 if not defined TKONLY set "TKONLY=%EXE%"
exit /b

:probe_ok
set "RUNNER=%LOCALAPPDATA%\Programs\Python\Python%~1\pythonw.exe"
set "PYEXE=%EXE%"
exit /b

:probe_path
where python >nul 2>nul
if errorlevel 1 exit /b
python -c "import tkinter,PIL,numpy" >nul 2>nul
if not errorlevel 1 goto :probe_path_ok
python -c "import tkinter,PIL" >nul 2>nul
if not errorlevel 1 goto :probe_path_ok
python -c "import tkinter" >nul 2>nul
if not errorlevel 1 if not defined TKONLY set "TKONLY=python"
exit /b

:probe_path_ok
set "RUNNER=pythonw"
set "PYEXE=python"
exit /b
