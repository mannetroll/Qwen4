# Local Qwen4-35B-A3B

## macOS on Apple Silicon

Run from the checkout with `uv` installed. The first launch installs oMLX in `.venv-omlx` with native Python 3.13, downloads the pinned 57.8 GiB MLX model, and verifies all 13 safetensors shards. Later launches reuse the verified installation. Run `./setup.sh --verify` to recheck the model hashes. Interrupted downloads resume into the same model directory.

```bash
./start.sh
./status.sh
./stop.sh
```

The chat opens at [http://127.0.0.1:8000/admin/chat](http://127.0.0.1:8000/admin/chat). oMLX supplies the browser's local key automatically. OpenAI-compatible clients use `http://127.0.0.1:8000/v1` and model ID `Qwen4-35B-A3B-oQ8e-mtp` without a key. Pass `--no-browser` to suppress opening the chat.

```bash
curl -fsS http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "Qwen4-35B-A3B-oQ8e-mtp",
    "messages": [{"role": "user", "content": "Reply with a short greeting."}],
    "max_tokens": 64,
    "chat_template_kwargs": {"enable_thinking": false}
  }'
```

The serving profile uses oMLX 0.8.5, a 65,536-token window, a default response budget of 16,384 tokens including up to 4,096 thinking tokens, one concurrent request, FP16 activations, and Lightning MTP with runtime-selected depth. The 48 GiB memory guard leaves room for macOS. SSD N-gram Offload maps the model's 23 GB embedding table and reads only needed rows. oMLX keeps up to 512 MB of hot prefix cache and 8 GB of SSD cache. The pinned model's tokenizer requires per-model trust for its bundled Python code. Setup verifies the tokenizer files before launch. [oMLX release](https://github.com/jundot/omlx/releases/tag/v0.8.5) · [Pinned model](https://huggingface.co/mlx-community/Qwen4-35B-A3B-oQ8e-mtp/tree/a6ecad024f2202ba0f0969d5f98d2e4498494619)

Edit `config/omlx-server.json` or `config/omlx-model.json` while the server is stopped. Runtime logs are in `logs/omlx-server.log`. Use `./start.sh --mtp off` to start with standard decoding.

Run `./codex-qwen4.sh` to open an interactive Codex CLI session using this model. To work in another repository, run the launcher by absolute path from that repository. It starts oMLX if needed, reads the active context window, and forwards extra arguments to Codex. The local session uses a compact model prompt and disables app connectors and Codex web search to leave room for project context.

The validation host was a MacBook Pro M1 Max with 10 CPU cores, 32 GPU cores, 64 GiB of unified memory, and macOS 27.2.1 (26B131). It had 155 GiB of free disk space before setup. The project used uv 0.12.13, CPython 3.13.11, MLX 0.32.5 and mlx-lm 0.32.3.dev8+g0d4d3d04f. The system had Homebrew 7.0.21 and Python 3.15.2 on PATH.

```bash
.venv-omlx/bin/python benchmark.py
```

The benchmark restarts oMLX for the MTP on/off comparison, runs 1K through 32K with prefix reuse disabled, and restores the default serving profile. The 32K workload reserves 128 tokens for the answer. Use `--quick` for 1K and 4K. Full responses, timings and telemetry are summarized in `benchmark_results.json` and `benchmark_results.md`.

## Windows on FRACTAL

The Windows launcher serves the Unsloth text GGUF through llama.cpp. Open the built-in chat at http://127.0.0.1:8000. OpenAI-compatible clients use `http://127.0.0.1:8000/v1` and model ID `qwen4-35b-a3b-ud-iq4-xs`. The chat completions endpoint supports streaming.

## Start and stop

Run from PowerShell 7 in this directory.

```powershell
.\setup.ps1
.\start.ps1
.\status.ps1
.\status.ps1 -Watch
.\stop.ps1
```

Setup pins the model commit and runtime artifacts in `config/install.json`. Partial downloads resume with curl. Each new artifact must match the pinned byte count and SHA-256 before setup accepts it. Run `.\setup.ps1 -Verify` to rehash installed downloads. Setup creates a local uv environment using Python 3.13 for the benchmark and does not require the CUDA toolkit. The archive cache makes subsequent setup runs independent of downloads.

Change `config/server.json` while the server is stopped. Alternatively, pass `-Config` with a copy of the JSON file. `-NoBrowser` suppresses opening the default browser. Logs and managed process state are in `logs/`.

To launch Codex against the local model, run `& 'C:\Dev\Qwen4\codex-qwen4.ps1'` from your project folder. The launcher prefers the native Windows MXC sandbox and defaults uv to a writable `.uv-cache` in the project for that session. It reads the active context size from llama.cpp, starts compaction at an estimated 24,000 tokens or earlier for a smaller window, and caps each tool result stored in history at 4,096 tokens. Use `/status` for the session's configured model and provider.

```powershell
$body = @{
    model = 'qwen4-35b-a3b-ud-iq4-xs'
    messages = @(@{role = 'user'; content = 'Reply with a short greeting.'})
    max_tokens = 256
} | ConvertTo-Json -Depth 6

Invoke-RestMethod 'http://127.0.0.1:8000/v1/chat/completions' -Method Post -ContentType 'application/json' -Body $body
```

## FRACTAL hardware and runtime

| Component | Detected |
|---|---|
| OS | Windows 11 Pro 26H2, build 26300.9974 |
| CPU | Ryzen 7 7800X3D, 8 cores and 16 logical processors |
| RAM | 64 GiB installed, 63.16 GiB visible to Windows |
| SSD | Kingston SNV3S4000G NVMe, 4 TB physical |
| Project volume | C:, 617.36 GiB free before installation |
| GPU | RTX 3090, 24 GiB dedicated VRAM, SM 8.6, WDDM |
| Initial GPU memory | 681 MiB in use and 23,642 MiB free via nvidia-smi |
| Driver | NVIDIA 616.92, reports CUDA 13.4 support |
| Runtime | llama.cpp v1.1.1 companion Windows build b12977, commit 1579b0254, bundled CUDA 12.4 |
| Python | uv-managed CPython 3.13.16 in the project environment |
| Development tools | uv 0.12.23, Git 2.55.0.windows.5, VS Build Tools 2022 17.14.37827.9 and bundled CMake 3.31.6-msvc6 |
| CUDA toolkit | No nvcc found on PATH or toolkit under the standard installation directory |

The stable release links to a numbered build via its `nightly-tag.txt` artifact. The executable identifies itself as `1.1.1-dev` and uses the bundled CUDA 12.4 DLLs. [Stable release](https://github.com/ggml-org/llama.cpp/releases/tag/v1.1.1) · [Windows build](https://github.com/ggml-org/llama.cpp/releases/tag/b12977) · [Pinned server documentation](https://github.com/ggml-org/llama.cpp/blob/b12977/tools/server/README.md)

## Quantization and placement

Qwen4 uses a 35B parameter language model with roughly 3B active per token, a separate 20B n-gram embedding, and an MTP layer. The GGUF reports about 56B parameters across those components. The configuration sends the transformer and MoE experts to CUDA, with `per_layer_token_embd` lazily mapped on the host. Windows can cache accessed engram pages in RAM and reclaim them under memory pressure. The default has one slot, a 65,536-token window, Flash Attention, Q8_0 K/V, bundled MTP at depth 1, batch 1,024, microbatch 256, and eight CPU workers. CUDA graphs use the build defaults. [Qwen model card](https://huggingface.co/Qwen/Qwen4-35B-A3B) · [Unsloth tuning and engram guide](https://unsloth.ai/docs/models/qwen4)

The table uses pinned repository byte lengths. The core sizes estimate the weight budget before CUDA workspaces, KV, host embeddings, and alignment. The engram column shows host-mappable file size. Resident host RAM depends on accessed pages and any expert offload. For the untested candidates, exact CUDA and CPU allocations require a launch. At equal model and context settings, the cache requirement primarily follows context, data types, and MTP configuration. [Unsloth files](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/3260a77d6f04ad2a5b227b1915b6a1d148140fad) · [ggml-org files](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/tree/a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11)

| Variant | Download GB | Core GiB before overhead | Mapped engram GB | Expected quality and placement |
|---|---:|---:|---:|---|
| Unsloth UD-IQ4_XS | 32.04 | 19.11 | 11.52 | Selected. Strong 4-bit variant with room for all experts and runtime buffers |
| Unsloth UD-IQ4_NL | 33.10 | 20.10 | 11.52 | Alternative 4-bit mix with narrower VRAM margin |
| Unsloth UD-Q4_K_M | 35.18 | 22.04 | 11.52 | Mixed 4-bit. Tight once cache, workspaces, and display headroom are included |
| Unsloth UD-Q4_K_XL | 36.24 | 23.02 | 11.52 | Higher-fidelity mixed 4-bit. Likely needs a tighter context/workspace or some expert offload |
| Unsloth UD-Q5_K_M | 42.38 | 25.16 | 15.36 | Higher weight and engram precision; needs expert offload |
| Unsloth UD-Q5_K_XL | 43.20 | 25.93 | 15.36 | Higher-fidelity 5-bit mix; needs expert offload |
| Unsloth UD-Q6_K | 50.95 | 27.18 | 21.76 | 6-bit class, more host memory and expert offload |
| Unsloth UD-Q6_K_XL | 52.21 | 28.36 | 21.76 | Higher-fidelity 6-bit mix; more host memory and expert offload |
| Unsloth Q8_0 | 59.99 | 35.61 | 21.76 | High precision; substantial expert offload |
| Unsloth UD-Q8_K_XL | 62.29 | 37.75 | 21.76 | Highest-fidelity listed Unsloth mix; substantial expert offload |
| ggml-org Q4_K_M | 32.90 | 19.91 | 11.52 | Official alternative. Uses ggml-org's own tensor mix and MTP options |
| ggml-org Q8_0 | 49.00 | 34.91 | 11.52 | Official higher-precision alternative. Uses ggml-org's own tensor mix and MTP options |

All listed formats can use CUDA on the compatible runtime. Unsloth includes an MTP head in the main GGUF and also publishes updated optional drafts based on Qwen's December 7 weights. The bundled head was selected for its smaller VRAM footprint and to keep the benchmark focused on one download. The ggml-org repo publishes separate MTP files in Q4_0, Q8_0, and BF16. The pinned ggml-org listing did not include Q6_K. Unsloth measured 95.2% aggregate task accuracy for UD-IQ4_XS in its suite. The larger 4-bit mixes score better on mean KLD, with limited or no gains in that task aggregate. That supports the choice to spend the VRAM margin on context and decoding. [Unsloth quality tests](https://unsloth.ai/docs/models/qwen4#quantization-benchmarks) · [Qwen MTP update](https://huggingface.co/Qwen/Qwen4-35B-A3B/commit/e45bb9529f2e6c3f4c2c91984926a3e1619f296d)

At 32K with the selected GGUF, the loader reported 19,221.94 MiB of CUDA model buffers, 333.44 MiB of host-mapped token embeddings, and 10,986.57 MiB of lazy engram mapping. Target KV used 425 MiB on CUDA and the draft used 80 MiB. Recurrent state used 66.45 MiB. Windows WDDM process shared memory includes host allocations used by the GPU driver, so a small baseline is expected. Sustained growth paired with exhausted dedicated memory would indicate pressure. The benchmark records both counters.

## LAN access

Keep llama-server on loopback. If FRACTAL already has a trusted SSH server reachable from the LAN, add this optional profile on the client in `~/.ssh/config`. Replace the host and account with your LAN hostname and SSH account, and use SSH key authentication.

```sshconfig
Host fractal-qwen
    HostName FRACTAL
    User your-windows-account
    LocalForward 127.0.0.1:8000 127.0.0.1:8000
    ExitOnForwardFailure yes
```

Run `ssh -N fractal-qwen` on the client and open its local port 8000. For a second layer of authentication, set `api_key_file` to a project-relative private key-list file. The SSH tunnel uses the existing LAN SSH policy. Setup does not configure SSH or the firewall.

## Benchmarks

```powershell
.\benchmark.ps1
.\benchmark.ps1 -Quick
```

The benchmark temporarily restarts the server through its profile matrix and restores the default server when done. Sustained context sweeps reserve 128 tokens for generation. The 32K and 64K sweep rows use 32,640 and 65,408 input tokens, respectively. A separate set of OpenAI chat requests uses the preserved fixtures and a 96-token cap. The three short chat questions use a 3,072-token cap. The matched Windows results are in the report alongside the synthetic runs. Native llama-bench runs use synthetic token IDs. Raw JSON, prompts, and timestamped telemetry are in `benchmarks/`. The summaries are `benchmark_results.md` and `benchmark_results.json`.

### Replaying Windows chat workloads on another server

Copy the `prompt-*.txt` fixtures that fit the target server's context window into a fixture directory. Use the model ID exposed by `/v1/models` and set `OPENAI_API_KEY` when the endpoint requires it.

```bash
uv run --with-requirements requirements.txt benchmark.py \
  --portable-url http://127.0.0.1:8000/v1 \
  --model Qwen4-35B-A3B-oQ8e-mtp --fixtures ./fixtures \
  --mode 'oMLX version, Lightning MTP on' --output m1-max-mtp.json
```

The portable client sends the same three chat questions and preserved context fixtures. Check actual input/output token counts and record runtime, MTP depth, cache state, and peak memory. A published 64 GiB M1 Max run used oMLX 0.8.6rc1, a Python workload, FP16 activations, and Lightning MTP. Its 32K row reported 812.1 prompt tok/s, 70.9 generated tok/s, and 40.35 s TTFT. This is an external reference with a different prompt and quantization. [Published oMLX benchmark](https://omlx.ai/benchmarks/performance/bst8t3du)

