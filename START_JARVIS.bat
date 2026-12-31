@echo off
setlocal
cd /d "%~dp0"
title JARVIS AI - Safe Launcher
".\.venv\Scripts\python.exe" "scripts\jarvis_proc.py" start --open
