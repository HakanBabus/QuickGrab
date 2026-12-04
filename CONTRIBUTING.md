# Contributing to QuickGrab

Thank you for helping improve QuickGrab!

## Development Setup

```powershell
git clone https://github.com/HakanBabus/QuickGrab.git
cd QuickGrab
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Running Tests

Ensure the syntax check and unit test suite pass before opening a pull request:

```powershell
.\.venv\Scripts\python.exe -m compileall -q core app.py config.py downloader.py ui.py updater.py tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Pull Request Guidelines

- Keep changes focused, clean, and well-structured.
- Place business logic in `core/` so it stays decoupled from Tkinter and easily testable.
- Add unit tests under `tests/` for new features or bug fixes.
- Do not commit local state or log files (`config.json`, `history.json`, `queue.json`, `ipc.json`, `quickgrab.log`).
- Keep UI text in English and maintain dark-theme visual consistency.
