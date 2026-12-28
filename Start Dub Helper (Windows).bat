@echo off
title YouTube Dub Helper
cd /d "%~dp0server"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
where uv >nul 2>nul
if errorlevel 1 (
  echo First run: installing uv, the tool that sets up Python for this helper...
  powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
uv run --python 3.12 server.py
echo.
echo The helper has stopped. If you see an error above, take a screenshot of it.
pause
