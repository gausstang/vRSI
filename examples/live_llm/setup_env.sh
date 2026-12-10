#!/usr/bin/env bash
# Creates a separate Python environment for the test in ./.venv and installs vRSI into it.
# Nothing else on the machine is changed: the existing vLLM installation is not touched,
# nothing is downloaded (vRSI has no dependencies, the wheel is next to this script).
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if ! "$PY" -m venv .venv 2>/dev/null; then
    rm -rf .venv
    if command -v conda >/dev/null 2>&1; then
        echo "python venv is not available, using conda instead"
        conda create -y -q -p ./.venv python=3.11 pip
    else
        echo "Could not create a virtual environment. On Ubuntu run:  sudo apt install python3-venv"
        echo "then start this script again."
        exit 1
    fi
fi
./.venv/bin/python -m pip install --quiet --no-index --no-deps ./vrsi-*.whl
./.venv/bin/python -c "import vrsi, sys; print('environment ready: Python', sys.version.split()[0], '+ vRSI', vrsi.__version__)"
echo
echo "Next:"
echo "  ./.venv/bin/python run_llm_test.py --mock"
echo "  ./.venv/bin/python run_llm_test.py --pilot"
