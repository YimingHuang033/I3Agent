#!/usr/bin/env bash
# Verify the judge endpoint from inside the cluster allocation.
# Prints only HTTP status, model name and reply length - never the key.
set -uo pipefail

: "${JUDGE_BASE_URL:?}" "${JUDGE_MODEL:?}" "${JUDGE_API_KEY:?}"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

log "judge base=$JUDGE_BASE_URL model=$JUDGE_MODEL key=SET(${#JUDGE_API_KEY} chars)"

body=$(cat <<JSON
{"model":"$JUDGE_MODEL","messages":[{"role":"user","content":"Reply with the single word: OK"}],"max_tokens":16,"temperature":0}
JSON
)

code=$(curl -sS -m 90 -o /tmp/judge_resp.json -w '%{http_code}' \
    "$JUDGE_BASE_URL/chat/completions" \
    -H "Authorization: Bearer $JUDGE_API_KEY" \
    -H 'Content-Type: application/json' \
    --data-binary "$body") || code="curl_failed"

log "http_status=$code"
python3 - <<'PY'
import json
try:
    d = json.load(open("/tmp/judge_resp.json"))
except Exception as exc:
    print("resp_unparsable", exc)
    raise SystemExit
if "error" in d:
    print("error_code", str(d["error"])[:200])
else:
    msg = d["choices"][0]["message"]["content"]
    print("model", d.get("model"))
    print("usage", d.get("usage"))
    print("reply_len", len(msg), "reply_head", msg[:20].replace("\n", " "))
PY
log "judge smoke done"
