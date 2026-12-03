"""生成 GBK 编码的批处理启动脚本（中文提示在 cmd 里才不会乱码）。"""

from __future__ import annotations

from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

INSTALL = r"""@echo off
chcp 936 >nul
title 说英语 - 安装环境
cd /d "%~dp0"

echo ============================================
echo   说英语 - 首次安装（大约需要 2-5 分钟）
echo ============================================
echo.

set "PY=python"
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"

echo [1/3] 检查 Python ...
%PY% --version >nul 2>nul
if errorlevel 1 (
    echo.
    echo [错误] 没有找到 Python。
    echo 请先安装 Python 3.10 或更高版本：https://www.python.org/downloads/
    echo 安装时记得勾选 "Add Python to PATH"。
    echo.
    pause
    exit /b 1
)
%PY% --version

echo.
echo [2/3] 创建项目专用运行环境 .venv ...
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv --system-site-packages .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。
        pause
        exit /b 1
    )
) else (
    echo 已存在，跳过。
)

echo.
echo [3/3] 安装依赖（语音识别等）...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [错误] 依赖安装失败，请检查网络后重试。
    pause
    exit /b 1
)

echo.
echo ============================================
echo   安装完成！现在可以双击 start.bat 开始学习。
echo ============================================
echo.
pause
"""

START = r"""@echo off
chcp 936 >nul
title 说英语 - 本地英语陪练
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo 还没有安装运行环境，先为你安装...
    call install.bat
    if not exist ".venv\Scripts\python.exe" exit /b 1
)

echo ============================================
echo   正在启动，浏览器会自动打开...
echo   关闭这个窗口就停止软件。
echo ============================================
echo.

rem 检查 Ollama 是否在运行
curl -s -o nul --max-time 2 http://127.0.0.1:11434/api/tags >nul 2>nul
if errorlevel 1 (
    echo [提示] 没检测到 Ollama 在运行。
    echo        请先启动 Ollama（开始菜单里找），否则对话功能会用不了。
    echo        不过你仍然可以先用背单词和精读功能。
    echo.
)

".venv\Scripts\python.exe" -m streamlit run streamlit_app.py --server.port 8501 --server.headless=false

echo.
echo 软件已退出。
pause
"""


def write_gbk(path: Path, text: str) -> None:
    path.write_bytes(text.replace("\n", "\r\n").encode("gbk", errors="replace"))


if __name__ == "__main__":
    write_gbk(BASE / "install.bat", INSTALL)
    write_gbk(BASE / "start.bat", START)
    print("written:", BASE / "install.bat", BASE / "start.bat")