@echo off
cd /d "%~dp0"
if not exist venv\Scripts\python.exe python -m venv venv || exit /b 1
venv\Scripts\python.exe -m pip install --disable-pip-version-check -r python_app\requirements.txt || exit /b 1
venv\Scripts\python.exe setup_libmpv.py || exit /b 1
echo Setup complete. Run Start.bat to open the app.
