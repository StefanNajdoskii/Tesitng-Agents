# TestiranjeAgenti

This project is built by a 6-agent team. To build an app, type:

    /build-app <your idea in one sentence>

Team (in `.claude/agents/`): planner -> coder -> tester -> frontend -> tester -> reviewer -> docs-writer.
Every new app gets a command line and a web page (`<app> web`).
The `build-app` skill (in `.claude/skills/`) is the boss that runs them in order and loops on failures.
Shared rules are in `.claude/rules/`.
