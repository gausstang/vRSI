#!/usr/bin/env bash
# Creates a separate Python environment for the GPU run in ./.venv and installs vRSI, NumPy and PyTorch
# into it. Nothing else on the machine is changed. PyTorch for Linux from PyPI includes CUDA and Triton
# (a download of several GB). A vRSI wheel next to this script is installed instead of the one on PyPI.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if ! command -v nvidia-smi >/dev/null 2>&1; then
    echo "nvidia-smi was not found: the NVIDIA driver seems to be missing. The CPU run needs no GPU:"
    echo "  python3 run_kernel_test.py"
    exit 1
fi
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader
if ! "$PY" -m venv .venv 2>/dev/null; then
    rm -rf .venv
    echo "Could not create a virtual environment. On Ubuntu run:  sudo apt install python3-venv"
    echo "then start this script again."
    exit 1
fi
./.venv/bin/python -m pip install --quiet --upgrade pip
if ls ./vrsi-*.whl >/dev/null 2>&1; then
    ./.venv/bin/python -m pip install --quiet --no-deps ./vrsi-*.whl
else
    ./.venv/bin/python -m pip install --quiet vrsi
fi
./.venv/bin/python -m pip install --quiet numpy torch
./.venv/bin/python - <<'EOF'
import sys
import numpy, torch, vrsi
print("Python", sys.version.split()[0], "| vRSI", vrsi.__version__, "| NumPy", numpy.__version__,
      "| PyTorch", torch.__version__, "| CUDA", torch.version.cuda)
try:
    import triton
    print("Triton", triton.__version__)
except ImportError:
    sys.exit("Triton is missing from this PyTorch installation: python -m pip install triton")
if not torch.cuda.is_available():
    sys.exit("PyTorch does not see the GPU (torch.cuda.is_available() is False): check the driver")
print("GPU", torch.cuda.get_device_name(0), "capability %d.%d" % torch.cuda.get_device_capability(0))
EOF
echo
echo "Next:"
echo "  ./.venv/bin/python run_kernel_test.py --backend triton --quick"
echo "  ./.venv/bin/python run_kernel_test.py --backend triton"
