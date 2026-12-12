# FRACTAL Qwen4-35B-A3B benchmarks

Started 2026-12-12T11:47:08.580405+00:00. Runtime b12977. Raw samples in `benchmarks\20261212-124708`.

The API requested up to 128 generated tokens per sweep request, with temperature 0 and a fresh prefill. TTFT is measured by the streaming client. Rates come from server timings. Telemetry maxima are sampled and GPU used/free comes from the adapter. Shared GPU usage is from WDDM process counters. Each row is one timed request. The first request after a server launch can include warm-up overhead.

| Profile | Workload | Prompt tokens | TTFT s | Prompt tok/s | Decode tok/s | Draft accepted / total | Peak VRAM MiB | Peak shared MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| default | 1,024 | 1,024 | 1.13 | 924.97 | 112.89 | 46 / 80 | 20766.00 | 146.00 |
| default | 4,096 | 4,096 | 1.48 | 2788.15 | 140.24 | 59 / 68 | 20766.00 | 146.00 |
| default | 8,192 | 8,192 | 2.94 | 2799.15 | 135.14 | 58 / 68 | 20762.00 | 146.00 |
| default | 16,384 | 16,384 | 5.94 | 2765.00 | 127.24 | 56 / 70 | 20760.00 | 146.00 |
| default | 32,768 | 32,640 | 12.55 | 2605.32 | 124.08 | 59 / 68 | 20761.00 | 146.00 |
| mtp_off | 4,096 | 4,096 | 1.79 | 2303.15 | 114.80 | — | 19989.00 | 94.00 |
| mtp_depth_2 | 4,096 | 4,096 | 1.76 | 2336.06 | 142.80 | 72 / 108 | 20763.00 | 214.14 |
| mtp_depth_2 | 16,384 | 16,384 | 5.99 | 2740.89 | 142.18 | 72 / 109 | 20763.00 | 148.00 |
| f16_flash_on | 4,096 | 4,096 | 1.74 | 2360.39 | 138.09 | 56 / 71 | 21073.00 | 146.00 |
| f16_flash_off | 4,096 | 4,096 | 1.55 | 2642.34 | 110.69 | — | 20834.00 | 94.00 |
| f16_flash_on_ar | 4,096 | 4,096 | 1.65 | 2489.90 | 117.06 | — | 20312.00 | 94.00 |
| hybrid | 4,096 | 4,096 | 3.28 | 1254.41 | 115.87 | 61 / 66 | 19164.00 | 146.00 |
| 64k | 65,536 | 65,408 | 26.32 | 2488.42 | 106.75 | 57 / 69 | 21392.00 | 154.00 |

## Peak telemetry by workload

| Profile | Workload | GPU utilization % | GPU °C | GPU W | CPU % | System RAM MiB | Server RSS MiB | Free dedicated MiB (min) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| default | 1,024 | 100.00 | 60.00 | 298.26 | 42.80 | 31919.62 | 20479.42 | 3557.00 |
| default | 4,096 | 97.00 | 63.00 | 366.11 | 60.30 | 31973.94 | 20509.14 | 3557.00 |
| default | 8,192 | 98.00 | 65.00 | 368.16 | 58.30 | 31843.36 | 20524.35 | 3561.00 |
| default | 16,384 | 98.00 | 67.00 | 368.92 | 71.00 | 31872.76 | 20541.68 | 3563.00 |
| default | 32,768 | 99.00 | 70.00 | 369.19 | 68.40 | 32119.45 | 20560.21 | 3562.00 |
| mtp_off | 4,096 | 100.00 | 71.00 | 355.88 | 68.70 | 31003.82 | 19843.29 | 4334.00 |
| mtp_depth_2 | 4,096 | 99.00 | 70.00 | 345.23 | 61.50 | 30752.77 | 20502.24 | 3560.00 |
| mtp_depth_2 | 16,384 | 98.00 | 73.00 | 369.31 | 69.60 | 30822.45 | 20538.76 | 3560.00 |
| f16_flash_on | 4,096 | 98.00 | 71.00 | 359.31 | 60.90 | 30667.41 | 20490.05 | 3250.00 |
| f16_flash_off | 4,096 | 98.00 | 70.00 | 367.22 | 58.90 | 30002.06 | 19807.05 | 3489.00 |
| f16_flash_on_ar | 4,096 | 98.00 | 70.00 | 346.97 | 64.70 | 30041.05 | 19848.27 | 4011.00 |
| hybrid | 4,096 | 88.00 | 68.00 | 293.63 | 69.20 | 30302.44 | 20128.50 | 5159.00 |
| 64k | 65,536 | 99.00 | 76.00 | 369.03 | 63.50 | 30680.78 | 20559.65 | 2931.00 |

## Launch and coverage

- **default** — 10.86 s to HTTP health.
- **mtp_off** — 7.55 s to HTTP health.
- **mtp_depth_2** — 7.91 s to HTTP health.
- **f16_flash_on** — 7.95 s to HTTP health.
- **f16_flash_off** — 7.96 s to HTTP health.
- **f16_flash_on_ar** — 8.82 s to HTTP health.
- **hybrid** — 8.02 s to HTTP health.
- **64k** — 7.55 s to HTTP health.

## llama-bench

Native synthetic tests use standard autoregressive decoding and one timed repetition.

| Prompt tokens | Generated tokens | Tokens/s |
|---:|---:|---:|
| 1024 | 0 | 2617.02 |
| 4096 | 0 | 2400.81 |
| 8192 | 0 | 2480.18 |
| 16384 | 0 | 2469.82 |
| 32768 | 0 | 2557.68 |
| 65536 | 0 | 2698.23 |
| 0 | 128 | 119.93 |

## OpenAI chat workloads

- **reasoning** — TTFT 0.43 s, finish reason `length`. Full response in the JSON report.
- **python** — TTFT 0.17 s, finish reason `stop`. Full response in the JSON report.
- **math** — TTFT 0.14 s, finish reason `stop`. Full response in the JSON report.
- **long_context** — TTFT 6.36 s, finish reason `stop`. Full response in the JSON report.

| Matched chat fixture | Prompt tokens | Output tokens | TTFT s | Client decode tok/s |
|---|---:|---:|---:|---:|
| prompt-1024 | 1046 | 96 | 0.56 | 137.20 |
| prompt-4096 | 4118 | 96 | 1.62 | 142.57 |
| prompt-8192 | 8214 | 96 | 3.13 | 136.19 |
| prompt-16384 | 16406 | 96 | 6.37 | 130.76 |
| prompt-32768 | 32662 | 96 | 13.24 | 127.32 |
| prompt-65536 | 65430 | 96 | 27.24 | 108.78 |

## Apple M1 Max comparison

Use the portable chat mode with the same fixture directory on the 64 GB M1 Max and record the oMLX version, quantization, and decoding mode. Compare the OpenAI streaming tests using actual token counts and the same output limits. The native synthetic sweep and independent published oMLX results use different workloads.

## Observations

- At 4K, MTP depth 1 increased decode throughput from 114.80 to 140.24 tok/s. Depth 2 reached 142.80 tok/s at 4K and 142.18 tok/s at 16K. Depth 1 remains the serving default.
- In the matched 4K autoregressive F16 cache pair, enabling Flash Attention raised decode from 110.69 to 117.06 tok/s. The Q8_0 cache profile with MTP used 307 MiB less peak dedicated memory than the F16 cache profile with MTP.
- Moving the first four MoE layers' experts to the CPU reduced peak dedicated VRAM by 1,602 MiB. Prefill dropped from 2,788.15 to 1,254.41 tok/s and decode dropped from 140.24 to 115.87 tok/s on that workload.
- At 32K, the adapter retained at least 3,562 MiB free while the process held 146 MiB of shared GPU memory throughout the sampled request. The 64K profile retained at least 2,931 MiB free.
- The Python response produced a merge implementation and two assertions. The math response found and verified 283. The long-context response retrieved MAPLE-4726 from the first line. The hourglass response gave the correct sequence of flips and reached its output limit near the end of the explanation.
- The restored default server became healthy in 7.707 s. The web UI returned HTTP 200 and both OpenAI-compatible chat modes returned the requested word.
