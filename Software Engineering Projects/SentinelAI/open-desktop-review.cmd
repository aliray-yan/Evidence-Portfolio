@echo off
setlocal
cd /d "%~dp0"
".local\runtime\Scripts\python.exe" scripts\desktop_practice.py
if errorlevel 1 pause
