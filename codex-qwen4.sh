#!/usr/bin/env bash
set -euo pipefail

if ! command -v codex >/dev/null 2>&1; then
    printf '%s\n' 'Codex CLI was not found on PATH.' >&2
    exit 1
fi

case "${1:-}" in
    -h|--help|-V|--version) exec codex "$@" ;;
esac

launcher_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
model="Qwen4-35B-A3B-oQ8e-mtp"

if ! status="$("$launcher_dir/status.sh")"; then
    "$launcher_dir/start.sh" --no-browser >&2
    status="$("$launcher_dir/status.sh")"
fi

provider_info="$(python3 - "$status" "$model" <<'PY'
import json
import sys
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

status = json.loads(sys.argv[1])
model_id = sys.argv[2]
base_url = f"http://127.0.0.1:{status['port']}/v1"
try:
    with build_opener(ProxyHandler({})).open(base_url + "/models", timeout=5) as response:
        models = json.load(response)["data"]
except (URLError, TimeoutError) as error:
    raise SystemExit(f"Could not read the local model list at {base_url}/models: {error}")

context = next((model.get("max_model_len") for model in models if model["id"] == model_id), None)
if type(context) is not int or context < 2:
    raise SystemExit(f"Could not read the context window for {model_id} from {base_url}/models.")
print(base_url, context)
PY
)"
read -r base_url context_window <<< "$provider_info"
catalog="$(python3 -c 'import json, sys; print(json.dumps(sys.argv[1], ensure_ascii=False))' \
    "$launcher_dir/config/codex-qwen4-models.json")"

compact_limit=$((context_window / 2))
if ((compact_limit > 24000)); then
    compact_limit=24000
fi

# Send the Responses API directly to the local server when a proxy is configured.
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}127.0.0.1,localhost"
export no_proxy="${no_proxy:+$no_proxy,}127.0.0.1,localhost"

printf 'Local model %s (%s-token context)\n' "$model" "$context_window" >&2
exec codex --model "$model" --disable apps \
    -c 'model_provider="qwen4_omlx"' \
    -c 'model_providers.qwen4_omlx.name="oMLX Qwen4"' \
    -c "model_providers.qwen4_omlx.base_url=\"$base_url\"" \
    -c 'model_providers.qwen4_omlx.wire_api="responses"' \
    -c 'model_providers.qwen4_omlx.supports_websockets=false' \
    -c 'model_providers.qwen4_omlx.requires_openai_auth=false' \
    -c "model_catalog_json=$catalog" \
    -c "model_context_window=$context_window" \
    -c "model_auto_compact_token_limit=$compact_limit" \
    -c 'tool_output_token_limit=4096' \
    -c 'web_search="disabled"' \
    "$@"
