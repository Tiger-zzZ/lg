"""Start the local research stack and shut it down as one process group."""

import argparse
from contextlib import suppress
import os
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def wait_for(server, url):
    for _ in range(120):
        if server.poll() is not None:
            raise SystemExit(f"Service exited before {url} was ready.")
        try:
            with urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return
        except (TimeoutError, URLError):
            time.sleep(0.25)
    raise SystemExit(f"Timed out waiting for {url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a2a", action="store_true", help="Start a local A2A researcher on port 9999")
    parser.add_argument("--claude-code", action="store_true", help="Use the signed-in Claude Code CLI for research")
    args = parser.parse_args()
    for name in ["uv", "npm", "node"] + (["claude"] if args.claude_code else []):
        if not shutil.which(name):
            raise SystemExit(f"{name} is required. See the setup section in README.md.")
    ports = [3000, 8000] + ([9999] if args.a2a else [])
    for port in ports:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError as exc:
                raise SystemExit(f"Cannot start on port {port}: {exc}") from None

    subprocess.run(["uv", "sync", "--frozen", "--extra", "a2a", "--extra", "dev"], cwd=BACKEND, check=True)
    modules = FRONTEND / "node_modules"
    vite = modules / "vite/bin/vite.js"
    if not vite.is_file() or any(not (modules / dep).is_dir() for dep in ("react-markdown", "remark-gfm")):
        subprocess.run(["npm", "ci"], cwd=FRONTEND, check=True)
    env = os.environ.copy()
    children = []

    def start(cmd, cwd, url, child_env):
        child = subprocess.Popen(cmd, cwd=cwd, env=child_env, start_new_session=True)
        children.append(child)
        wait_for(child, url)

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        python = ["uv", "run", "--no-sync", "python"]
        if args.a2a:
            url = "http://127.0.0.1:9999/"
            start(python + ["../extras/a2a/server.py"], BACKEND, url + ".well-known/agent-card.json",
                  dict(env, A2A_HOST="127.0.0.1", A2A_PORT="9999", A2A_URL=url))
            env["A2A_RESEARCH_URL"] = url
        if args.claude_code:
            env["RESEARCH_PROVIDER"] = "claude-code"
        start(python + ["-m", "uvicorn", "app.main:app", "--port", "8000"],
              BACKEND, "http://127.0.0.1:8000/health", env)
        start(["node", str(vite), "--strictPort"], FRONTEND, "http://127.0.0.1:3000/",
              dict(os.environ, LG_API_PROXY="http://127.0.0.1:8000"))
        print("LG Research is running at http://127.0.0.1:3000/  (Ctrl+C to stop)", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise SystemExit("A service exited unexpectedly.")
    except KeyboardInterrupt:
        pass
    finally:
        for child in reversed(children):
            if child.poll() is None:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGTERM)
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()


if __name__ == "__main__":
    main()
