@echo off
cd /d "%~dp0"
set "PYTHONPATH=%~dp0.codex_deps"
python -u web_ui.py --port 0 --open-browser
if errorlevel 1 pause
