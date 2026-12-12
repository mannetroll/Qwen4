"""Install and control the project-local oMLX instance."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config"
BASE = ROOT / ".omlx"
SERVER_HOME = BASE / "server"
VENV = ROOT / ".venv-omlx"
PYTHON = VENV / "bin/python"
OMLX = VENV / "bin/omlx"
LOG = ROOT / "logs/omlx-server.log"
STATE = BASE / "server-state.json"
RECEIPT = BASE / "verified-model.json"
MANIFEST = CONFIG / "omlx-install.json"
REQUIREMENTS = CONFIG / "omlx-requirements.txt"
RUNTIME_RECEIPT = BASE / "installed-runtime.json"
LOCAL_HTTP = build_opener(ProxyHandler({}))
GIB = 1024**3


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    fd, filename = tempfile.mkstemp(dir=path.parent)
    temporary = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(json.dumps(data, indent=2) + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def output(*args):
    return run(*args, stdout=subprocess.PIPE, text=True).stdout.strip()


def hash_file(path, algorithm="sha256", header=b""):
    digest = hashlib.new(algorithm, header)
    with path.open("rb") as file:
        while chunk := file.read(4 * 1024**2):
            digest.update(chunk)
    return digest.hexdigest()


def model_path(model):
    return ROOT / "models" / model["repo"].split("/")[-1]


def file_stamps(model):
    stamps = {}
    for name, spec in model["files"].items():
        try:
            stat = (model_path(model) / name).stat()
        except FileNotFoundError:
            continue
        if stat.st_size == spec["bytes"]:
            stamps[name] = [stat.st_size, stat.st_mtime_ns]
    return stamps


def model_verified(model):
    if not RECEIPT.is_file():
        return False
    return read(RECEIPT) == {
        "manifest_sha256": hash_file(MANIFEST),
        "files": file_stamps(model),
    }


def runtime_stamp(build):
    return {"wheel_sha256": build["sha256"], "requirements_sha256": hash_file(REQUIREMENTS)}


def runtime_ready(build):
    return (
        OMLX.is_file()
        and PYTHON.is_file()
        and RUNTIME_RECEIPT.is_file()
        and read(RUNTIME_RECEIPT) == runtime_stamp(build)
        and output(OMLX, "--version").split()[-1] == build["version"]
    )


def setup(install, settings, verify=False):
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("oMLX setup requires native Apple Silicon macOS.")
    if int(platform.mac_ver()[0].split(".")[0]) < 15:
        raise RuntimeError("The pinned oMLX wheel requires macOS 15 or newer.")
    if not shutil.which("uv"):
        raise RuntimeError("uv is required. Install it from https://docs.astral.sh/uv/.")

    model = install["model"]
    directory = model_path(model)
    directory.mkdir(parents=True, exist_ok=True)
    total_bytes = sum(spec["bytes"] for spec in model["files"].values())
    present = file_stamps(model)
    missing = sum(spec["bytes"] for name, spec in model["files"].items() if name not in present)
    partial = sum(path.stat().st_blocks * 512 for path in directory.rglob("*.incomplete"))
    free = shutil.disk_usage(directory).free
    print(f"Model {total_bytes/GIB:.2f} GiB, disk free {free/GIB:.2f} GiB.", flush=True)
    if free < max(0, missing - partial) + 10 * GIB:
        raise RuntimeError("Free space must cover the remaining model and 10 GiB of runtime/cache headroom.")

    build = install["runtime"]
    env = dict(os.environ, UV_CACHE_DIR=str(ROOT / ".uv-cache"))
    if not PYTHON.is_file():
        run("uv", "venv", "--python", build["python"], VENV, env=env)
    if not runtime_ready(build):
        wheel = BASE / "artifacts" / build["wheel"].rsplit("/", 1)[-1]
        wheel.parent.mkdir(parents=True, exist_ok=True)
        if not wheel.is_file() or hash_file(wheel) != build["sha256"]:
            part = wheel.with_suffix(".part")
            run("curl", "--fail", "--location", "--retry", "3", "--output", part, build["wheel"])
            if hash_file(part) != build["sha256"]:
                raise RuntimeError("The oMLX wheel failed SHA-256 verification.")
            part.replace(wheel)
        run("uv", "pip", "install", "--python", PYTHON,
            "-r", REQUIREMENTS, wheel, env=env)
        run("uv", "pip", "check", "--python", PYTHON, env=env)
        write(RUNTIME_RECEIPT, runtime_stamp(build))

    run(PYTHON, "-c", """
import mlx.core as mx
from omlx.custom_kernels import native_kernel_status
import sys

info = mx.device_info()
if not mx.metal.is_available() or mx.default_device() != mx.gpu:
    raise SystemExit("Native MLX Metal GPU is unavailable.")
if info["memory_size"] < int(float(sys.argv[1]) * 1024**3) + 8 * 1024**3:
    raise SystemExit("The memory guard setting must leave at least 8 GiB for macOS.")
a = mx.ones((64, 64), stream=mx.gpu)
if (a @ a)[0, 0].item() != 64:
    raise SystemExit("MLX GPU operation failed.")
print("Metal GPU:", info["device_name"], " | Native kernels:", native_kernel_status())
""", str(settings["memory_guard_gib"]))

    if not verify and model_verified(model):
        print(f"Verified model ready at {directory}")
        return
    if missing:
        env.update(HF_HOME=str(ROOT / ".hf-cache"), HF_HUB_DISABLE_XET="1", HF_HUB_DOWNLOAD_TIMEOUT="120")
        run(VENV / "bin/hf", "download", model["repo"], "--revision", model["revision"],
            "--local-dir", directory, "--max-workers", "6", env=env)
    stamps = file_stamps(model)
    for name, spec in model["files"].items():
        if name not in stamps:
            raise RuntimeError(f"Missing file or unexpected byte count: {name}")
        path = directory / name
        if "sha256" in spec:
            actual = hash_file(path)
            expected = spec["sha256"]
        else:
            actual = hash_file(path, "sha1", f"blob {spec['bytes']}\0".encode())
            expected = spec["git_blob_sha1"]
        if actual != expected:
            raise RuntimeError(f"Checksum mismatch: {path}. Move the damaged file aside and rerun setup.")
        if path.suffix == ".safetensors":
            print(f"Verified {name}", flush=True)
    if stamps != file_stamps(model):
        raise RuntimeError("Model files changed during verification. Rerun setup.")
    write(RECEIPT, {"manifest_sha256": hash_file(MANIFEST), "files": stamps})
    print(f"Verified model ready at {directory}")


def process_start(pid):
    result = subprocess.run(["ps", "-p", str(pid), "-o", "lstart=", "-o", "stat="],
                            capture_output=True, text=True)
    fields = result.stdout.strip().rsplit(maxsplit=1)
    if result.returncode == 0 and len(fields) == 2 and "Z" not in fields[1]:
        return fields[0]
    return None


def running():
    if STATE.is_file():
        state = read(STATE)
        if process_start(state["pid"]) == state["process_start"]:
            return state
    return None


def http(port, route):
    with LOCAL_HTTP.open(f"http://127.0.0.1:{port}{route}", timeout=2) as response:
        return json.load(response)


def wait_ready(state):
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        if process_start(state["pid"]) != state["process_start"]:
            raise RuntimeError(f"oMLX exited during startup. See {LOG}")
        try:
            health = http(state["port"], "/health")
            status = http(state["port"], "/api/status")
            if health["pid"] == state["pid"] and health["status"] == "healthy":
                if state["model"] not in status["loaded_models"]:
                    raise RuntimeError(f"oMLX failed to preload {state['model']}. See {LOG}")
                if "ready_seconds" not in state:
                    state["ready_seconds"] = round(time.time() - state["started"], 3)
                    write(STATE, state)
                return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.5)
    raise RuntimeError(f"oMLX startup exceeded 15 minutes. See {LOG}")


def start(install, settings, args):
    state = running()
    existing = state is not None
    if state:
        if (state["mtp"], state["prefix_cache"]) != (args.mtp == "on", not args.no_cache):
            raise RuntimeError("The running instance has different settings. Stop it before changing modes.")
    else:
        model = install["model"]
        if not runtime_ready(install["runtime"]) or not model_verified(model):
            setup(install, settings)
        port = settings["port"]
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            test.bind(("127.0.0.1", port))

        name = model_path(model).name
        model_settings = read(CONFIG / "omlx-model.json")
        model_settings["mtp_enabled"] = args.mtp == "on"
        SERVER_HOME.mkdir(parents=True, exist_ok=True)
        version = output(PYTHON, "-c", "from omlx.model_settings import SETTINGS_VERSION; print(SETTINGS_VERSION)")
        write(SERVER_HOME / "model_settings.json", {"version": int(version), "models": {name: model_settings}})
        global_path = SERVER_HOME / "settings.json"
        global_settings = read(global_path) if global_path.is_file() else {}
        auth = global_settings.setdefault("auth", {})
        auth["skip_api_key_verification"] = True
        # oMLX 0.8.5 initializes browser chat only after it has a value to store.
        if not auth.get("api_key"):
            auth["api_key"] = secrets.token_urlsafe(32)
        server_settings = global_settings.setdefault("server", {})
        server_settings["cors_origins"] = []
        server_settings["distributed_inference_enabled"] = False
        write(global_path, global_settings)

        command = [
            OMLX, "serve", "--base-path", SERVER_HOME, "--model-dir", model_path(model).parent,
            "--host", "127.0.0.1", "--port", str(port),
            "--memory-guard-gb", str(settings["memory_guard_gib"]),
            "--max-concurrent-requests", str(settings["max_concurrent_requests"]), "--no-hf-cache",
        ]
        if args.no_cache:
            command.append("--no-cache")
        else:
            command.extend(["--paged-ssd-cache-dir", SERVER_HOME / "kv-cache",
                            "--paged-ssd-cache-max-size", settings["ssd_cache_size"],
                            "--hot-cache-max-size", settings["hot_cache_size"]])
        env = dict(os.environ, HF_HOME=str(ROOT / ".hf-cache"),
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", OMLX_HEADLESS="0")
        LOG.parent.mkdir(parents=True, exist_ok=True)
        started = time.time()
        with LOG.open("a") as log:
            print(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} MTP {args.mtp} ---", file=log, flush=True)
            server = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                      stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        state = {"pid": server.pid, "process_start": process_start(server.pid), "started": started,
                 "port": port, "model": name, "mtp": args.mtp == "on", "prefix_cache": not args.no_cache}
        if state["process_start"] is None:
            raise RuntimeError(f"oMLX exited immediately. See {LOG}")
        write(STATE, state)
    if "ready_seconds" not in state:
        print(f"Loading {state['model']} (PID {state['pid']}). Log {LOG}", flush=True)
    try:
        wait_ready(state)
    except RuntimeError:
        if not existing:
            stop()
        raise
    base = f"http://127.0.0.1:{state['port']}"
    print(f"oMLX ready at {base}/v1 ({state['ready_seconds']:.2f} s to ready).", flush=True)
    if not args.no_browser:
        run("open", base + "/admin/chat")


def stop():
    state = running()
    if state:
        os.kill(state["pid"], signal.SIGTERM)
        deadline = time.monotonic() + 30
        while running() and time.monotonic() < deadline:
            time.sleep(0.25)
        if running():
            raise RuntimeError(f"oMLX PID {state['pid']} did not exit after SIGTERM. See {LOG}")
    STATE.unlink(missing_ok=True)
    print("oMLX stopped.")


def status():
    state = running()
    if not state:
        print("oMLX is stopped.")
        return 1
    try:
        details = http(state["port"], "/api/status")
    except (URLError, TimeoutError):
        details = {"status": "starting or unavailable"}
    print(json.dumps({**state, **details}, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("setup").add_argument("--verify", action="store_true")
    launch = commands.add_parser("start")
    launch.add_argument("--no-browser", action="store_true")
    launch.add_argument("--no-cache", action="store_true")
    launch.add_argument("--mtp", choices=("on", "off"), default=None)
    commands.add_parser("stop")
    commands.add_parser("status")
    args = parser.parse_args()
    if args.action == "status":
        return status()

    BASE.mkdir(parents=True, exist_ok=True)
    with (BASE / "lifecycle.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == "stop":
            stop()
        else:
            install = read(MANIFEST)
            settings = read(CONFIG / "omlx-server.json")
            if args.action == "setup":
                setup(install, settings, args.verify)
            else:
                if args.mtp is None:
                    args.mtp = "on" if read(CONFIG / "omlx-model.json")["mtp_enabled"] else "off"
                start(install, settings, args)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
