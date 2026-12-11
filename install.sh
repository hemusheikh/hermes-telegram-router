#!/usr/bin/env bash
# HERMES TELEGRAM ROUTER 4.2.0 - transparent multi-file installer.
# No embedded payloads, no eval, no curl, no remote downloads, no auto gateway restart.
# --check: static audit ONLY: does not invoke Hermes, import plugin, or change files.
set -euo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
SOURCE="$ROOT/plugin/hermes-telegram-router"
PLUGIN_NAME="hermes-telegram-router"
VERSION="4.2.0"
export PYTHONDONTWRITEBYTECODE=1
MODE="${1:---check}"
fail(){ printf '\nSTOP: %s\n' "$*" >&2; exit 2; }
usage(){ printf 'Usage: bash install.sh --check | --test | --verify-host | --install | --disable | --restore\n'; }
[[ "$MODE" == --check || "$MODE" == --test || "$MODE" == --verify-host || "$MODE" == --install || "$MODE" == --disable || "$MODE" == --restore ]] || { usage; exit 2; }
[[ -f "$SOURCE/plugin.yaml" && -f "$SOURCE/__init__.py" && -f "$SOURCE/router_core.py" && -f "$ROOT/verify_host.py" && -f "$ROOT/resolve_runtime.py" && -f "$ROOT/tests/test_router.py" && -f "$ROOT/tests/test_runtime.py" ]] || fail 'Missing source file(s). Extract the full plugin ZIP.'
[[ ! -L "$SOURCE" && ! -L "$ROOT" ]] || fail 'Installer directory must not be a symlink.'

static_check(){
  printf 'Hermes Telegram Router %s static inspection.\n' "$VERSION"
  printf 'No Hermes commands, Python imports, API calls or file writes.\n'
  grep -Fxq "name: $PLUGIN_NAME" "$SOURCE/plugin.yaml" || fail 'Wrong plugin name'
  grep -Fxq "version: $VERSION" "$SOURCE/plugin.yaml" || fail 'Wrong plugin version'
  [[ -f "$ROOT/MANIFEST_SHA256.txt" && ! -L "$ROOT/MANIFEST_SHA256.txt" ]] || fail 'Missing manifest'
  (cd "$ROOT"; shasum -a 256 -c MANIFEST_SHA256.txt) || fail 'Manifest verification failed'
  for f in "$ROOT/install.sh" "$ROOT/verify_host.py" "$ROOT/resolve_runtime.py" "$ROOT/tests/test_runtime.py" "$SOURCE/__init__.py" "$SOURCE/router_core.py" "$SOURCE/plugin.yaml" "$ROOT/tests/test_router.py"; do
    [[ -f "$f" && ! -L "$f" ]] || fail "Missing or symlink file: $f"
    printf '%s  %s\n' "$(shasum -a 256 "$f" | awk '{print $1}')" "${f#"$ROOT"/}"
  done
  bash -n "$ROOT/install.sh" || fail 'Shell syntax invalid.'
  printf '\nThis verifies syntax and integrity-like hashes, NOT program safety.\n'
  printf 'To execute local mock tests: bash install.sh --test\n'
}

if [[ "$MODE" == '--check' ]]; then static_check; exit 0; fi
if [[ "$MODE" == '--test' ]]; then
  command -v python3 >/dev/null || fail 'python3 missing'
  python3 -m unittest discover -s "$ROOT/tests" -v
  exit 0
fi

# Non-static stages explicitly requested by the user.
case "$(uname -s)" in Darwin|Linux) ;; *) fail 'Installer requires macOS or Linux';; esac
command -v hermes >/dev/null || fail 'Hermes CLI unavailable; no changes.'
command -v python3 >/dev/null || fail 'python3 unavailable; no changes.'

resolve_hermes_runtime(){
  # A current Hermes release uses a tiny #!/bin/sh forwarder, NOT a Python shebang.
  # Resolve the managed venv and prove it imports Hermes' own gateway modules.
  # No launcher execution and no global Python installation changes.
  python3 "$ROOT/resolve_runtime.py" || fail 'Hermes managed runtime unavailable; nothing installed.'
}

verify_host(){
  local runtime py repo
  runtime="$(resolve_hermes_runtime)"
  IFS=$'\t' read -r py repo <<< "$runtime"
  [[ -x "$py" && -f "$repo/gateway/run.py" ]] || fail 'Runtime proof invalid'
  printf "Checking Hermes gateway contract with source-layout runtime (no model API calls)...\n" >&2
  "$py" -B -I "$ROOT/verify_host.py" "$repo" || fail 'Gateway contract check failed. No changes made.'
}
if [[ "$MODE" == '--verify-host' ]]; then verify_host; exit 0; fi

config_path(){
  local cfg
  cfg="$(hermes config path 2>/dev/null | tail -n1 || true)"
  [[ "$cfg" == /*/config.yaml ]] || cfg="$HOME/.hermes/config.yaml"
  [[ -f "$cfg" && ! -L "$cfg" ]] || fail 'Cannot verify Hermes config path'
  printf '%s' "$cfg"
}
CONFIG="$(config_path)"
BASE="$(dirname "$CONFIG")"
[[ ! -L "$BASE" && ! -L "$BASE/plugins" && ! -L "$BASE/backups" ]] || fail 'Hermes base/plugins/backups symlink requires manual inspection'
DEST="$BASE/plugins/$PLUGIN_NAME"
plugin_hashes(){
  local path="$1"
  (cd "$path"
   local files=(__init__.py router_core.py plugin.yaml)
   if [[ -f routes.json && ! -L routes.json ]]; then files+=(routes.json); fi
   shasum -a 256 "${files[@]}")
}

if [[ "$MODE" == '--disable' ]]; then
  hermes plugins disable "$PLUGIN_NAME"
  printf 'Plugin disabled in config. Restart the gateway manually when idle.\n'
  exit 0
fi

if [[ "$MODE" == '--restore' ]]; then
  [[ -d "$DEST" && ! -L "$DEST" ]] || fail 'No router installation found'
  [[ -f "$DEST/plugin.yaml" ]] || fail 'Plugin marker missing'
  grep -Fxq "name: $PLUGIN_NAME" "$DEST/plugin.yaml" || fail 'Unknown plugin; refuse changes'
  shopt -s nullglob
  backups=("$BASE"/backups/hermes-telegram-router-*)
  shopt -u nullglob
  [[ ${#backups[@]} -gt 0 ]] || fail 'No router backup; disable only if needed'
  newest="$(printf '%s\n' "${backups[@]}" | sort -r | head -n1)"
  [[ -f "$newest/config.before" && -f "$newest/config.after.sha256" && -f "$newest/plugin.checksums" ]] || fail 'Incomplete backup; do not overwrite'
  # Never delete a plugin the user has edited since installation.
  plugin_hashes "$DEST" > "$newest/plugin.current"
  if ! cmp -s "$newest/plugin.current" "$newest/plugin.checksums"; then
    fail 'Plugin files changed after install; refusing removal. Use --disable for a reversible stop.'
  fi
  before_restore="$(shasum -a 256 "$CONFIG" | awk '{print $1}')"
  expected="$(cat "$newest/config.after.sha256")"
  # Always disable first, no matter if config has been edited.
  hermes plugins disable "$PLUGIN_NAME"
  if [[ "$before_restore" == "$expected" ]]; then
    cp -p "$newest/config.before" "$CONFIG"
    printf 'Original config restored (no intervening edits detected).\n'
  else
    printf 'Current config preserved (modified after install); plugin disabled only.\n'
  fi
  mv "$DEST" "$newest/removed-plugin"
  printf 'Plugin moved to reversible backup: %s\nRestart the gateway manually when idle.\n' "$newest/removed-plugin"
  exit 0
fi

[[ "$MODE" == '--install' ]] || fail 'Unexpected mode'
static_check
verify_host
[[ ! -e "$DEST" && ! -L "$DEST" ]] || fail 'Plugin destination already exists; refusing overwrite.'
[[ -d "$BASE" && -w "$BASE" ]] || fail 'Hermes base not writable'
mkdir -p "$BASE/plugins" "$BASE/backups"
BACKUP="$BASE/backups/hermes-telegram-router-$(date +%Y%m%d-%H%M%S)-$$"
mkdir -m 700 "$BACKUP"
cp -p "$CONFIG" "$BACKUP/config.before"
PARTIAL=1
rollback(){
  code=$?
  if [[ "$PARTIAL" == 1 ]]; then
    printf 'Install interrupted. Checking safe rollback...\n' >&2
    local_can_restore=0
    if [[ -f "$BACKUP/config.last_written.sha256" ]] && [[ "$(shasum -a 256 "$CONFIG" | awk '{print $1}')" == "$(cat "$BACKUP/config.last_written.sha256")" ]]; then
      local_can_restore=1
    fi
    hermes plugins disable "$PLUGIN_NAME" >/dev/null 2>&1 || true
    if [[ -d "$DEST" && ! -L "$DEST" ]]; then mv "$DEST" "$BACKUP/failed-plugin" || true; fi
    # Restore only when no concurrent config edits detected since our last write.
    if [[ "$local_can_restore" == 1 ]]; then
      cp -p "$BACKUP/config.before" "$CONFIG" || true
    fi
  fi
  exit "$code"
}
trap rollback EXIT
cp -R "$SOURCE" "$DEST"
chmod 700 "$DEST"
chmod 600 "$DEST"/{__init__.py,router_core.py,plugin.yaml}
if [[ -f "$DEST/routes.json" && ! -L "$DEST/routes.json" ]]; then chmod 600 "$DEST/routes.json"; fi
plugin_hashes "$DEST" > "$BACKUP/plugin.checksums"
# Hermes may store enabled plugin state in config.yaml. This is the ONLY intended config mutation.
hermes plugins enable "$PLUGIN_NAME"
shasum -a 256 "$CONFIG" | awk '{print $1}' > "$BACKUP/config.last_written.sha256"
hermes plugins list > "$BACKUP/plugins-after.txt" 2>&1 || fail 'Cannot verify plugin registration'
grep -q "$PLUGIN_NAME" "$BACKUP/plugins-after.txt" || fail 'Plugin absent after enable'
cp "$BACKUP/config.last_written.sha256" "$BACKUP/config.after.sha256"
PARTIAL=0
trap - EXIT
cat <<EOF

INSTALLED. No gateway restart or paid API request performed.
Plugin: $DEST
Backup: $BACKUP
No global default model, memory, SOUL.md, or messaging credentials changed.
When idle: hermes gateway restart
In a permitted text DM, test a configured route. Premium requests require YES <code>.
To disable: bash "$ROOT/install.sh" --disable
To restore: bash "$ROOT/install.sh" --restore
CRITICAL: Hermes plugin-hook failures may fail open. This is NOT a guaranteed
security or dollar-budget enforcement layer. Set an OpenRouter key spend cap.
EOF
