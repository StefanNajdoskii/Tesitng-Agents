# Agent Team dashboard

A web page for running your 5-agent team (planner, coder, tester, reviewer, docs-writer) without typing in the terminal.

## Start it
Double-click `start.bat`, or from the project folder (`TestiranjeAgenti`):

```powershell
python dashboard\server.py
```

Your browser opens at http://127.0.0.1:8765. Keep the black window open while you use the page. Close it (or press Ctrl+C) to stop.

## What you can do
- **Build app**: type an idea and the team builds it (this runs `/build-app <idea>`).
- **Run as task**: send any request, e.g. "fix the date bug in habitrack" or "add a --json flag to fairsplit".
- Watch each agent light up as it works, with a live log of every file it writes and command it runs.
- **Stop** a run at any time. Work done so far stays in the folder.
- See every app in the project with its test result and review verdict, and open its plan, reports and README.
- Pick a cheaper model (Sonnet or Haiku) per run to use fewer tokens.

## Good to know
- It needs Claude Code installed (`claude --version` should work in PowerShell).
- Runs use **Auto** permissions: Claude Code's safety check approves normal actions and blocks risky ones, and nothing waits for you to click. "Edits only" lets agents write files but not run commands (tests can't run then).
- The page only works on this computer (127.0.0.1). Other websites can't start runs: every request needs a secret key the server makes when it starts.
- Each run's raw output is saved in `dashboard\runs\` in case you want to look at it later.
- Runs started here use your Claude plan's limits, just like the terminal.
