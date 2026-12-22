# =============================================================================
# SYNWAVE - tools/screenshots.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Takes the screenshots of the README in docs/screenshots by running the software: see .github/workflows/screenshots.yml."""
import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from termshot import draw, run  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
API = "http://127.0.0.1:8470"


def start(server: Path, folder: Path) -> tuple[subprocess.Popen[bytes], dict[str, str]]:
    """A built SYNWAVE-SERVER with its simulated subsystem and one engineer made for this run."""
    login = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
    entry = {"actor": "demo-engineer", "role": "engineer", "token_sha256": hashlib.sha256(login.encode()).hexdigest()}
    users = folder / "users.json"
    users.write_text(json.dumps({"tokens": [entry]}), encoding="utf-8")
    env = {**os.environ, "SYNWAVE_SECURITY_FILE": str(users), "SYNWAVE_SIMULATOR_CONTROL": "1", "SYNWAVE_MQTT_URL": ""}
    child = subprocess.Popen(["node", "dist/server.mjs"], cwd=server, env=env)
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"{API}/api/health", timeout=1):
                return child, {**os.environ, "TOKEN": login, "SYNWAVE_TOKEN": login}
        except OSError:
            time.sleep(0.1)
    child.kill()
    raise SystemExit("the server did not answer; build it first (npm ci && npm run build)")


def fault_file(folder: Path, name: str) -> Path:
    """The body of the command that switches a simulated fault on."""
    path = folder / f"{name}.json"
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    path.write_text(json.dumps({"command_id": secrets.token_hex(16), "actor": "demo-engineer", "target": "simulator", "action": "sim.fault",
                                "timestamp_utc": stamp, "parameters": {"fault": name, "active": True}}), encoding="utf-8")
    return path


def main() -> None:
    folder = Path(tempfile.mkdtemp(prefix="synwave-shots-"))
    server = Path(os.environ.get("SYNWAVE_SERVER_DIR", ROOT.parent / "SYNWAVE-SERVER")).resolve()
    child, env = start(server, folder)
    env["PYTHONPATH"] = str(ROOT / "python" / "src")
    try:
        health = run("python examples/health.py", env=env, cwd=ROOT)
        state = run("python examples/read_state.py", env=env, cwd=ROOT)
        draw(OUT / "health-and-state.png", [("python examples/health.py", health), ("python examples/read_state.py", state)], 20)
        follow = subprocess.Popen([sys.executable, "-u", "examples/follow_events.py"], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        time.sleep(3)
        body = fault_file(folder, "sensor_fault").read_bytes()
        request = urllib.request.Request(f"{API}/api/v1/sim/faults", data=body, headers={"Authorization": f"Bearer {env['TOKEN']}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as answer:
            answer.read()
        time.sleep(3)
        follow.send_signal(2)  # Ctrl+C, which the example handles
        output = follow.communicate(timeout=10)[0].decode("utf-8").rstrip("\n")
        draw(OUT / "follow-events.png", [("python examples/follow_events.py", output)], 30)
    finally:
        child.kill()


if __name__ == "__main__":
    main()
