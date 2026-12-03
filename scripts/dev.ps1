# Dot-source from the repository root:  . .\scripts\dev.ps1
# Bootstraps the repo-local toolchain in .tools\ (no system install) and puts uv on PATH
# for the current PowerShell session. Node.js comes from the nodejs-wheel dev dependency.
$root = Split-Path -Parent $PSScriptRoot
$tools = Join-Path $root ".tools"
$uv = Join-Path $tools "Scripts\uv.exe"
if (-not (Test-Path $uv)) {
    python -m venv $tools
    & (Join-Path $tools "Scripts\python.exe") -m pip install --quiet uv
}
$env:PATH = (Join-Path $tools "Scripts") + ";" + $env:PATH
# uv cannot set these two in pyproject.toml: keep managed Python and its shims in the repo.
$env:UV_PYTHON_INSTALL_DIR = Join-Path $tools "python"
$env:UV_PYTHON_BIN_DIR = Join-Path $tools "bin"
$env:npm_config_cache = Join-Path $tools "npm-cache"
$env:npm_config_update_notifier = "false"
Write-Host "uv: $(& $uv --version)"
