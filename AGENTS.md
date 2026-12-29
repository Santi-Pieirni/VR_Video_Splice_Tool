# Working in this repo
 
## Preferences
 
- Before each command that needs approval, explain in chat what it does and why. Also start the command with a `# Why:` comment.
- Do not stage, commit, push or merge. Santi reviews the diffs and handles git.
- Exports must never re-encode video.
- Read `docs/JOURNAL.md` before larger changes. It explains past decisions and known pitfalls. When Santi asks for a new entry, add a short one at the top.
- When you are asking for and receiving file paths to sample videos to test with, please do not save the file or any direct file names in the repository due to sensitivity of the content and titles.
 
## Commands
 
- First-time setup: `Setup.bat` (creates `venv` and downloads libmpv; needs 7-Zip)
- Run the app: `Start.bat`
- Run the tests: `venv\Scripts\python.exe -m unittest discover -s tests` (needs FFmpeg to generate a test video)
- Lint: `ruff check python_app tests setup_libmpv.py`