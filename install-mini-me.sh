#!/usr/bin/env bash
set -euo pipefail
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
bin="${MINI_ME_BIN_DIR:-$HOME/.local/bin}"
dest="$bin/Mini-Me"
if [[ ! -x "$here/Mini-Me" || ! -f "$here/mini_me_cli.py" ]]; then
  printf '%s\n' 'Run the installer from a complete Mini-Me checkout.' >&2
  exit 1
fi
mkdir -p -- "$bin"
if [[ -L "$dest" && "$(readlink -f -- "$dest")" == "$here/Mini-Me" ]]; then
  printf '%s\n' 'Mini-Me is already installed here.'
else
  ln -sT -- "$here/Mini-Me" "$dest" || {
    printf '%s\n' 'Not replacing an existing Mini-Me command. Inspect that file first.' >&2
    exit 1
  }
  printf 'Installed %s\n' "$dest"
fi
case ":$PATH:" in
  *":$bin:"*) printf '%s\n' 'Type Mini-Me to start.' ;;
  *) printf 'This directory is not on PATH: %s\n' "$bin"
     printf 'Run directly: %q\n' "$dest" ;;
esac

if [[ -t 0 && -t 1 && -x "$here/.venv/bin/python" ]]; then
  "$dest" setup-name
fi
