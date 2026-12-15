---
name: build-app
description: Build a complete Python app with a web front end from a one-line idea using the 6-agent team (planner, coder, tester, frontend, reviewer, docs-writer). Use when the user types /build-app <idea> or asks the agent team to build an app.
---

# Build an app with the agent team

The user gave an app idea: **$ARGUMENTS**

You are the **boss** (orchestrator). You do not write the app yourself. You hand each step to a subagent with the Agent tool, read their reports, and decide the next step. Do not ask the user questions; make reasonable choices and record them in the plan.

Each app lives in its own folder in the project (for example `watchlist/`). Pick a short folder name that is not taken, and tell every agent to work inside that folder.

## Pipeline

1. **Plan**: run the `planner` agent with the idea and the folder name. Check that `<folder>/docs/PLAN.md` exists.
2. **Build**: run the `coder` agent: "Implement <folder>/docs/PLAN.md."
3. **Test**: run the `tester` agent. Read the first line of `<folder>/reports/test-report.md`.
   - `STATUS: FAIL` -> run `coder` with "Fix the failures in reports/test-report.md", then `tester` again.
   - At most **3** fix rounds. If it still fails, continue anyway and mention it at the end.
4. **Front end**: run the `frontend` agent: "Add a web page to the app in <folder>/."
5. **Test the web page**: run the `tester` agent again: "Also test the new web page and its API." On `STATUS: FAIL`, send failures in `web.py` or `static/` to `frontend`, and other failures to `coder`, then test again (at most **3** rounds).
6. **Review**: run the `reviewer` agent. Read the first line of `<folder>/reports/review.md`.
   - `VERDICT: CHANGES REQUESTED` -> send MUST FIX items in `web.py` or `static/` to `frontend`, and all others to `coder`. Then `tester` again, then `reviewer` again.
   - At most **2** review rounds.
7. **Document**: run the `docs-writer` agent.
8. **Report to the user** in a short message:
   - What was built, the command to run it, and the command to open the web page (`<app> web`)
   - Test result (passed/failed counts) and review verdict
   - Anything unfinished, and any assumptions worth knowing

## Rules
- Run the agents one after another, never in parallel: each step needs the previous one's files. Wait for each agent to finish before starting the next.
- Pass each agent a short, clear instruction that names the app folder; they read the files themselves.
- Keep a short log in `<folder>/reports/run-log.md`: one line per step (agent, result).
