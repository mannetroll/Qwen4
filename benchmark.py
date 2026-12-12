import argparse
import ctypes
import datetime as dt
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener, urlopen

import psutil

ROOT = Path(__file__).resolve().parent
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PROMPTS = {
    "reasoning": "A librarian has only a 7-minute and an 11-minute hourglass. Explain how to measure exactly 15 minutes starting with both hourglasses full.",
    "python": "Write Python 3 code for merge_intervals(intervals), merging overlapping or touching closed intervals. Support empty input without mutating the caller's data. Include two assertions.",
    "math": "Find the smallest positive integer n such that n mod 7 = 3, n mod 9 = 4, and n mod 11 = 8. Show the derivation.",
}


def read_json(path):
    return Path(path).read_text(encoding="utf-8-sig")


def save(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def gpu_process_mib(pid):
    """Read WDDM process counters. Return an empty mapping when unavailable."""
    if os.name != "nt":
        return {}
    pdh = ctypes.windll.pdh
    probe = r"\GPU Process Memory(*)\Shared Usage"
    size = ctypes.c_uint32()
    pdh.PdhExpandWildCardPathW(None, probe, None, ctypes.byref(size), 0)
    if not size.value:
        return {}
    paths = ctypes.create_unicode_buffer(size.value)
    if pdh.PdhExpandWildCardPathW(None, probe, paths, ctypes.byref(size), 0):
        return {}
    matches = [p for p in paths[:].split("\0") if f"(pid_{pid}_" in p.lower()]
    if not matches:
        return {}

    class CounterValue(ctypes.Structure):
        _fields_ = [("status", ctypes.c_uint32), ("value", ctypes.c_int64)]

    query = ctypes.c_void_p()
    if pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)):
        return {}
    counters = []
    try:
        for path in matches:
            for label in ("Shared", "Dedicated"):
                handle = ctypes.c_void_p()
                counter_path = path.rsplit("\\", 1)[0] + f"\\{label} Usage"
                if not pdh.PdhAddEnglishCounterW(query, counter_path, 0, ctypes.byref(handle)):
                    counters.append((label, handle))
        if pdh.PdhCollectQueryData(query):
            return {}
        result = {}
        for label, handle in counters:
            value = CounterValue()
            if not pdh.PdhGetFormattedCounterValue(handle, 0x400, None, ctypes.byref(value)) and value.status <= 1:
                key = f"process_{label.lower()}_gpu_mib"
                result[key] = result.get(key, 0) + value.value / 2**20
        return result
    finally:
        pdh.PdhCloseQuery(query)


class Telemetry:
    def __init__(self, pid):
        self.pid = pid
        self.samples = []
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        psutil.cpu_percent()
        while not self.done.is_set():
            row = {
                "utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "cpu_pct": psutil.cpu_percent(),
                "system_ram_used_mib": (psutil.virtual_memory().total - psutil.virtual_memory().available) / 2**20,
            }
            try:
                row["process_rss_mib"] = psutil.Process(self.pid).memory_info().rss / 2**20
            except psutil.Error:
                pass
            try:
                values = subprocess.check_output([
                    "nvidia-smi", "--id=0",
                    "--query-gpu=memory.used,memory.free,utilization.gpu,temperature.gpu,power.draw",
                    "--format=csv,noheader,nounits",
                ], text=True, timeout=4, creationflags=CREATE_NO_WINDOW).strip().split(",")
                for key, value in zip(
                    ("dedicated_gpu_mib", "free_gpu_mib", "gpu_util_pct", "gpu_temp_c", "gpu_power_w"), values
                ):
                    try:
                        row[key] = float(value)
                    except ValueError:
                        pass
                row.update(gpu_process_mib(self.pid))
            except (OSError, subprocess.SubprocessError):
                pass
            self.samples.append(row)
            self.done.wait(0.35)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.done.set()
        self.thread.join()

    def summary(self):
        groups = {}
        for row in self.samples:
            for key, value in row.items():
                if isinstance(value, (int, float)):
                    groups.setdefault(key, []).append(value)
        return {
            key: {"min": round(min(v), 2), "max": round(max(v), 2), "mean": round(statistics.mean(v), 2)}
            for key, v in groups.items()
        }


class API:
    def __init__(self, url, key=None, *, direct=False):
        self.url = url.rstrip("/").removesuffix("/v1")
        self.open = build_opener(ProxyHandler({})).open if direct else urlopen
        self.headers = {"Content-Type": "application/json"}
        if key:
            self.headers["Authorization"] = "Bearer " + key

    def request(self, route, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        return self.open(Request(self.url + route, data=body, headers=self.headers), timeout=600)

    def json(self, route, payload=None):
        with self.request(route, payload) as response:
            return json.load(response)

    def stream(self, route, payload):
        started = time.perf_counter()
        first = None
        timings = {}
        usage = {}
        output = []
        reasoning = []
        events = 0
        finish_reason = None
        with self.request(route, payload) as response:
            for line in response:
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                event = json.loads(data)
                if event.get("error"):
                    raise RuntimeError(event["error"])
                choice = (event.get("choices") or [{}])[0]
                finish_reason = choice.get("finish_reason") or finish_reason
                delta = choice.get("delta", {})
                content = delta.get("content") or event.get("content")
                thought = delta.get("reasoning_content") or delta.get("reasoning")
                if content or thought or event.get("tokens"):
                    if first is None:
                        first = time.perf_counter()
                    events += 1
                if isinstance(content, str):
                    output.append(content)
                if isinstance(thought, str):
                    reasoning.append(thought)
                timings.update(event.get("timings") or {})
                usage.update(event.get("usage") or {})
        if first is None:
            raise RuntimeError(f"No generated token events from {route}")
        elapsed = time.perf_counter() - started
        ttft = first - started
        count = usage.get("completion_tokens") or timings.get("predicted_n")
        return {
            "ttft_s": ttft, "elapsed_s": elapsed,
            "client_decode_tps": (count - 1) / (elapsed - ttft) if count and elapsed > ttft else None,
            "token_events": events, "finish_reason": finish_reason, "timings": timings, "usage": usage,
            "output": "".join(output), "reasoning": "".join(reasoning),
        }


def powershell(script, *args):
    subprocess.run(
        [os.environ.get("QWEN_BENCH_PWSH", "pwsh.exe"), "-NoProfile", "-File", str(ROOT / script), *map(str, args)],
        cwd=ROOT, check=True,
    )


def current_state():
    return json.loads(read_json(ROOT / "logs/server-state.json"))


def profiles(default, quick):
    if quick:
        return {"default": (default, [1024, 4096])}
    return {
        "default": (default, [1024, 4096, 8192, 16384, 32768]),
        "mtp_off": (dict(default, mtp_depth=0), [4096]),
        "mtp_depth_2": (dict(default, mtp_depth=2), [4096, 16384]),
        "f16_flash_on": (dict(default, cache_k="f16", cache_v="f16"), [4096]),
        "f16_flash_off": (dict(default, cache_k="f16", cache_v="f16", flash_attention="off", mtp_depth=0), [4096]),
        "f16_flash_on_ar": (dict(default, cache_k="f16", cache_v="f16", mtp_depth=0), [4096]),
        "hybrid": (dict(default, cpu_expert_layers=4), [4096]),
        "64k": (dict(default, context=max(default["context"], 65536), cache_k="q8_0", cache_v="q8_0"), [65536]),
    }


def make_fixture(api, folder, context, prompt_count):
    path = folder / f"prompt-{context}.txt"
    suffix = "\n\nWhat is the reference code for the Aurora relay? Give the code first, then summarize the field journal in five sentences."
    prefix = "Field journal. The reference code for the Aurora relay is MAPLE-4726.\n"
    body = "".join(
        f"Station {n:05}: wind {n % 83} km/h; shipment {n * 17 % 7919:04}; crew logged battery, tide, and antenna readings.\n"
        for n in range(5000)
    )
    def tokenize(text):
        return api.json("/tokenize", {"content": text, "add_special": False})["tokens"]

    head = tokenize(prefix)
    tail = tokenize(suffix)
    filler = tokenize(body[:min(len(body), (prompt_count + 2048) * 7)])
    tokens = head + filler[:prompt_count - len(head) - len(tail)] + tail
    text = api.json("/detokenize", {"tokens": tokens})["content"]
    path.write_text(text, encoding="utf-8")
    return tokens


def chat(api, alias, prompt, max_tokens, llama=False):
    payload = {
        "model": alias, "messages": [{"role": "user", "content": prompt}], "stream": True,
        "max_tokens": max_tokens, "temperature": 0, "stream_options": {"include_usage": True},
    }
    if llama:
        payload.update(cache_prompt=False, timings_per_token=True)
    return api.stream("/v1/chat/completions", payload)


def native_bench(folder, runtime, model, config, quick):
    stderr = folder / "llama-bench.stderr.log"
    command = [
        str(runtime / "llama-bench.exe"), "-m", str(model), "-o", "json", "-r", "1",
        "-p", "1024,4096" if quick else "1024,4096,8192,16384,32768,65536",
        "-n", "128", "-b", str(config["batch"]), "-ub", str(config["ubatch"]),
        "-t", str(config["threads"]), "-ngl", str(config["gpu_layers"]), "-dev", "CUDA0",
        "-fa", config["flash_attention"], "-lm", "mmap", "-lzm", "on", "-ot", "per_layer_token_embd=CPU",
        "-ctk", config["cache_k"], "-ctv", config["cache_v"], "--progress",
    ]
    with stderr.open("w", encoding="utf-8") as err:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=err, text=True, creationflags=CREATE_NO_WINDOW) as process:
            with Telemetry(process.pid) as telemetry:
                try:
                    raw, _ = process.communicate(timeout=900)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                    raise
    (folder / "llama-bench.json").write_text(raw, encoding="utf-8")
    if process.returncode:
        raise RuntimeError(f"llama-bench exited {process.returncode}. See {stderr}")
    save(folder / "llama-bench.telemetry.json", telemetry.samples)
    return {"runs": json.loads(raw), "telemetry": telemetry.summary(), "command": command}


def local_benchmark(folder, quick):
    config_path = ROOT / "config/server.json"
    default = json.loads(read_json(config_path))
    install = json.loads(read_json(ROOT / "config/install.json"))
    runtime = ROOT / install["runtime_dir"]
    model = ROOT / "models" / install["model_files"][0]["file"]
    key = None
    if default["api_key_file"]:
        key = next(x.strip() for x in (ROOT / default["api_key_file"]).read_text().splitlines() if x.strip() and not x.startswith("#"))
    data = {
        "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "host": os.environ.get("COMPUTERNAME"),
        "runtime": install["runtime"], "model": install["model_files"][0]["file"],
        "profiles": {}, "run_dir": str(folder.relative_to(ROOT)),
    }
    previous_report = ROOT / "benchmark_results.json"
    if previous_report.exists():
        macos = json.loads(read_json(previous_report)).get("macos")
        if macos:
            data["macos"] = macos
    powershell("stop.ps1")
    try:
        for name, (settings, contexts) in profiles(default, quick).items():
            print(f"Benchmarking {name}", flush=True)
            profile = {"config": settings, "rows": []}
            data["profiles"][name] = profile
            path = folder / f"{name}.json"
            save(path, settings)
            try:
                powershell("start.ps1", "-Config", path, "-NoBrowser")
                state = current_state()
                profile["load_seconds"] = state["load_seconds"]
                profile["server_log"] = state["log_prefix"] + ".err.log"
                api = API(state["url"], key)
                n_predict = 128
                for context in contexts:
                    print(f"  {context:,} context workload", flush=True)
                    prompt_count = min(context, settings["context"] - n_predict)
                    tokens = make_fixture(api, folder, context, prompt_count) if name in ("default", "64k") else api.json(
                        "/tokenize", {"content": (folder / f"prompt-{context}.txt").read_text(encoding="utf-8"), "add_special": False}
                    )["tokens"]
                    with Telemetry(state["pid"]) as telemetry:
                        row = api.stream("/completion", {
                            "prompt": tokens, "n_predict": n_predict, "temperature": 0, "seed": 42,
                            "stream": True, "cache_prompt": False, "ignore_eos": True, "timings_per_token": True,
                        })
                    row.update(workload=context, requested_prompt_tokens=len(tokens), telemetry=telemetry.summary())
                    profile["rows"].append(row)
                    save(folder / f"{name}-{context}.telemetry.json", telemetry.samples)
                    save(ROOT / "benchmark_results.json", data)
                if name == "default":
                    profile["chat"] = {
                        task: chat(api, settings["alias"], prompt, 3072, llama=True) for task, prompt in PROMPTS.items()
                    }
                    long = (folder / "prompt-16384.txt").read_text(encoding="utf-8") if not quick else (
                        folder / "prompt-4096.txt"
                    ).read_text(encoding="utf-8")
                    profile["chat"]["long_context"] = chat(api, settings["alias"], long, 2048, llama=True)
                if name in ("default", "64k"):
                    profile["matched_chat"] = {
                        f"prompt-{context}": chat(
                            api, settings["alias"],
                            (folder / f"prompt-{context}.txt").read_text(encoding="utf-8"),
                            96, llama=True,
                        )
                        for context in contexts
                    }
            except Exception as error:
                profile["error"] = str(error)
                print(error, flush=True)
            finally:
                powershell("stop.ps1")
                save(ROOT / "benchmark_results.json", data)

        print("Running llama-bench", flush=True)
        try:
            data["llama_bench"] = native_bench(folder, runtime, model, default, quick)
        except Exception as error:
            data["llama_bench_error"] = str(error)
    finally:
        save(ROOT / "benchmark_results.json", data)
        write_report(data)
        powershell("start.ps1", "-NoBrowser")
    if "error" in data["profiles"].get("default", {}) or "llama_bench_error" in data:
        raise SystemExit("The default API benchmark or llama-bench failed. See benchmark_results.json.")


def write_report(data):
    lines = ["# FRACTAL Qwen4-35B-A3B benchmarks", "",
             f"Started {data['started_utc']}. Runtime {data['runtime']}. Raw samples in `{data['run_dir']}`.", "",
             "The API requested up to 128 generated tokens per sweep request, with temperature 0 and a fresh prefill. "
             "TTFT is measured by the streaming client. Rates come from server timings. Telemetry maxima "
             "are sampled and GPU used/free comes from the adapter. Shared GPU usage is from WDDM process counters. "
             "Each row is one timed request. The first request after a server launch can include warm-up overhead.", "",
             "| Profile | Workload | Prompt tokens | TTFT s | Prompt tok/s | Decode tok/s | Draft accepted / total | Peak VRAM MiB | Peak shared MiB |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    def fmt(number):
        return f"{number:.2f}" if isinstance(number, (int, float)) else "—"

    for name, profile in data["profiles"].items():
        for row in profile["rows"]:
            t = row["timings"]
            gpu = row["telemetry"]
            drafts = t.get("draft_n")
            accepted = f"{t.get('draft_n_accepted', '—')} / {drafts}" if drafts else "—"
            lines.append(
                f"| {name} | {row['workload']:,} | {t.get('prompt_n', row['requested_prompt_tokens']):,} | "
                f"{fmt(row['ttft_s'])} | {fmt(t.get('prompt_per_second'))} | {fmt(t.get('predicted_per_second'))} | "
                f"{accepted} | {fmt(gpu.get('dedicated_gpu_mib', {}).get('max'))} | "
                f"{fmt(gpu.get('process_shared_gpu_mib', {}).get('max'))} |"
            )
    lines += ["", "## Peak telemetry by workload", "",
              "| Profile | Workload | GPU utilization % | GPU °C | GPU W | CPU % | System RAM MiB | Server RSS MiB | Free dedicated MiB (min) |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, profile in data["profiles"].items():
        for row in profile["rows"]:
            stat = row["telemetry"]
            values = [stat.get(key, {}).get("max") for key in
                      ("gpu_util_pct", "gpu_temp_c", "gpu_power_w", "cpu_pct", "system_ram_used_mib", "process_rss_mib")]
            values.append(stat.get("free_gpu_mib", {}).get("min"))
            lines.append(f"| {name} | {row['workload']:,} | " + " | ".join(map(fmt, values)) + " |")
    lines += ["", "## Launch and coverage", ""]
    for name, profile in data["profiles"].items():
        state = f"{profile['load_seconds']:.2f} s to HTTP health" if profile.get("load_seconds") is not None else "startup unavailable"
        lines.append(f"- **{name}** — {state}.")
        if profile.get("error"):
            lines.append(f"  Error — {profile['error']}")
    lines += ["", "## llama-bench", "",
              "Native synthetic tests use standard autoregressive decoding and one timed repetition.", "",
              "| Prompt tokens | Generated tokens | Tokens/s |", "|---:|---:|---:|"]
    for row in data.get("llama_bench", {}).get("runs", []):
        lines.append(f"| {row['n_prompt']} | {row['n_gen']} | {row['avg_ts']:.2f} |")
    if data.get("llama_bench_error"):
        lines += ["", data["llama_bench_error"]]
    lines += ["", "## OpenAI chat workloads", ""]
    for name, row in data["profiles"].get("default", {}).get("chat", {}).items():
        outcome = row.get("finish_reason") or "see JSON"
        lines.append(f"- **{name}** — TTFT {row['ttft_s']:.2f} s, finish reason `{outcome}`. Full response in the JSON report.")
    lines += ["", "| Matched chat fixture | Prompt tokens | Output tokens | TTFT s | Client decode tok/s |",
              "|---|---:|---:|---:|---:|"]
    for profile in data["profiles"].values():
        for name, row in profile.get("matched_chat", {}).items():
            lines.append(f"| {name} | {row['usage'].get('prompt_tokens', '—')} | "
                         f"{row['usage'].get('completion_tokens', '—')} | {fmt(row['ttft_s'])} | "
                         f"{fmt(row.get('client_decode_tps'))} |")
    report = "\n".join(lines) + "\n"
    if "macos" in data:
        from scripts.omlx_benchmark import write_report as write_macos_report
        report += "\n" + write_macos_report(data["macos"])
    (ROOT / "benchmark_results.md").write_text(report, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--macos", action="store_true", help="Run the local oMLX benchmark.")
    parser.add_argument("--portable-url", help="Run the same OpenAI chat workloads on another server.")
    parser.add_argument("--model")
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--mode", help="Record the remote runtime and decoding mode.")
    parser.add_argument("--output", type=Path, default=Path("portable_results.json"))
    args = parser.parse_args()
    if args.portable_url:
        if not (args.model and args.fixtures and args.mode):
            parser.error("--portable-url requires --model, --fixtures and --mode")
        api = API(args.portable_url, os.environ.get("OPENAI_API_KEY"))
        result = {"mode": args.mode, "model": args.model, "chat": {}}
        for task, prompt in PROMPTS.items():
            result["chat"][task] = chat(api, args.model, prompt, 3072)
        for file in sorted(args.fixtures.glob("prompt-*.txt")):
            result["chat"][file.stem] = chat(api, args.model, file.read_text(encoding="utf-8"), 96)
            save(args.output, result)
        save(args.output, result)
    elif args.macos or sys.platform == "darwin":
        from scripts.omlx_benchmark import run_benchmark
        folder = ROOT / "benchmarks" / dt.datetime.now().strftime("%Y%m%d-%H%M%S-omlx")
        folder.mkdir(parents=True)
        run_benchmark(folder, args.quick, API, PROMPTS, save)
    else:
        folder = ROOT / "benchmarks" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        folder.mkdir(parents=True)
        local_benchmark(folder, args.quick)


if __name__ == "__main__":
    main()
