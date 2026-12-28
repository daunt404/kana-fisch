@echo off
rem kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
rem Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
rem If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
cd /d "%~dp0"
python -B -c "import cv2, numpy, PIL.ImageTk, win32gui, tkinter" >nul 2>&1
if errorlevel 1 (
    echo Python dependencies missing. Run python -m pip install -r requirements.txt
    pause
    exit /b 1
)
start "" pythonw -B "%~dp0src\fisch.py"
