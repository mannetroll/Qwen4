"""Measure the Mac oMLX server through its OpenAI-compatible API."""

import datetime as dt
from importlib.metadata import version
import json
from pathlib import Path
import re
import statistics
import subprocess
import threading
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".omlx/server-state.json"
LOG = ROOT / "logs/omlx-server.log"
GIB = 1024**3


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def probe(*command):
    try:
        return subprocess.check_output(command, text=True, timeout=3, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""


class MacTelemetry:
    def __init__(self, pid=None):
        from omlx.utils.proc_memory import get_lifetime_max_phys_footprint, get_phys_footprint

        self.footprint = get_phys_footprint
        self.lifetime_peak = get_lifetime_max_phys_footprint
        self.pid = pid
        self.samples = []
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        while True:
            row = {"utc": dt.datetime.now(dt.timezone.utc).isoformat()}
            memory = psutil.virtual_memory()
            row["system_used_gib"] = (memory.total - memory.available) / GIB
            swap = re.search(r"used\s*=\s*([\d.]+)([KMG])", probe("sysctl", "-n", "vm.swapusage"))
            if swap:
                row["swap_used_mib"] = float(swap[1]) * {"K": 1 / 1024, "M": 1, "G": 1024}[swap[2]]
            gpu = re.search(r'"Device Utilization %"\s*=\s*(\d+)',
                            probe("ioreg", "-r", "-d", "1", "-c", "IOAccelerator", "-w0"))
            if gpu:
                row["gpu_util_pct"] = int(gpu[1])
            pid = self.pid
            if pid is None and STATE.is_file():
                pid = read(STATE)["pid"]
            if pid:
                footprint = self.footprint(pid)
                peak = self.lifetime_peak(pid)
                if footprint:
                    row["server_footprint_gib"] = footprint / GIB
                if peak:
                    row["server_lifetime_peak_gib"] = peak / GIB
            self.samples.append(row)
            if self.done.wait(0.5):
                break

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.done.set()
        self.thread.join()

    def summary(self):
        return {
            key: {"min": min(values), "max": max(values), "mean": statistics.mean(values)}
            for key in sorted({key for row in self.samples for key in row if key != "utc"})
            if (values := [row[key] for row in self.samples if key in row])
        }


def control(script, *args):
    subprocess.run([str(ROOT / script), *args], cwd=ROOT, check=True)


def payload(model, prompt, thinking=False):
    return {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "chat_template_kwargs": {"enable_thinking": thinking},
    }


def size_fixture(api, model, nominal, context_window, max_tokens):
    prefix = "Field journal. The reference code for the Aurora relay is MAPLE-4726.\n"
    body = "".join(
        f"Station {n:05}: wind {n % 83} km/h; shipment {n * 17 % 7919:04}; "
        "crew logged battery, tide, and antenna readings.\n"
        for n in range(2400)
    )
    tail = ("\n\nWhat is the reference code for the Aurora relay? "
            "Give the code first, then summarize the field journal in five sentences.")
    target = min(nominal, context_window - max_tokens)
    low, high = 0, len(body)
    best = None
    while low <= high:
        middle = (low + high) // 2
        prompt = prefix + body[:middle] + tail
        count = api.json("/v1/tokenize", payload(model, prompt))["count"]
        if count <= target:
            best = (prompt, count)
            if count == target:
                break
            low = middle + 1
        else:
            high = middle - 1
    if best is None or target - best[1] > 4:
        raise RuntimeError(f"Unable to size the {nominal:,}-token fixture to {target:,} input tokens.")
    return best


def timed_chat(api, model, prompt, max_tokens, pid, path, save, thinking=False):
    request = payload(model, prompt, thinking)
    request.update(stream=True, max_tokens=max_tokens, temperature=0,
                   stream_options={"include_usage": True})
    offset = LOG.stat().st_size
    with MacTelemetry(pid) as telemetry:
        result = api.stream("/v1/chat/completions", request)
    save(path, telemetry.samples)
    result["telemetry"] = telemetry.summary()
    with LOG.open("rb") as log:
        log.seek(offset)
        match = re.search(rb"MTP\[[^\]]+\] [^\n]*?accept=(\d+)/(\d+)", log.read())
    if match:
        result["mtp_acceptance"] = {"accepted": int(match[1]), "drafted": int(match[2])}
    return result


def verify_smoke(api, model):
    models = api.json("/v1/models")
    if model not in [row["id"] for row in models["data"]]:
        raise RuntimeError(f"{model} is missing from /v1/models.")
    request = payload(model, "Reply with the single word READY.")
    request.update(temperature=0, max_tokens=24)
    response = api.json("/v1/chat/completions", request)
    if "READY" not in response["choices"][0]["message"]["content"].upper():
        raise RuntimeError("The nonstreaming readiness prompt did not receive READY.")
    return response


def write_report(data):
    def fmt(number):
        return f"{number:.2f}" if isinstance(number, (int, float)) else "—"

    lines = [
        "## Apple M1 Max oMLX benchmarks", "",
        f"Started {data['started_utc']} on macOS {data['macos']}. "
        f"oMLX {data['runtime']}, MLX {data['mlx']}, model `{data['model']}`.",
        f"Model revision `{data['revision']}`. Raw samples in `{data['run_dir']}`.", "",
        "Each mode uses a new server and one timed request per context with prefix reuse disabled. "
        "The 32K row reserves 128 tokens for the response. "
        "TTFT is measured by the streaming client. Prompt and decode rates come from oMLX usage. "
        "The first sweep request can include Metal compilation. GPU utilization and swap are system-wide. "
        "System memory used is calculated as total minus available. Memory and swap figures are sampled maxima.", "",
        "| MTP | Window | Input | Output | TTFT s | Prompt tok/s | Decode tok/s | Drafts accepted / total | Server footprint GiB | System used GiB | GPU avg / peak % | Swap MiB |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, profile in data["profiles"].items():
        for row in profile["rows"]:
            usage = row["usage"]
            stats = row["telemetry"]
            def maximum(key):
                return stats.get(key, {}).get("max")
            gpu = stats.get("gpu_util_pct", {})
            mtp = row.get("mtp_acceptance")
            accepted = f"{mtp['accepted']} / {mtp['drafted']}" if mtp else "—"
            lines.append(
                f"| {mode} | {row['context'] // 1024}K | {usage['prompt_tokens']:,} | {usage['completion_tokens']:,} | "
                f"{fmt(row['ttft_s'])} | {fmt(usage.get('prompt_tokens_per_second'))} | "
                f"{fmt(usage.get('generation_tokens_per_second'))} | {accepted} | "
                f"{fmt(maximum('server_footprint_gib'))} | {fmt(maximum('system_used_gib'))} | "
                f"{fmt(gpu.get('mean'))} / {fmt(gpu.get('max'))} | {fmt(maximum('swap_used_mib'))} |"
            )
    lines += ["", "### Startup and validation", ""]
    for mode, profile in data["profiles"].items():
        startup = profile.get("startup", {})
        stats = startup.get("telemetry", {})
        peak = stats.get("server_lifetime_peak_gib", {}).get("max")
        lines.append(f"- MTP {mode} reached model-ready state in {fmt(startup.get('ready_seconds'))} s, "
                     f"including {fmt(startup.get('model_load_seconds'))} s to load the model. "
                     f"Kernel-reported peak server footprint during startup was {fmt(peak)} GiB.")
        if profile.get("error"):
            lines.append(f"- MTP {mode} error — {profile['error']}")
        for task, row in profile.get("chat", {}).items():
            lines.append(f"- {task} with MTP {mode} finished with `{row['finish_reason']}` in "
                         f"{fmt(row['elapsed_s'])} s. The response is in the JSON report.")
    if data.get("validation"):
        result = data["validation"]
        lines.append(f"- The default server returned the requested READY response over the nonstreaming API "
                     f"and reached model-ready state in {fmt(result['ready_seconds'])} s.")
        lines.extend(f"- {check}" for check in result.get("checks", []))
    modes = {mode: {row["context"]: row for row in profile["rows"]} for mode, profile in data["profiles"].items()}
    if "on" in modes and "off" in modes:
        lines += ["", "### MTP comparison", "",
                  "| Window | Decode change with MTP | Reference code found, on / off |",
                  "|---|---:|---|"]
        for context in sorted(modes["on"].keys() & modes["off"].keys()):
            on, off = (modes[mode][context] for mode in ("on", "off"))
            on_tps, off_tps = (row["usage"].get("generation_tokens_per_second") for row in (on, off))
            delta = f"{(on_tps / off_tps - 1):+.1%}" if on_tps and off_tps else "—"
            outcomes = " / ".join("yes" if row["needle_found"] else "no" for row in (on, off))
            lines.append(f"| {context // 1024}K | {delta} | {outcomes} |")
    return "\n".join(lines) + "\n"


def run_benchmark(folder, quick, api_factory, prompts, save):
    manifest = read(ROOT / "config/omlx-install.json")
    model = manifest["model"]["repo"].split("/")[-1]
    result = {
        "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "macos": probe("sw_vers", "-productVersion").strip(),
        "runtime": version("omlx"),
        "mlx": version("mlx"),
        "model": model,
        "revision": manifest["model"]["revision"],
        "run_dir": str(folder.relative_to(ROOT)),
        "model_settings": read(ROOT / "config/omlx-model.json"),
        "server_settings": read(ROOT / "config/omlx-server.json"),
        "profiles": {},
    }
    contexts = (1024, 4096) if quick else (1024, 4096, 8192, 16384, 32768)
    fixtures = {}
    report_json = ROOT / "benchmark_results.json"
    report_md = ROOT / "benchmark_results.md"

    def record():
        save(folder / "omlx.json", result)
        all_results = read(report_json) if report_json.exists() else {}
        save(report_json, {**all_results, "macos": result})
        history = report_md.read_text(encoding="utf-8") if report_md.exists() else ""
        history = re.sub(r"(?ms)^## Apple M1 Max comparison\n.*?(?=^## |\Z)", "", history)
        history = history.split("\n## Apple M1 Max oMLX benchmarks", 1)[0].rstrip()
        report_md.write_text((history + "\n\n" if history else "") + write_report(result), encoding="utf-8")

    try:
        for mode in ("on", "off"):
            print(f"Benchmarking oMLX with MTP {mode}", flush=True)
            profile = result["profiles"][mode] = {"rows": [], "chat": {}}
            control("stop.sh")
            try:
                offset = LOG.stat().st_size if LOG.exists() else 0
                with MacTelemetry() as loading:
                    control("start.sh", "--no-browser", "--no-cache", "--mtp", mode)
                state = read(STATE)
                profile["startup"] = {**state, "telemetry": loading.summary()}
                save(folder / f"omlx-{mode}-startup.telemetry.json", loading.samples)
                with LOG.open("rb") as log:
                    log.seek(offset)
                    launch_log = log.read().decode(errors="replace")
                load_times = re.findall(
                    r"(?m)^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+) - omlx.engine_pool - INFO - "
                    r"(?:Loading|Loaded) model: " + re.escape(model) + r"\b", launch_log,
                )
                if len(load_times) == 2:
                    start, end = [dt.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S,%f") for stamp in load_times]
                    profile["startup"]["model_load_seconds"] = (end - start).total_seconds()
                profile["startup"]["mtp_activation_logged"] = "Qwen4-Exp Lightning MTP enabled" in launch_log
                if profile["startup"]["mtp_activation_logged"] != (mode == "on"):
                    raise RuntimeError("The runtime log did not confirm the requested Lightning MTP state.")
                api = api_factory(f"http://127.0.0.1:{state['port']}/v1", direct=True)
                profile["smoke"] = verify_smoke(api, model)
                for context in contexts:
                    print(f"  {context // 1024}K context", flush=True)
                    if context not in fixtures:
                        fixtures[context] = size_fixture(
                            api, model, context, result["model_settings"]["max_context_window"], 128,
                        )
                        (folder / f"omlx-prompt-{context}.txt").write_text(fixtures[context][0], encoding="utf-8")
                    prompt, expected_count = fixtures[context]
                    row = timed_chat(api, model, prompt, 128, state["pid"],
                                     folder / f"omlx-{mode}-{context}.telemetry.json", save)
                    row["context"] = context
                    row["expected_prompt_tokens"] = expected_count
                    row["needle_found"] = "MAPLE-4726" in row["output"].upper()
                    profile["rows"].append(row)
                    record()
                    if row["usage"]["prompt_tokens"] != expected_count:
                        raise RuntimeError(f"Generation and tokenizer disagree on the {context // 1024}K input size.")
                    if row["usage"].get("prompt_tokens_details", {}).get("cached_tokens"):
                        raise RuntimeError("The uncached benchmark reused cached tokens.")
                if mode == "on":
                    for task, prompt in prompts.items():
                        print(f"  {task}", flush=True)
                        profile["chat"][task] = timed_chat(
                            api, model, prompt, 3072, state["pid"], folder / f"omlx-{mode}-{task}.telemetry.json",
                            save, thinking=True,
                        )
                        record()
            except Exception as error:
                profile["error"] = str(error)
                print(error, flush=True)
            finally:
                record()
    finally:
        control("stop.sh")
        control("start.sh", "--no-browser")
        state = read(STATE)
        api = api_factory(f"http://127.0.0.1:{state['port']}/v1", direct=True)
        result["validation"] = {**state, "response": verify_smoke(api, model)}
        record()
    if any("error" in profile for profile in result["profiles"].values()):
        raise SystemExit("An oMLX benchmark workload failed. See benchmark_results.json.")
