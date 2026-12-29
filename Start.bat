@echo off
cd /d "%~dp0"
if not exist venv\Scripts\python.exe goto setup
if not exist python_app\libmpv-2.dll goto setup
venv\Scripts\python.exe python_app\main.py
pause
exit /b
:setup
echo Please run Setup.bat first.
pause
