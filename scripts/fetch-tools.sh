#!/usr/bin/env bash
# Downloads the outside tools of Section 5.3 into vendor/. Nothing is unpacked or used before
# its SHA-256 (or its commit) matches the pin.
# Copied from Agent-Border-Router scripts/fetch-tools.sh, commit 1e014c5. Changed: other tools.
# Usage: scripts/fetch-tools.sh tla|mcp|keycloak|all
set -euo pipefail
# git sets these for its hooks. With them, the repo below would be the one that has started us
# shellcheck disable=SC2046
unset $(git rev-parse --local-env-vars 2>/dev/null)
unset CDPATH  # or cd looks for scripts/ in other folders first
cd "$(dirname "$0")/.."
mkdir -p vendor

# The project puts a new jar into its release v1.8.0 after every change. The numbered versions of
# its editor extension stay as they are, and this one has the jar of December 24, 2026
TLA_VERSION=1.8.0
TLA_VSIX=tlaplus.vscode-ide-2026.12.242030.vsix
TLA_URL=https://open-vsx.org/api/tlaplus/vscode-ide/2026.12.242030/file/$TLA_VSIX
TLA_VSIX_SHA256=b77b8130cdca0ebf7f1927c6e8ea64ff3e72d262fe09f51fe85a7aebb0482232
TLA_SHA256=9b36e67cd0e1200c7c9cb7cb33ee3b23ace9df55d15e90a9a939f04a5a771ea1
# The example server that the MCP conformance kit is made for, from the SDK at tag v2.4.1
MCP_URL=https://github.com/modelcontextprotocol/python-sdk
MCP_COMMIT=8472c8a24364fe3015cae5948de5f58904edd708
KEYCLOAK_VERSION=26.8.4
KEYCLOAK_ZIP=keycloak-$KEYCLOAK_VERSION.zip
KEYCLOAK_URL=https://github.com/keycloak/keycloak/releases/download/$KEYCLOAK_VERSION/$KEYCLOAK_ZIP
KEYCLOAK_SHA256=4e9aad1a4beed29335f2b4e0880cbf63409c9e87ec99ae2de89a44870e88b1d0

matches() { # file sha256
  [ -f "$1" ] && echo "$2  $1" | sha256sum --check --status
}

download() { # url file sha256
  if matches "vendor/$2" "$3"; then
    echo "$2: already in vendor/, checksum matches"
    return
  fi
  # A download that stalls for 30 seconds is given up
  curl -fsSL --retry 3 --connect-timeout 20 --speed-limit 1000 --speed-time 30 \
    -o "vendor/$2.part" "$1"
  if ! matches "vendor/$2.part" "$3"; then
    echo "$2: SHA-256 is $(sha256sum <"vendor/$2.part" | cut -d' ' -f1), expected $3" >&2
    rm -f "vendor/$2.part"
    exit 1
  fi
  mv "vendor/$2.part" "vendor/$2"
  echo "$2: downloaded, checksum matches"
}

tla() {
  if matches vendor/tla2tools.jar "$TLA_SHA256"; then
    echo "tla2tools.jar: already in vendor/, checksum matches"
    return
  fi
  download "$TLA_URL" "$TLA_VSIX" "$TLA_VSIX_SHA256"
  uv run --no-project python -Ic '
import sys, zipfile
sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read("extension/tools/tla2tools.jar"))
' "vendor/$TLA_VSIX" >vendor/tla2tools.jar.part
  if ! matches vendor/tla2tools.jar.part "$TLA_SHA256"; then
    echo "tla2tools.jar: the one in $TLA_VSIX is not the one we expect" >&2
    rm -f vendor/tla2tools.jar.part
    exit 1
  fi
  mv vendor/tla2tools.jar.part vendor/tla2tools.jar
  rm "vendor/$TLA_VSIX"
  echo "tla2tools.jar: $TLA_VERSION unpacked, checksum matches"
}

mcp() {
  if [ ! -f interop/mcp-conformance/package-lock.json ]; then
    echo "mcp: interop/mcp-conformance/package-lock.json is missing, it comes with Phase 12" >&2
    exit 1
  fi
  git init -q vendor/python-sdk # changes nothing in a repo that is already there
  if ! git -C vendor/python-sdk cat-file -e "$MCP_COMMIT^{commit}" 2>/dev/null; then
    git -C vendor/python-sdk fetch -q --depth 1 "$MCP_URL" "$MCP_COMMIT"
  fi
  # Always, because somebody may have changed a file, or an earlier try may have died in the middle
  git -C vendor/python-sdk checkout -q --force --detach "$MCP_COMMIT"
  echo "python-sdk: at $MCP_COMMIT"
  npm ci --prefix interop/mcp-conformance --ignore-scripts --no-audit --no-fund
}

keycloak() {
  download "$KEYCLOAK_URL" "$KEYCLOAK_ZIP" "$KEYCLOAK_SHA256"
  if [ -f "vendor/keycloak-$KEYCLOAK_VERSION/.unpacked" ]; then
    echo "keycloak: already unpacked"
    return
  fi
  unzip -qo "vendor/$KEYCLOAK_ZIP" -d vendor # over what an earlier try has left behind
  touch "vendor/keycloak-$KEYCLOAK_VERSION/.unpacked"
  echo "keycloak: $KEYCLOAK_VERSION unpacked"
}

case "${1:-}" in
  tla | mcp | keycloak) "$1" ;;
  all)
    tla
    keycloak
    mcp
    ;;
  *)
    echo "usage: $0 tla|mcp|keycloak|all" >&2
    exit 64
    ;;
esac
