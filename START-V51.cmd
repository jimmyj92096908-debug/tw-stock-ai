@echo off
setlocal
cd /d "%~dp0"
if not exist "%USERPROFILE%\TwStockPrivate\v3-ml-venv\Scripts\python.exe" (
    echo V51 Python environment not found.
    pause
    exit /b 1
)
"%USERPROFILE%\TwStockPrivate\v3-ml-venv\Scripts\python.exe" -X utf8 -B -m scripts.v51_offline_launch
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
