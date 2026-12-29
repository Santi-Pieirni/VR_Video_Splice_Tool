# Working in this repo
 
## Preferences
 
- Before each command that needs approval, explain in chat what it does and why. Also start the command with a `# Why:` comment.
- Do not stage, commit, push or merge. Santi reviews the diffs and handles git.
- Exports must never re-encode video.
 
## Commands
 
- First-time setup: `Setup.bat` (creates `venv` and downloads libmpv; needs 7-Zip)
- Run the app: `Start.bat`
- Run the tests: `venv\Scripts\python.exe -m unittest discover -s tests` (needs FFmpeg to generate a test video)
- Lint: `ruff check python_app tests setup_libmpv.py`