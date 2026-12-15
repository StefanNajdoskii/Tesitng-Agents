"""Agent Team dashboard: a small local web server that runs your Claude Code agent team.

Start it from the project folder (the one that contains .claude/):

    python dashboard/server.py

Then open http://127.0.0.1:8765 in your browser.
Only the Python standard library is used.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = int(os.environ.get("DASHBOARD_PORT", "8765"))
DASHBOARD_DIR = Path(__file__).resolve().parent
ROOT = DASHBOARD_DIR.parent  # project folder with .claude/
STATIC_DIR = DASHBOARD_DIR / "static"
RUNS_DIR = DASHBOARD_DIR / "runs"
TOKEN = secrets.token_urlsafe(24)  # stops other websites from starting runs on your machine

PIPELINE = ["planner", "coder", "tester", "frontend", "reviewer", "docs-writer"]
PERMISSION_MODES = {"auto", "acceptEdits"}
MODELS = {"", "opus", "sonnet", "haiku"}
APP_FILES = {"docs/PLAN.md", "reports/test-report.md", "reports/review.md", "reports/run-log.md", "README.md", "CHANGELOG.md"}
SKIP_DIRS = {"dashboard", ".claude", ".git", ".venv", "node_modules", "__pycache__"}
MAX_EVENTS = 5000


# --------------------------------------------------------------------------- helpers
def find_claude() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    for candidate in (home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude"):
        if candidate.exists():
            return str(candidate)
    return None


def rel(path: str) -> str:
    """Show paths relative to the project folder so the log stays readable."""
    try:
        p = Path(path)
        if p.is_absolute():
            return str(p.resolve().relative_to(ROOT)).replace("\\", "/")
    except (ValueError, OSError):
        pass
    return str(path).replace("\\", "/")


def short(text: str, limit: int = 400) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def read_frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    data: dict[str, str] = {}
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                data[key.strip()] = value.strip()
    return data


def list_agents() -> list[dict]:
    folder = ROOT / ".claude" / "agents"
    agents = []
    if folder.is_dir():
        for file in sorted(folder.glob("*.md")):
            meta = read_frontmatter(file)
            name = meta.get("name", file.stem)
            agents.append({
                "name": name,
                "description": meta.get("description", ""),
                "tools": meta.get("tools", "all"),
                "model": meta.get("model", "inherit"),
            })
    order = {n: i for i, n in enumerate(PIPELINE)}
    agents.sort(key=lambda a: order.get(a["name"], 99))
    return agents


def first_line(path: Path) -> str:
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                return line.strip()
    except OSError:
        pass
    return ""


# --------------------------------------------------------------------------- app web pages
APP_SERVERS: dict[str, dict] = {}  # app folder name -> {"proc", "url", "log"}
APP_LOCK = threading.Lock()


def app_web_info(folder: Path) -> tuple[str, Path] | None:
    """Return (package name, venv python) if the app has a web page we can start."""
    pythons = [folder / ".venv" / "Scripts" / "python.exe", folder / ".venv" / "bin" / "python.exe", folder / ".venv" / "bin" / "python"]
    python = next((p for p in pythons if p.exists()), None)
    if not python:
        return None
    for web in sorted((folder / "src").glob("*/web.py")):
        return web.parent.name, python
    return None


def running_url(name: str) -> str | None:
    info = APP_SERVERS.get(name)
    if info and info["proc"].poll() is None:
        return info["url"]
    return None


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.terminate()


def start_app(name: str) -> str:
    """Start an app's own web page (``<pkg> web``) and return its URL."""
    if not re.fullmatch(r"[\w.\- ]+", name) or name in SKIP_DIRS or name.startswith("."):
        raise ValueError("Unknown app")
    folder = ROOT / name
    if not folder.is_dir():
        raise ValueError("Unknown app")
    with APP_LOCK:
        url = running_url(name)
        if url:
            return url
        info = app_web_info(folder)
        if not info:
            raise ValueError(f"{name} has no web page yet (no src/<app>/web.py, or its .venv is missing).")
        package, python = info
        port = free_port()
        RUNS_DIR.mkdir(exist_ok=True)
        log_path = RUNS_DIR / f"app-{name}.log"
        log = log_path.open("wb")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        proc = subprocess.Popen([str(python), "-m", package, "web", "--port", str(port), "--no-browser"],
                                cwd=folder, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
        url = f"http://127.0.0.1:{port}/"
        deadline = time.time() + 15
        while time.time() < deadline:
            if proc.poll() is not None:
                log.close()
                tail = log_path.read_text(encoding="utf-8", errors="replace").strip()[-400:]
                raise ValueError(f"{name} could not start its web page." + (f" It said: {tail}" if tail else ""))
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            kill_tree(proc)
            log.close()
            raise ValueError(f"{name} did not start its web page within 15 seconds.")
        APP_SERVERS[name] = {"proc": proc, "url": url, "log": log}
        return url


def stop_app(name: str) -> None:
    with APP_LOCK:
        info = APP_SERVERS.pop(name, None)
    if info:
        kill_tree(info["proc"])
        info["log"].close()


def list_apps() -> list[dict]:
    apps = []
    for folder in sorted(ROOT.iterdir()):
        if not folder.is_dir() or folder.name in SKIP_DIRS or folder.name.startswith("."):
            continue
        plan = folder / "docs" / "PLAN.md"
        if not plan.exists():
            continue
        plan_text = plan.read_text(encoding="utf-8", errors="replace")
        goal = ""
        goal_match = re.search(r"##\s*Goal\s*\n+(.+?)(\n\s*\n|\n##)", plan_text, re.S)
        if goal_match:
            goal = short(goal_match.group(1), 240)
        test_line = first_line(folder / "reports" / "test-report.md")
        review_line = first_line(folder / "reports" / "review.md")
        files = [f for f in sorted(APP_FILES) if (folder / f).exists()]
        newest = max((p.stat().st_mtime for p in folder.rglob("*") if p.is_file() and ".venv" not in p.parts), default=0)
        apps.append({
            "name": folder.name,
            "goal": goal,
            "tests": "pass" if "PASS" in test_line else "fail" if "FAIL" in test_line else "none",
            "review": "approved" if "APPROVED" in review_line else "changes" if "CHANGES" in review_line else "none",
            "files": files,
            "updated": newest,
            "has_web": app_web_info(folder) is not None,
            "running_url": running_url(folder.name),
        })
    apps.sort(key=lambda a: -a["updated"])
    return apps


def read_app_file(app: str, name: str) -> str | None:
    if name not in APP_FILES or not re.fullmatch(r"[\w.\- ]+", app) or app in SKIP_DIRS:
        return None
    path = (ROOT / app / name).resolve()
    if ROOT not in path.parents or not path.exists():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- runs
class Run:
    """One `claude -p` process and the events read from its output."""

    def __init__(self, prompt: str, kind: str, mode: str, model: str):
        self.id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        self.prompt = prompt
        self.kind = kind
        self.mode = mode
        self.model = model
        self.started = time.time()
        self.ended: float | None = None
        self.status = "starting"
        self.events: list[dict] = []
        self.agents: dict[str, str] = {}
        self.tool_agents: dict[str, str] = {}
        self.result: dict | None = None
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        RUNS_DIR.mkdir(exist_ok=True)
        self.raw_log = RUNS_DIR / f"{self.id}.jsonl"

    # -- public
    def summary(self) -> dict:
        return {
            "id": self.id, "prompt": self.prompt, "kind": self.kind, "mode": self.mode,
            "model": self.model or "default", "status": self.status, "started": self.started,
            "ended": self.ended, "agents": dict(self.agents), "result": self.result,
            "event_count": len(self.events),
        }

    def add(self, kind: str, agent: str, text: str, **extra) -> None:
        with self.lock:
            if len(self.events) < MAX_EVENTS:
                self.events.append({"i": len(self.events), "t": time.time(), "kind": kind, "agent": agent, "text": text, **extra})

    def start(self, claude: str) -> None:
        args = [claude, "-p", self.prompt, "--output-format", "stream-json", "--verbose",
                "--permission-mode", self.mode, "--permission-prompts", "none", "--forward-subagent-text"]
        if self.model:
            args += ["--model", self.model]
        env = dict(os.environ)
        env.setdefault("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS", "0")  # wait for background agents however long they take
        env.setdefault("BASH_DEFAULT_TIMEOUT_MS", "600000")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        self.add("system", "main", f"Starting: {self.prompt}")
        try:
            self.proc = subprocess.Popen(
                args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, creationflags=flags,
            )
        except OSError as exc:
            self.status = "failed"
            self.ended = time.time()
            self.add("error", "main", f"Could not start Claude Code: {exc}")
            return
        self.status = "running"
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def stop(self) -> None:
        if not self.proc or self.proc.poll() is not None:
            return
        self.status = "stopping"
        self.add("warn", "main", "Stop requested")
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
        else:
            self.proc.terminate()

    # -- reading output
    def _read_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", errors="replace").strip()
            if line:
                self.add("stderr", "main", short(line, 600))

    def _read_stdout(self) -> None:
        assert self.proc and self.proc.stdout
        with self.raw_log.open("ab") as log:
            for raw in self.proc.stdout:
                log.write(raw)
                log.flush()
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    self.add("text", "main", short(line, 600))
                    continue
                try:
                    self._handle(message)
                except Exception as exc:  # never let one odd message stop the reader
                    self.add("warn", "main", f"Could not read an event: {exc}")
        code = self.proc.wait()
        self.ended = time.time()
        for name, state in self.agents.items():
            if state == "running":
                self.agents[name] = "done" if code == 0 else "stopped"
        if self.status == "stopping":
            self.status = "stopped"
        elif self.result and self.result.get("is_error"):
            self.status = "failed"
        else:
            self.status = "done" if code == 0 else "failed"
        self.add("system", "main", f"Finished ({self.status}, exit code {code})")

    def _agent_for(self, parent: str | None) -> str:
        if not parent:
            return "main"
        if parent in self.tool_agents:
            return self.tool_agents[parent]
        if parent.startswith("forked-command-"):
            return "build-app"
        return "agent"

    def _set_running(self, name: str) -> None:
        for other, state in self.agents.items():
            if state == "running" and other != name and other in PIPELINE and name in PIPELINE:
                self.agents[other] = "done"
        self.agents[name] = "running"

    def _handle(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "system":
            sub = msg.get("subtype")
            if sub == "init":
                self.add("system", "main", f"Session ready · model {msg.get('model', '?')}")
            elif sub == "api_retry":
                self.add("warn", "main", f"API retry {msg.get('attempt')}/{msg.get('max_retries')} ({msg.get('error')})")
            elif sub == "permission_denied":
                self.add("warn", "main", "Permission denied: " + short(json.dumps({k: v for k, v in msg.items() if k not in ("uuid", "session_id")}), 300))
            return

        if kind == "assistant":
            agent = self._agent_for(msg.get("parent_tool_use_id"))
            for block in (msg.get("message") or {}).get("content") or []:
                btype = block.get("type")
                if btype == "text" and block.get("text", "").strip():
                    self.add("text", agent, block["text"].strip())
                elif btype == "tool_use":
                    self._tool_use(agent, block)
            return

        if kind == "user":
            agent = self._agent_for(msg.get("parent_tool_use_id"))
            content = (msg.get("message") or {}).get("content")
            if not isinstance(content, list):
                return
            for block in content:
                if block.get("type") != "tool_result":
                    continue
                text = block.get("content")
                if isinstance(text, list):
                    text = " ".join(part.get("text", "") for part in text if isinstance(part, dict))
                text = str(text or "")
                tool_id = block.get("tool_use_id", "")
                if tool_id in self.tool_agents:
                    sub = self.tool_agents[tool_id]
                    if "background" not in text.lower():
                        self.agents[sub] = "done"
                        self.add("agent_done", sub, short(text, 500))
                elif block.get("is_error"):
                    self.add("warn", agent, "Tool error: " + short(text, 300))
            return

        if kind == "result":
            usage = msg.get("usage") or {}
            self.result = {
                "is_error": bool(msg.get("is_error")),
                "text": msg.get("result") or "",
                "cost_usd": msg.get("total_cost_usd"),
                "duration_ms": msg.get("duration_ms"),
                "turns": msg.get("num_turns"),
                "input_tokens": (usage.get("input_tokens") or 0) + (usage.get("cache_read_input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0),
                "output_tokens": usage.get("output_tokens") or 0,
            }
            self.add("result", "main", msg.get("result") or "(no final message)", is_error=bool(msg.get("is_error")))

    def _tool_use(self, agent: str, block: dict) -> None:
        name = block.get("name", "")
        data = block.get("input") or {}
        if name in ("Agent", "Task"):
            sub = data.get("subagent_type") or data.get("name") or "agent"
            self.tool_agents[block.get("id", "")] = sub
            self._set_running(sub)
            self.add("agent_start", sub, data.get("description") or short(data.get("prompt", ""), 200))
            return
        if name == "Bash":
            detail = data.get("command", "")
        elif name in ("Read", "Write", "Edit", "NotebookEdit"):
            detail = rel(data.get("file_path", ""))
        elif name in ("Glob", "Grep"):
            detail = data.get("pattern", "")
        elif name == "Skill":
            detail = data.get("skill", "")
        elif name in ("TodoWrite", "TaskCreate", "TaskUpdate"):
            detail = "updated task list"
        else:
            detail = short(json.dumps(data), 160) if data else ""
        self.add("tool", agent, short(detail, 300), tool=name)


RUNS: dict[str, Run] = {}
RUNS_LOCK = threading.Lock()


# --------------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "AgentDashboard/1.0"

    def log_message(self, fmt: str, *args) -> None:  # keep the console quiet
        pass

    # -- safety checks
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _write_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
            return False
        return secrets.compare_digest(self.headers.get("X-Dashboard-Token", ""), TOKEN)

    # -- responses
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    # -- GET
    def do_GET(self) -> None:
        if not self._host_ok():
            return self._error(HTTPStatus.FORBIDDEN, "Bad host")
        url = urlparse(self.path)
        path = url.path
        query = parse_qs(url.query)

        if path in ("/", "/index.html"):
            html = (STATIC_DIR / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if path in ("/style.css", "/app.js"):
            ctype = "text/css" if path.endswith(".css") else "text/javascript"
            return self._send(200, (STATIC_DIR / path[1:]).read_bytes(), ctype + "; charset=utf-8")
        if path == "/api/status":
            claude = find_claude()
            return self._json({"root": str(ROOT), "claude": claude, "agents": list_agents(),
                               "has_build_app": (ROOT / ".claude" / "skills" / "build-app" / "SKILL.md").exists()})
        if path == "/api/apps":
            return self._json(list_apps())
        if path == "/api/app-file":
            text = read_app_file(query.get("app", [""])[0], query.get("file", [""])[0])
            return self._json({"text": text}) if text is not None else self._error(404, "File not found")
        if path == "/api/runs":
            with RUNS_LOCK:
                runs = sorted(RUNS.values(), key=lambda r: -r.started)
            return self._json([r.summary() for r in runs])
        match = re.fullmatch(r"/api/runs/([\w-]+)", path)
        if match:
            run = RUNS.get(match.group(1))
            if not run:
                return self._error(404, "No such run")
            since = int(query.get("since", ["0"])[0] or 0)
            with run.lock:
                events = run.events[since:]
            return self._json({"run": run.summary(), "events": events})
        return self._error(404, "Not found")

    # -- POST
    def do_POST(self) -> None:
        if not self._host_ok() or not self._write_ok():
            return self._error(HTTPStatus.FORBIDDEN, "Forbidden")
        length = min(int(self.headers.get("Content-Length") or 0), 20_000)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._error(400, "Bad JSON")
        path = urlparse(self.path).path

        if path == "/api/runs":
            text = " ".join(str(body.get("text", "")).split())[:2000]
            kind = body.get("kind", "build")
            mode = body.get("mode", "auto")
            model = body.get("model", "")
            if not text:
                return self._error(400, "Write an idea or a task first")
            if kind not in ("build", "task") or mode not in PERMISSION_MODES or model not in MODELS:
                return self._error(400, "Bad option")
            claude = find_claude()
            if not claude:
                return self._error(500, "Claude Code ('claude') was not found. Install it and restart the dashboard.")
            if claude.lower().endswith((".cmd", ".bat")):
                text = re.sub(r'[\"%^&|<>!]', "", text)  # batch files cannot take these characters safely
            if re.match(r"/build-app\b", text, re.I):
                kind = "build"  # the user typed the command themselves
            if kind == "build":
                text = re.sub(r"^/build-app\b\s*", "", text, flags=re.I).strip()
                if not text:
                    return self._error(400, "Write what the app should do after /build-app")
                prompt = f"/build-app {text}"
            else:
                prompt = text
            run = Run(prompt, kind, mode, model)
            with RUNS_LOCK:
                RUNS[run.id] = run
            run.start(claude)
            return self._json(run.summary(), 201)

        if path in ("/api/apps/open", "/api/apps/stop"):
            name = str(body.get("app", ""))
            if path.endswith("stop"):
                stop_app(name)
                return self._json({"stopped": name})
            try:
                return self._json({"url": start_app(name)})
            except ValueError as exc:
                return self._error(400, str(exc))

        match = re.fullmatch(r"/api/runs/([\w-]+)/stop", path)
        if match:
            run = RUNS.get(match.group(1))
            if not run:
                return self._error(404, "No such run")
            run.stop()
            return self._json(run.summary())
        return self._error(404, "Not found")


def main() -> None:
    if not (ROOT / ".claude").is_dir():
        print(f"Warning: {ROOT} has no .claude folder. Put the dashboard folder inside your agent project.")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    url = f"http://{HOST}:{PORT}"
    print(f"Agent Team dashboard running at {url}")
    print(f"Project folder: {ROOT}")
    print("Press Ctrl+C to stop.")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping…")
        for name in list(APP_SERVERS):
            stop_app(name)
        for run in list(RUNS.values()):
            run.stop()
        server.server_close()


if __name__ == "__main__":
    main()
