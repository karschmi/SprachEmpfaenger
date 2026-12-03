@echo off
rem Starts MuteFlow from the source checkout without a console window hanging around.
rem pythonw.exe has no console, so "start" returns immediately and this window closes.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py"
