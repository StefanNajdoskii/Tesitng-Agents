# Project rules (all agents)

- Language: Python 3.10+. Each app has its own virtual env in `<app>/.venv`.
- This machine runs Windows. The venv Python is either `.venv/Scripts/python.exe` or `.venv/bin/python.exe`: check which one exists and use it. Use forward slashes in paths inside code (`pathlib.Path`).
- Layout: each app in its own folder. Code in `src/<app_name>/`, tests in `tests/`, plan in `docs/`, agent reports in `reports/`.
- Each agent stays in its lane: the coder edits `src/` (except the web page), the frontend agent edits `src/<app_name>/web.py`, `src/<app_name>/static/` and adds the `web` command to the CLI, only the tester edits `tests/`, the reviewer never edits code.
- Change files with the Edit/Write tools, never with python or sed scripts: Claude Code's safety check blocks those.
- Never leave a server or other background process running when you finish.
- Never delete the user's files outside this project. Never commit secrets; use environment variables.
- Prefer the standard library. Add a dependency only when it saves a lot of work, and list it in `pyproject.toml`.
