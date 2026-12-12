# Qwen4 on RTX 3090 vs M1 Max with MLX

**12 December 2026 · EdgeAITurbo · Local inference on both machines**

The RTX 3090 generated **124.08 tokens/s** against **64.91 tokens/s** on the M1 Max in the 32K benchmark. The Mac completed the turbulence solver in **23 min 38 s** on its successful attempt. Windows completed its final two implementation stages in **11 min 34 s** across two sessions. Those coding times cover different work.

## Time to a working GUI

Qwen4 was asked to build a Python 3.14 simulation of decaying 2D turbulence with SciPy FFTs, a PySide6 GUI and an Inferno vorticity display. Both projects used a 512 × 512 default grid and exposed `uv run simulation`.

| Milestone | RTX 3090 · Windows 11 | M1 Max · macOS |
|---|---:|---:|
| First recorded solver request | 13:32:13 | 18:02:19 |
| Start of final implementation sequence | 15:06:01 | 18:36:37 |
| First recorded GUI smoke pass | 15:16:07 | 18:57:27 |
| Final implementation response | 15:17:35 | 19:00:15 |
| Final sequence to smoke pass | 10 min 06 s | 20 min 50 s |
| Final sequence to completion | 11 min 34 s | 23 min 38 s |
| First request to smoke pass, including gaps and retries | 1 h 43 min 54 s | 55 min 08 s |

Times are Stockholm local time (CET), rounded to the displayed second. The first Windows smoke pass preceded a shutdown fix. Two further checks passed before the final response. A separate Windows verification session at 16:41 is excluded from implementation time.

**Windows** started with a 32,768-token context. One request exceeded it at 33,619 tokens. Later sessions used a 65,536-token window. The final sequence reused earlier setup and split the work into a solver prompt at 15:06 and a GUI prompt at 15:11. The elapsed time includes the handoff.

**Mac** started the successful interactive run with an existing Python environment and no solver source files. Earlier attempts included external setup and debugging assistance. The final run used one prompt with no follow-up guidance. Qwen4 corrected an axis mismatch and investigated Qt color handling before the GUI passed.

## What changed on the Mac

| Attempt | Context | Response limit | Separate thinking budget | Result |
|---|---:|---:|---:|---|
| Initial CLI run | 32,768 | 4,096 | None configured | Hit response limit |
| Interactive retry | 65,536 | 16,384 | None configured | Hit response limit after 279.69 s with 97% context remaining |
| Successful interactive run | 65,536 | 16,384 | 4,096 | Completed in 23 min 38 s |

The response limit covers reasoning and visible output together. Capping reasoning at 4,096 leaves about 12,288 tokens for tool calls and answers per response. The successful session recorded **67,461 output tokens** across requests, including **29,265 reasoning tokens**. One successful retry supports this configuration, but cannot establish how reliably it will work.

## Model inference speed

| Setting | RTX 3090 | M1 Max |
|---|---|---|
| Runtime | llama.cpp b12977, CUDA | oMLX 0.8.5, MLX 0.32.5, Metal |
| Qwen4-35B-A3B variant | UD-IQ4-XS | oQ8e-mtp |
| Benchmark profile | Windows default | Lightning MTP on |

| Input tokens | First token, RTX | First token, Mac | Decode tok/s, RTX | Decode tok/s, Mac | RTX decode speedup |
|---:|---:|---:|---:|---:|---:|
| 1,024 | 1.13 s | 2.34 s | 112.89 | 24.74 | 4.56× |
| 4,096 | 1.48 s | 6.13 s | 140.24 | 36.91 | 3.80× |
| 8,192 | 2.94 s | 10.16 s | 135.14 | 45.80 | 2.95× |
| 16,384 | 5.94 s | 20.98 s | 127.24 | 47.18 | 2.70× |
| 32,640 | 12.55 s | 40.51 s | 124.08 | 64.91 | 1.91× |

These are separate [repository benchmarks](benchmark_results.md) with one sample per input size and up to 128 generated tokens. The first sample can include warm-up. At 32,640 input tokens, prompt processing reached 2,605.32 tok/s on Windows and 806.01 tok/s on macOS. Quantization, runtimes and workloads differ, so the ratios describe the tested configurations. They cannot predict time to complete a coding task.

## What the generated applications demonstrated

- **Windows** completed 200 steps at N = 512 in 5.3 s, averaging 26.5 ms/step or 37.7 steps/s. Energy fell from 0.0051 to 0.0048 and enstrophy from 0.5000 to 0.4667. The offscreen GUI reported `smoke ok: steps=2`.
- **Mac** rendered a 512 × 512 pixmap with 256 chromatic samples, paused at frame 22 and reinitialized at N = 256. The foreground launch reached the eight-second test timeout (exit 124). The pause check provides no comparable sustained step rate.

Both passed smoke checks. Neither record establishes sustained 60 Hz display updates or validates numerical accuracy. A fair solver speed comparison would run the same code, initial field, FFT worker count and timed step count on both machines, with rendering measured separately.

## Evidence

The timings come from local Codex session records under `~/.codex/sessions/2026/12/12/` on each machine. Session ID prefixes identify the records without copying private transcripts into this repository.

| Record | Session prefixes |
|---|---|
| Windows setup and retries | `01a26a3b`, `01a26a4e`, `01a26a5e` |
| Windows solver, GUI and later verification | `01a26a93`, `01a26a98`, `01a26aea` |
| Mac initial run, interrupted run and interactive retry | `01a26b34-9b75`, `01a26b40`, `01a26b4a` |
| Mac successful run | `01a26b53-cefe` |

The Mac response limits are recorded in [the model configuration](config/omlx-model.json) and the local oMLX server log. Application results come from the original test outputs. No tests were rerun for this report.
