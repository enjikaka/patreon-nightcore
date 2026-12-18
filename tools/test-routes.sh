#!/usr/bin/env bash
# Exercise the running server. Patreon itself is not required for these checks.
set -euo pipefail
BASE="${BASE:-http://127.0.0.1:8000}"
ORIGIN="${ORIGIN:-http://localhost:3000}"
fail=0

check() {
  local name="$1" want="$2" got="$3"
  if [[ "$got" == "$want" ]]; then
    echo "ok  $name ($got)"
  else
    echo "FAIL $name (got $got, want $want)"
    fail=1
  fi
}

code() {
  curl -sS --max-time 20 -o /tmp/nc-body -D /tmp/nc-hdr -w '%{http_code}' "$@"
}

echo "-- welcome"
check "GET /" 200 "$(code -H "Origin: $ORIGIN" "$BASE/")"
grep -qi 'access-control-allow-credentials: true' /tmp/nc-hdr

echo "-- old GET login must not exchange a code"
check "GET /login" 405 "$(code -H "Origin: $ORIGIN" "$BASE/login?code=stolen&redirectUri=https://nightcore.app")"
grep -qi 'cache-control: no-store' /tmp/nc-hdr
grep -q 'Method not allowed' /tmp/nc-body

echo "-- state cookie"
rm -f /tmp/nc-cj
check "GET /oauth/state" 200 "$(code -c /tmp/nc-cj -H "Origin: $ORIGIN" "$BASE/oauth/state?kind=p")"
grep -qi 'cache-control: no-store' /tmp/nc-hdr
grep -qi 'set-cookie: nc_oauth_state=' /tmp/nc-hdr
grep -qi 'httponly' /tmp/nc-hdr
grep -qi 'samesite=none' /tmp/nc-hdr
python3 - << 'PY'
import json
body=open("/tmp/nc-body").read()
data=json.loads(body)
assert data["state"].startswith("p.") and len(data["state"])==34, data
open("/tmp/nc-state","w").write(data["state"])
print("ok  state format", data["state"])
PY

echo "-- bad kind"
check "kind=x" 400 "$(code -H "Origin: $ORIGIN" "$BASE/oauth/state?kind=x")"

echo "-- login without origin"
check "no origin" 403 "$(code -c /tmp/nc-cj -b /tmp/nc-cj -X POST "$BASE/login" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data 'code=abc&redirect_uri=https://nightcore.app&code_verifier=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa&state=p.0123456789abcdef0123456789abcdef')"

STATE="$(cat /tmp/nc-state)"
VERIFIER="$(python3 - << 'PY'
print("a"*43)
PY
)"

echo "-- evil redirect"
check "evil redirect" 400 "$(code -c /tmp/nc-cj -b /tmp/nc-cj -H "Origin: $ORIGIN" -X POST "$BASE/login" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data "code=abc&redirect_uri=https://evil.example/cb&code_verifier=${VERIFIER}&state=${STATE}")"
grep -qi 'cache-control: no-store' /tmp/nc-hdr

echo "-- state mismatch"
check "state mismatch" 400 "$(code -c /tmp/nc-cj -b /tmp/nc-cj -H "Origin: $ORIGIN" -X POST "$BASE/login" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data "code=abc&redirect_uri=https://nightcore.app&code_verifier=${VERIFIER}&state=p.0123456789abcdef0123456789abcdef")"

echo "-- short verifier does not call Patreon"
check "short verifier" 400 "$(code -c /tmp/nc-cj -b /tmp/nc-cj -H "Origin: $ORIGIN" -X POST "$BASE/login" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data "code=abc&redirect_uri=http://localhost:3000&code_verifier=short&state=${STATE}")"

echo "-- redirectUri alias is accepted far enough to pass the allowlist (still 400 on verifier)"
check "redirectUri alias" 400 "$(code -c /tmp/nc-cj -b /tmp/nc-cj -H "Origin: $ORIGIN" -X POST "$BASE/login" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data "code=abc&redirectUri=https://nightcore.app&code_verifier=short&state=${STATE}")"

echo "-- patron without mock is not 204"
# No bearer: Patreon is not entitled. 402 or 502 are both fail-closed.
got="$(code -H "Origin: $ORIGIN" -H 'Authorization: Bearer not-a-token' "$BASE/patron")"
if [[ "$got" == "204" ]]; then
  echo "FAIL patron without mock returned 204"
  fail=1
else
  echo "ok  patron without mock ($got)"
fi

if [[ "$fail" != 0 ]]; then
  exit 1
fi
echo "route checks passed"
