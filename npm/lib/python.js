"use strict";
/**
 * Locate a Python 3.8+ interpreter with the vrsi package and run `python -m vrsi`.
 * Nothing is installed automatically: this package has no install scripts.
 */
const { spawnSync } = require("child_process");

const CANDIDATES = process.platform === "win32"
  ? [["py", ["-3"]], ["python", []], ["python3", []]]
  : [["python3", []], ["python", []]];

function probe(cmd, pre) {
  const code = "import sys\ntry:\n import vrsi; v=vrsi.__version__\nexcept Exception: v=''\n" +
    "print('%d.%d|%s' % (sys.version_info[0], sys.version_info[1], v))";
  const r = spawnSync(cmd, [...pre, "-c", code], { encoding: "utf8", windowsHide: true });
  if (r.status !== 0 || !r.stdout) return null;
  const [ver, vrsiVersion] = r.stdout.trim().split("|");
  const [maj, min] = ver.split(".").map(Number);
  return { cmd, pre, major: maj, minor: min, vrsi: vrsiVersion || null };
}

function findPython() {
  const env = process.env.VRSI_PYTHON;
  const list = env ? [[env, []]] : CANDIDATES;
  let fallback = null;
  for (const [cmd, pre] of list) {
    const p = probe(cmd, pre);
    if (!p) continue;
    if (p.major === 3 && p.minor >= 8) {
      if (p.vrsi) return p;
      fallback = fallback || p;
    }
  }
  return fallback;
}

function runPython(args, opts = {}) {
  const py = findPython();
  if (!py) {
    return { status: 3, error: "Python 3.8+ not found. Install Python, then: pip install vrsi (or set VRSI_PYTHON)." };
  }
  if (!py.vrsi) {
    return { status: 3, error: "The Python package is missing for " + py.cmd + ". Install it with: " + py.cmd + " " + py.pre.concat(["-m", "pip", "install", "vrsi"]).join(" ") };
  }
  const r = spawnSync(py.cmd, [...py.pre, "-m", "vrsi", ...args], { stdio: opts.stdio || "inherit", windowsHide: true });
  return { status: r.status === null ? 1 : r.status };
}

module.exports = { findPython, runPython };
