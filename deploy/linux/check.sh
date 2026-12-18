#!/usr/bin/env bash
# Check a Writing Lab installation from the server itself.
#   bash deploy/linux/check.sh lab.example.org
# CHECK_INSECURE=1 accepts a self-signed certificate (local tests only).
set -uo pipefail
DOMAIN="${1:?Give the site host name}"
URL="https://$DOMAIN"
CURL=(curl -sS --max-time 20)
[ "${CHECK_INSECURE:-0}" = 1 ] && CURL+=(-k)
failed=0
pass() { printf 'ok    %s\n' "$*"; }
fail() { printf 'FAIL  %s\n' "$*"; failed=1; }
status() { "${CURL[@]}" -o /dev/null -w '%{http_code}' "$@"; }

headers="$("${CURL[@]}" -D - -o /dev/null "$URL/")"
grep -q '^HTTP/[0-9.]* 200' <<<"$headers" && pass "HTTPS page loads" || fail "HTTPS page did not load"
grep -qi '^strict-transport-security:' <<<"$headers" && pass "HSTS header" || fail "HSTS header missing"
grep -qi "^content-security-policy: default-src 'self'" <<<"$headers" && pass "Content-Security-Policy header" || fail "CSP header missing"

code="$(status "http://$DOMAIN/")"
[[ "$code" = 301 || "$code" = 308 ]] && pass "HTTP redirects to HTTPS ($code)" || fail "HTTP answered $code instead of redirecting"

# Connect through the server's own network address, so Caddy sees a non-local visitor,
# and forge a local address: owner setup must still be refused.
ip="$(hostname -I | awk '{print $1}')"
code="$(status --connect-to "$DOMAIN:443:$ip:443" -X POST -H "Origin: $URL" -H 'Content-Type: application/json' \
  -H 'X-Forwarded-For: 127.0.0.1' -H 'X-Real-IP: 127.0.0.1' -H 'Forwarded: for=127.0.0.1' \
  -d '{"name":"remote-check","password":"'"$(head -c 18 /dev/urandom | base64)"'"}' "$URL/api/setup")"
[ "$code" = 403 ] && pass "Owner setup refused for outside visitors, even with a forged address" || fail "Owner setup answered $code (expected 403)"

code="$(status -X POST -H 'Origin: https://evil.example' -H 'Content-Type: application/json' -d '{}' "$URL/api/login")"
[ "$code" = 403 ] && pass "Cross-site requests refused" || fail "Cross-site login answered $code (expected 403)"

printf 'sample text for the upload check\n' > /tmp/wl-check.txt
code="$(status -X POST -H "Origin: $URL" -F file=@/tmp/wl-check.txt "$URL/api/documents")"
rm -f /tmp/wl-check.txt
[ "$code" = 401 ] && pass "Uploads reach the app with a length (sign-in required)" || fail "Upload answered $code (expected 401; 411 means the proxy changed the body)"

listen="$(ss -ltnH 2>/dev/null | awk '{print $4}')"
if grep -Eq '(^|[^0-9.])(0\.0\.0\.0|\*|\[::\]):(8765|8081|8082)$' <<<"$listen"; then fail "App, model or grammar port listens on all interfaces"
else pass "App, model and grammar checker listen on 127.0.0.1 only"; fi

for _ in $(seq 30); do curl -fsS -o /dev/null http://127.0.0.1:8082/v2/languages 2>/dev/null && break; sleep 2; done
reply="$(curl -sS --max-time 30 -d language=en-GB --data-urlencode 'text=This are a test.' http://127.0.0.1:8082/v2/check 2>/dev/null)"
grep -q '"matches":\[{' <<<"$reply" && pass "Grammar checker answers on 127.0.0.1:8082" || fail "Grammar checker did not answer on 127.0.0.1:8082"

for unit in writinglab-model writinglab-grammar writinglab-web writinglab-worker; do
  systemctl is-active -q "$unit" && pass "$unit running" || fail "$unit not running"
  user="$(systemctl show -p User --value "$unit")"
  [ "$user" = writinglab ] && pass "$unit runs as writinglab" || fail "$unit runs as '$user'"
done
exit "$failed"
