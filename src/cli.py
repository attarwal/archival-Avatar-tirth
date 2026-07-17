"""Cross-platform command-line interface for Philosophy Avatar."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Sequence


ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / ".run"
SERVER_PID_FILE = STATE_DIR / "server.json"
OLLAMA_PID_FILE = STATE_DIR / "ollama.json"
SERVER_LOG = ROOT / "server.log"
OLLAMA_LOG = ROOT / "ollama.log"
SERVER_URL = "http://127.0.0.1:8000/"


def _load_dotenv() -> dict[str, str]:
    values: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _setting(name: str, default: str = "") -> str:
    return os.environ.get(name, _load_dotenv().get(name, default))


def _llm_provider() -> str:
    return _setting("LLM_PROVIDER", "ollama").strip().lower()


def _url_available(url: str, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 500
    except (OSError, urllib.error.URLError):
        return False


def _process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except (OSError, ProcessLookupError):
        return False
    return True


def _read_pid(path: Path) -> dict[str, object] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data.get("pid"), int) and isinstance(data.get("token"), str):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return None


def _write_pid(path: Path, pid: int, token: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"pid": pid, "token": token, "root": str(ROOT)}),
        encoding="utf-8",
    )
    temporary.replace(path)


def _command_line(pid: int) -> str | None:
    try:
        if os.name == "nt":
            command = [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    f"(Get-CimInstance Win32_Process -Filter \"ProcessId={pid}\")"
                    ".CommandLine"
                ),
            ]
        else:
            command = ["ps", "-p", str(pid), "-o", "command="]
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _is_owned_process(data: dict[str, object], child_name: str) -> bool:
    pid = int(data["pid"])
    if not _process_alive(pid):
        return False
    command_line = _command_line(pid)
    if not command_line:
        return False
    return (
        "src.cli" in command_line
        and child_name in command_line
        and str(data["token"]) in command_line
    )


def _detached_options() -> dict[str, object]:
    if os.name == "nt":
        return {
            "creationflags": (
                subprocess.CREATE_NEW_PROCESS_GROUP
                | subprocess.DETACHED_PROCESS
                | subprocess.CREATE_NO_WINDOW
            )
        }
    return {"start_new_session": True}


def _start_child(child_name: str, pid_file: Path, log_file: Path) -> int:
    existing = _read_pid(pid_file)
    if existing and _is_owned_process(existing, child_name):
        return int(existing["pid"])
    pid_file.unlink(missing_ok=True)
    token = secrets.token_urlsafe(18)
    command = [
        sys.executable,
        "-c",
        "from src.cli import _child_entry; raise SystemExit(_child_entry())",
        child_name,
        token,
    ]
    with log_file.open("ab") as output:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            **_detached_options(),
        )
    _write_pid(pid_file, process.pid, token)
    return process.pid


def _terminate_owned(pid_file: Path, child_name: str, label: str) -> bool:
    data = _read_pid(pid_file)
    if not data:
        pid_file.unlink(missing_ok=True)
        print(f"{label} is not managed by this project.")
        return True
    if not _process_alive(int(data["pid"])):
        pid_file.unlink(missing_ok=True)
        print(f"{label} is not running.")
        return True
    if not _is_owned_process(data, child_name):
        print(f"Refusing to terminate PID {data['pid']}: ownership could not be verified.")
        return False

    pid = int(data["pid"])
    try:
        if os.name == "nt":
            result = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0 and _process_alive(pid):
                raise OSError(result.stderr.strip() or "taskkill failed")
        else:
            os.kill(pid, signal.SIGTERM)
        for _ in range(50):
            if not _process_alive(pid):
                break
            time.sleep(0.1)
        else:
            if os.name != "nt":
                os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except OSError as exc:
        print(f"Could not stop {label}: {exc}", file=sys.stderr)
        return False
    pid_file.unlink(missing_ok=True)
    print(f"Stopped {label} (PID {pid}).")
    return True


def _ensure_ollama() -> bool:
    if _llm_provider() != "ollama":
        return True
    base_url = _setting("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    if _url_available(f"{base_url}/api/tags", timeout=2):
        return True
    if not shutil.which("ollama"):
        print(
            "LLM_PROVIDER is ollama, but Ollama is unavailable. Install it or choose another provider.",
            file=sys.stderr,
        )
        return False
    pid = _start_child("_ollama-child", OLLAMA_PID_FILE, OLLAMA_LOG)
    for _ in range(30):
        if _url_available(f"{base_url}/api/tags", timeout=1):
            print(f"Started Ollama (supervisor PID {pid}).")
            return True
        time.sleep(0.25)
    print(f"Ollama did not become ready. Check {OLLAMA_LOG}.", file=sys.stderr)
    return False


def _ensure_server() -> bool:
    if _url_available(SERVER_URL):
        return True
    pid = _start_child("_serve-child", SERVER_PID_FILE, SERVER_LOG)
    for _ in range(40):
        if _url_available(SERVER_URL):
            print(f"Started server at {SERVER_URL} (PID {pid}).")
            return True
        if not _process_alive(pid):
            break
        time.sleep(0.25)
    print(f"Server did not become ready. Check {SERVER_LOG}.", file=sys.stderr)
    return False


def _run_module(module: str, arguments: Sequence[str] = ()) -> int:
    result = subprocess.run(
        [sys.executable, "-m", module, *arguments],
        cwd=ROOT,
        check=False,
    )
    return result.returncode


def command_doctor(_: argparse.Namespace) -> int:
    failures = 0

    def check(label: str, passed: bool, detail: str) -> None:
        nonlocal failures
        print(f"{'OK' if passed else 'FAIL'}  {label}: {detail}")
        if not passed:
            failures += 1

    check(
        "Python",
        sys.version_info >= (3, 11),
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
    )
    check("Virtual environment", sys.prefix != sys.base_prefix, sys.prefix)
    check(".env", (ROOT / ".env").is_file(), "present" if (ROOT / ".env").is_file() else "missing")

    for module in ("fastapi", "uvicorn", "chromadb", "sentence_transformers"):
        check(f"Package {module}", importlib.util.find_spec(module) is not None, "installed")
    for module in ("PyQt5", "sounddevice", "soundfile", "faster_whisper"):
        check(f"Desktop package {module}", importlib.util.find_spec(module) is not None, "installed")
    for module in ("pyvirtualcam", "playwright"):
        check(f"Meeting package {module}", importlib.util.find_spec(module) is not None, "installed")

    provider = _llm_provider()
    check("LLM provider", provider in {"ollama", "openai", "anthropic", "local"}, provider)
    if provider == "ollama":
        base_url = _setting("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
        available = _url_available(f"{base_url}/api/tags", timeout=2)
        check("Ollama", available, base_url)
    elif provider == "openai":
        check("OpenAI credentials", bool(_setting("OPENAI_API_KEY")), "OPENAI_API_KEY")
    elif provider == "anthropic":
        check("Anthropic credentials", bool(_setting("ANTHROPIC_API_KEY")), "ANTHROPIC_API_KEY")

    print(f"Doctor completed with {failures} failure(s).")
    return 1 if failures else 0


def command_ingest(_: argparse.Namespace) -> int:
    return _run_module("src.ingest.embed_and_upsert")


def command_server(args: argparse.Namespace) -> int:
    if not _ensure_ollama():
        return 1
    if args.foreground:
        import uvicorn

        uvicorn.run("src.server.main:app", host=args.host, port=args.port)
        return 0
    return 0 if _ensure_server() else 1


def _run_with_services(module: str, arguments: Sequence[str] = ()) -> int:
    if not _ensure_ollama() or not _ensure_server():
        return 1
    return _run_module(module, arguments)


def command_voice(_: argparse.Namespace) -> int:
    return _run_with_services("src.voice_interaction")


def command_start(_: argparse.Namespace) -> int:
    return command_voice(argparse.Namespace())


def command_status(_: argparse.Namespace) -> int:
    provider = _llm_provider()
    print(f"LLM provider: {provider}")
    if provider == "ollama":
        base_url = _setting("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
        print(f"Ollama: {'running' if _url_available(base_url + '/api/tags') else 'not running'}")
    data = _read_pid(SERVER_PID_FILE)
    managed = bool(data and _is_owned_process(data, "_serve-child"))
    reachable = _url_available(SERVER_URL)
    state = "running (managed)" if managed else "running (external)" if reachable else "not running"
    print(f"Server: {state}")
    return 0


def command_stop(_: argparse.Namespace) -> int:
    succeeded = _terminate_owned(SERVER_PID_FILE, "_serve-child", "server")
    if OLLAMA_PID_FILE.exists():
        succeeded = (
            _terminate_owned(OLLAMA_PID_FILE, "_ollama-child", "Ollama")
            and succeeded
        )
    return 0 if succeeded else 1


def command_restart(_: argparse.Namespace) -> int:
    if command_stop(argparse.Namespace()) != 0:
        return 1
    return command_start(argparse.Namespace())


def command_meeting(_: argparse.Namespace) -> int:
    return _run_with_services("src.meeting_mode")


def command_zoom_meeting(args: argparse.Namespace) -> int:
    module_args = [args.meeting_id]
    password = args.password_option or args.password
    if password:
        module_args.extend(["--password", password])
    if args.use_sdk:
        module_args.append("--use-sdk")
    return _run_with_services("src.meeting_platforms.zoom_meeting_mode", module_args)


def command_google_meet(args: argparse.Namespace) -> int:
    module_args = [args.meeting_code]
    if args.media_api:
        module_args.append("--media-api")
    if args.no_obs:
        module_args.append("--no-obs")
    if args.name:
        module_args.extend(["--name", args.name])
    return _run_with_services("src.meeting_platforms.google_meet_mode", module_args)


def command_serve_child(_: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("src.server.main:app", host="0.0.0.0", port=8000)
    return 0


def command_ollama_child(_: argparse.Namespace) -> int:
    process = subprocess.Popen(["ollama", "serve"], cwd=ROOT)

    def stop_child(_signum: int, _frame: object) -> None:
        process.terminate()

    if os.name != "nt":
        signal.signal(signal.SIGTERM, stop_child)
        signal.signal(signal.SIGINT, stop_child)
    return process.wait()


def _child_entry() -> int:
    if len(sys.argv) != 3:
        return 2
    child_name = sys.argv[1]
    if child_name == "_serve-child":
        return command_serve_child(argparse.Namespace())
    if child_name == "_ollama-child":
        return command_ollama_child(argparse.Namespace())
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src.cli", description="Manage Philosophy Avatar.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str, handler: object) -> argparse.ArgumentParser:
        child = subparsers.add_parser(name, help=help_text)
        child.set_defaults(handler=handler)
        return child

    add("doctor", "check the local installation", command_doctor)
    add("ingest", "ingest processed corpus files", command_ingest)
    server = add("server", "start the API server", command_server)
    server.add_argument("--foreground", action="store_true")
    server.add_argument("--host", default="0.0.0.0")
    server.add_argument("--port", default=8000, type=int)
    add("voice", "start voice interaction", command_voice)
    add("start", "start the server and voice interaction", command_start)
    add("status", "show managed service status", command_status)
    add("stop", "stop managed background services", command_stop)
    add("restart", "restart the server and voice interaction", command_restart)
    add("meeting", "start virtual camera and microphone mode", command_meeting)

    zoom = add("zoom-meeting", "join a Zoom meeting", command_zoom_meeting)
    zoom.add_argument("meeting_id")
    zoom.add_argument("password", nargs="?")
    zoom.add_argument("--password", "-p", dest="password_option")
    zoom.add_argument("--use-sdk", action="store_true")

    meet = add("google-meet", "join a Google Meet meeting", command_google_meet)
    meet.add_argument("meeting_code")
    meet.add_argument("--media-api", action="store_true")
    meet.add_argument("--no-obs", action="store_true")
    meet.add_argument("--name", default="Philosophy Avatar")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    os.chdir(ROOT)
    args = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
