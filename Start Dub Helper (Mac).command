#!/bin/sh
cd "$(dirname "$0")/server" || exit 1
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
exec uv run --python 3.12 server.py
