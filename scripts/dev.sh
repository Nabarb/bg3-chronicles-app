# Source from the repository root (Git Bash):  source scripts/dev.sh
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tools="$root/.tools"
if [ ! -x "$tools/Scripts/uv.exe" ]; then
  python -m venv "$tools" && "$tools/Scripts/python.exe" -m pip install --quiet uv
fi
export PATH="$tools/Scripts:$PATH"
export UV_CACHE_DIR="$tools/uv-cache"
export UV_PYTHON_INSTALL_DIR="$tools/python"
export UV_PYTHON_BIN_DIR="$tools/bin"
export npm_config_cache="$tools/npm-cache"
export npm_config_update_notifier=false
uv --version
