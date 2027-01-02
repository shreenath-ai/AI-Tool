#!/usr/bin/env bash
# Install or update Submitoo on Ubuntu 24.04 or newer (Arm64 or x86-64), behind Caddy HTTPS.
#
#   sudo WRITINGLAB_DOMAIN=lab.example.org bash deploy/linux/install.sh
#
# Optional settings:
#   WRITINGLAB_REPO     git URL or bundle file to install from (default: the GitHub repository)
#   WRITINGLAB_BRANCH   branch to install (default: eval/pilot-fixtures)
#   WRITINGLAB_MODEL_THREADS  CPU threads for the model (default: all CPUs)
#   WRITINGLAB_SKIP_HTTPS=1   install everything except Caddy and the firewall rules (testing)
# Re-running it updates the code, dependencies and services and keeps all data.
set -euo pipefail

DOMAIN="${WRITINGLAB_DOMAIN:?Set WRITINGLAB_DOMAIN to the public host name of the site}"
REPO="${WRITINGLAB_REPO:-https://github.com/shreenath-ai/AI-Tool.git}"
BRANCH="${WRITINGLAB_BRANCH:-eval/pilot-fixtures}"
THREADS="${WRITINGLAB_MODEL_THREADS:-$(nproc)}"
APP=/opt/writinglab
DATA=/var/lib/writinglab
ETC=/etc/writinglab
LLAMA=/opt/llama.cpp
LLAMA_TAG=b13043
LLAMA_COMMIT=6606b17dd38199a6320ea788536ab14007ebe60c
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say() { printf '\n== %s\n' "$*"; }
[ "$(id -u)" = 0 ] || { echo "Run this as root (sudo)." >&2; exit 1; }
[[ "$DOMAIN" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || { echo "WRITINGLAB_DOMAIN must be a plain host name." >&2; exit 1; }
[[ "$THREADS" =~ ^[0-9]+$ ]] || { echo "WRITINGLAB_MODEL_THREADS must be a number." >&2; exit 1; }

say "System packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends git ca-certificates curl build-essential cmake openjdk-21-jre-headless
[ "${WRITINGLAB_SKIP_HTTPS:-0}" = 1 ] || apt-get install -y -q --no-install-recommends caddy

say "Python 3.13 or newer"
PY=""
for candidate in python3.14 python3.13 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 13))'; then
    PY="$(command -v "$candidate")"; break
  fi
done
if [ -z "$PY" ]; then
  apt-get install -y -q --no-install-recommends software-properties-common
  add-apt-repository -y ppa:deadsnakes/ppa
  apt-get update -q
  apt-get install -y -q --no-install-recommends python3.13 python3.13-venv
  PY="$(command -v python3.13)"
else
  apt-get install -y -q --no-install-recommends "$(basename "$PY")-venv"
fi
"$PY" --version

say "Service account and folders"
id writinglab >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin writinglab
install -d -o writinglab -g writinglab -m 0700 "$DATA"
install -d -o root -g writinglab -m 0750 "$ETC"

say "Application code ($BRANCH)"
if [ -d "$APP/.git" ]; then
  git -C "$APP" fetch -q --depth 1 "$REPO" "$BRANCH"
  git -C "$APP" checkout -q --force -B "$BRANCH" FETCH_HEAD
else
  git clone -q --depth 1 --branch "$BRANCH" "$REPO" "$APP"
fi
git -C "$APP" log -1 --format='%h %s'
chown -R root:root "$APP"
chmod -R go-w "$APP"

say "Python packages"
[ -x "$APP/.venv/bin/python" ] || "$PY" -m venv "$APP/.venv"
"$APP/.venv/bin/python" -m pip install -q --upgrade pip
"$APP/.venv/bin/python" -m pip install -q -r "$APP/requirements.txt"
"$APP/.venv/bin/python" -m compileall -q "$APP/writinglab"

say "llama.cpp $LLAMA_TAG"
if [ "$(git -C "$LLAMA" rev-parse HEAD 2>/dev/null || true)" != "$LLAMA_COMMIT" ] || [ ! -x "$LLAMA/build/bin/llama-server" ]; then
  rm -rf "$LLAMA"
  git clone -q --depth 1 --branch "$LLAMA_TAG" https://github.com/ggml-org/llama.cpp "$LLAMA"
  [ "$(git -C "$LLAMA" rev-parse HEAD)" = "$LLAMA_COMMIT" ] || { echo "llama.cpp tag does not match the pinned commit." >&2; exit 1; }
  cmake -S "$LLAMA" -B "$LLAMA/build" -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DBUILD_SHARED_LIBS=OFF \
    -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF >/dev/null
  cmake --build "$LLAMA/build" --target llama-server -j "$(nproc)" >/dev/null
fi
"$LLAMA/build/bin/llama-server" --version 2>&1 | head -1

say "Rewriting model"
WRITINGLAB_MODELS="$APP/models" WRITINGLAB_RUNTIME_VERSION="llama.cpp $LLAMA_TAG (built from source)" \
  "$APP/.venv/bin/python" "$APP/scripts/setup_models.py"
say "Grammar checker (LanguageTool, local only)"
WRITINGLAB_MODELS="$APP/models" "$APP/.venv/bin/python" "$APP/scripts/setup_models.py" grammar
# The model that lets the similarity checker look for papers.
WRITINGLAB_MODELS="$APP/models" "$APP/.venv/bin/python" "$APP/scripts/setup_models.py" sources
chmod -R a+rX "$APP/models"
if [ ! -f "$APP/models/detector/manifest.json" ]; then
  echo "No detector model installed: the AI-writing check shows 'Not trained yet' until a detector"
  echo "trained on permitted text is copied to $APP/models/detector (see deploy/linux/README.md)."
fi

say "Settings"
if [ ! -s "$DATA/model.key" ]; then
  (umask 077; "$PY" -c 'import secrets; print(secrets.token_urlsafe(32))' > "$DATA/model.key")
  chown writinglab:writinglab "$DATA/model.key"
fi
HOSTS="$DOMAIN,127.0.0.1,localhost"
if [ ! -f "$ETC/writinglab.env" ]; then
  cat > "$ETC/writinglab.env" <<ENV
WRITINGLAB_DATA=$DATA
WRITINGLAB_MODELS=$APP/models
WRITINGLAB_ALLOWED_HOSTS=$HOSTS
WRITINGLAB_SECURE_COOKIE=1
WRITINGLAB_MODEL_THREADS=$THREADS
# Accounts including the owner. Without this line only 3 are allowed. Set it for the student beta (docs/CAPACITY.md).
# WRITINGLAB_MAX_ACCOUNTS=31
# Words each person may check in any 24 hours, all tools together (0 or no line: no limit).
# WRITINGLAB_DAILY_WORDS=5000
# Web search stays off until the provider's terms are reviewed (docs/PILOT-PRIVACY.md).
# TAVILY_API_KEY=
ENV
else
  sed -i "s|^WRITINGLAB_ALLOWED_HOSTS=.*|WRITINGLAB_ALLOWED_HOSTS=$HOSTS|; s|^WRITINGLAB_MODEL_THREADS=.*|WRITINGLAB_MODEL_THREADS=$THREADS|" "$ETC/writinglab.env"
fi
chown root:writinglab "$ETC/writinglab.env"
chmod 0640 "$ETC/writinglab.env"

say "Services"
install -m 0644 "$HERE"/systemd/writinglab-*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q writinglab-model writinglab-grammar writinglab-web writinglab-worker
systemctl restart writinglab-model writinglab-grammar writinglab-web writinglab-worker

if [ "${WRITINGLAB_SKIP_HTTPS:-0}" != 1 ]; then
  say "HTTPS (Caddy)"
  sed "s|__DOMAIN__|$DOMAIN|" "$HERE/Caddyfile.template" > /etc/caddy/Caddyfile
  caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
  systemctl enable -q caddy
  systemctl reload-or-restart caddy

  say "Firewall"
  # Oracle's Ubuntu images reject new connections except SSH; open HTTP (certificate checks) and HTTPS.
  if command -v iptables >/dev/null && iptables -S INPUT | grep -q -- '-j REJECT'; then
    for port in 80 443; do
      if ! iptables -C INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT 2>/dev/null; then
        line="$(iptables -L INPUT --line-numbers | awk '/REJECT/ {print $1; exit}')"
        iptables -I INPUT "$line" -p tcp -m state --state NEW --dport "$port" -j ACCEPT
      fi
    done
    command -v netfilter-persistent >/dev/null && netfilter-persistent save >/dev/null
  fi
fi

say "Check"
for _ in $(seq 30); do
  curl -fsS -H "Host: $DOMAIN" http://127.0.0.1:8765/api/me >/dev/null 2>&1 && break
  sleep 2
done
curl -fsS -H "Host: $DOMAIN" http://127.0.0.1:8765/api/me && echo
systemctl --no-pager --lines=0 status writinglab-model writinglab-grammar writinglab-web writinglab-worker | grep -E '^(●|     Active)'
cat <<DONE

Submitoo is installed for https://$DOMAIN
Create the owner account from your own computer through an SSH tunnel (setup is local only):
  ssh -L 8765:127.0.0.1:8765 <user>@<server>
  then open http://127.0.0.1:8765 in your browser.
DONE
