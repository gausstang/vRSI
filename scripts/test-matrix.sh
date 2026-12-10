#!/usr/bin/env bash
# Run the test suite on every locally available Python (3.8 ... 3.15) with uv.
# Usage: scripts/test-matrix.sh [3.8 3.9 ...]
set -euo pipefail
cd "$(dirname "$0")/.."
VERSIONS=("${@:-3.8 3.9 3.10 3.11 3.12 3.13 3.14 3.15}")
rm -rf dist && uv build --wheel -q && uv build --wheel -q --out-dir dist packages/vrsi-center
WHEEL=$(ls dist/vrsi-*.whl)
CENTER=$(ls dist/vrsi_center-*.whl)
status=0
for v in ${VERSIONS[@]}; do
  for extra in core crypto; do
    env_dir=".matrix/py$v-$extra"
    rm -rf "$env_dir"
    if ! uv venv -q --python "$v" "$env_dir" 2>/dev/null; then echo "py$v: not available, skipped"; continue; fi
    pkgs=("pytest")
    [ "$extra" = crypto ] && pkgs+=("cryptography")
    uv pip install -q --python "$env_dir" "$WHEEL" "$CENTER" "${pkgs[@]}"
    # run against the INSTALLED wheels, not src/
    if VRSI_TEST_INSTALLED=1 "$env_dir/bin/python" -m pytest -q -p no:cacheprovider >"$env_dir.log" 2>&1; then
      echo "py$v [$extra]: $(tail -1 "$env_dir.log")"
    else
      echo "py$v [$extra]: FAILED"; tail -30 "$env_dir.log"; status=1
    fi
  done
done
exit $status
