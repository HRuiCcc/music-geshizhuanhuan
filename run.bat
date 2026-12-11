@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
title music-geshizhuanhuan 音乐格式转换

rem music-geshizhuanhuan Windows 启动器（网页版 / 命令行 双模式）
rem   双击本文件      = 网页版，自动打开 http://127.0.0.1:8686
rem   run.bat web     = 网页版，后面可跟 --port 9000 / --no-browser
rem   run.bat 某文件  = 命令行解密，后面可跟 -o 输出目录、--format mp3 等
rem
rem 注意：下面所有注释和提示都不要写半角尖括号和竖线，cmd 会把它们当成重定向/管道。
cd /d "%~dp0"

rem ===== 1. 准备虚拟环境（首次运行自动装依赖）=====
if exist ".venv\Scripts\python.exe" goto check_deps

echo [music-geshizhuanhuan] 首次运行：创建虚拟环境并安装依赖（只需一次，约 1~2 分钟）...
echo [music-geshizhuanhuan] 这一步需要联网；如果长时间卡住，检查网络或代理后重试。

rem 依次尝试 py 启动器和 python 命令；能真正执行 import 才算装好了 Python
rem （Windows 应用商店的 python 占位符会返回 9009，同样被这里挡掉）
set "PYEXE="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYEXE=py -3"
if defined PYEXE goto make_venv
python -c "import sys" >nul 2>nul
if not errorlevel 1 set "PYEXE=python"
if defined PYEXE goto make_venv
goto no_python

:make_venv
%PYEXE% -m venv .venv
if errorlevel 1 goto venv_failed
".venv\Scripts\python.exe" -m pip install -q --upgrade pip
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto pip_failed

:check_deps
rem 虚拟环境可能在装依赖时被中断过，这里补一次，避免运行时才报 ModuleNotFoundError
".venv\Scripts\python.exe" -c "import flask, mutagen, Crypto" >nul 2>nul
if errorlevel 1 (
  echo [music-geshizhuanhuan] 检测到依赖不完整，正在补齐...
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
  if errorlevel 1 goto pip_failed
)

rem ===== 2. 分派：默认进网页版，其余走命令行 =====
if "%~1"=="" goto web
if /i "%~1"=="web" goto web
goto cli

:web
echo [music-geshizhuanhuan] 正在启动网页版，稍后会自动打开浏览器...
echo [music-geshizhuanhuan] 转换过程中不要关这个窗口；关掉窗口就等于关闭服务。
rem shift 只影响位置参数，不会改变整体的参数串，所以这里显式用第 2 个及以后的参数。
rem 旧版写的是 shift 后接整体参数，"web" 会被一起传给 server.py，argparse 就报
rem unrecognized arguments: web
if /i "%~1"=="web" (
  ".venv\Scripts\python.exe" web\server.py %2 %3 %4 %5 %6 %7 %8 %9
) else (
  ".venv\Scripts\python.exe" web\server.py
)
goto done

:cli
".venv\Scripts\python.exe" unlocker.py %*
goto done

:done
if errorlevel 1 (
  echo.
  echo [提示] 以上报错可以截图贴到 issue 里反馈：
  echo        https://github.com/HRuiCcc/music-geshizhuanhuan/issues
  echo.
  pause
)
exit /b

rem ===== 3. 出错时的中文指引 =====
:no_python
echo.
echo [错误] 没有找到可用的 Python。
echo   1. 打开 https://www.python.org/downloads/windows/ 下载 Python 3.10 或更高版本；
echo   2. 安装第一步务必勾选 Add python.exe to PATH；
echo   3. 装完后关闭本窗口，重新双击 run.bat。
echo.
pause
exit /b 1

:venv_failed
echo.
echo [错误] 创建虚拟环境失败（.venv 目录）。
echo   常见原因：Python 版本太旧、安装不完整、当前目录没有写入权限。
echo   可以先删掉项目里的 .venv 目录，再重试一次。
echo.
pause
exit /b 1

:pip_failed
echo.
echo [错误] 安装依赖失败（flask / mutagen / pycryptodome）。
echo   常见原因是网络连不上 pip，可以换国内镜像后手动执行：
echo     .venv\Scripts\python.exe -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
echo.
pause
exit /b 1
