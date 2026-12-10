"""Where and how a run was recorded: host, directories, runtime.

Every time a :class:`~vrsi.Recorder` opens a store it records one ``env``
record, so that an engineer debugging an RSI run can tell which machine,
process and software wrote each part of the log.

Two places hold this, on purpose:

* The ``env`` record in the hash-chained log carries runtime facts that do not
  identify a person: operating system, CPU architecture, Python, vRSI and ML
  package versions, CPU count, process id, git commit. The host name appears
  only as a keyed pseudonym, enough to tell "same machine" from "another
  machine". These facts can never be removed from the log.
* A **local context file** ``context/<hex>.json`` in the store directory holds
  what may identify a person or a site: host name, user name, working
  directory, store path, script path, command line, interpreter path and a
  short allow-list of environment variables. It is not part of the log, is
  never exported and never put into a report unless asked, and it can be
  deleted at any time (``vrsi env STORE --erase``). The ``env`` record stores a
  keyed hash of the file, so that a file that is still present can be checked
  against the log.

Levels: ``host`` (default; both of the above), ``basic`` (the ``env`` record
only, without host pseudonym), ``off`` (nothing). Choose with
``Recorder(context=...)`` or the environment variable ``VRSI_CONTEXT``.
Encrypted stores never get a context file (it would be clear text beside
encrypted records); they record at most ``basic`` plus the host pseudonym.

Collecting is passive: no subprocess, no network, no DNS lookup, no import of
any package the process has not already imported.
"""

from __future__ import annotations

import hmac
import json
import os
import platform
import re
import socket
import sys
from typing import Any, Callable, Dict, List, Optional

from .._version import __version__

__all__ = ["LEVELS", "resolve_level", "collect", "write_detail", "read_detail", "list_details",
           "erase_details", "mask_argv", "CONTEXT_DIR", "ENV_ALLOW"]

LEVELS = ("off", "basic", "host")
CONTEXT_DIR = "context"
DETAIL_FORMAT = "vrsi-context/1"

#: Packages whose version is recorded when the process has already imported them.
PACKAGES = ("torch", "numpy", "transformers", "vllm", "openai", "anthropic", "peft", "datasets",
            "accelerate", "tokenizers", "safetensors", "jax", "tensorflow", "llama_cpp", "mlx",
            "onnxruntime", "dspy", "gepa", "litellm", "scipy", "sklearn")

#: Environment variables copied into the local context file when they are set.
ENV_ALLOW = ("CUDA_VISIBLE_DEVICES", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "PYTHONHASHSEED",
             "VIRTUAL_ENV", "CONDA_DEFAULT_ENV", "SLURM_JOB_ID", "SLURM_ARRAY_TASK_ID",
             "KUBERNETES_SERVICE_HOST", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "VRSI_LANG",
             "VRSI_CONTEXT", "TZ")

_SECRET_OPT = re.compile(r"key|token|secret|pass|auth|cred|bearer", re.I)
_SECRET_VAL = re.compile(r"^(sk-|ghp_|gho_|xox[abp]-|hf_|AKIA)|^[A-Za-z0-9+/_=-]{40,}$")
MASK = "***"


def resolve_level(level: Optional[str] = None) -> str:
    """*level*, else ``VRSI_CONTEXT``, else ``host``."""
    raw = level if level is not None else os.environ.get("VRSI_CONTEXT")
    if not raw:
        return "host"
    raw = str(raw).strip().lower()
    if raw not in LEVELS:
        raise ValueError("context must be one of %s, not %r" % (", ".join(LEVELS), raw))
    return raw


def mask_argv(argv: List[str]) -> List[str]:
    """Command line with likely secrets replaced by ``***``.

    Masked: the value of any option whose name contains key, token, secret,
    pass, auth, cred or bearer (``--api-key X`` and ``--api-key=X``), and any
    argument that looks like a credential (known prefixes, or 40+ characters of
    base64/hex). This is a best effort, not a guarantee.
    """
    out: List[str] = []
    hide_next = False
    for a in argv:
        a = str(a)
        if hide_next:
            out.append(MASK)
            hide_next = False
            continue
        if a.startswith("-"):
            name, eq, _val = a.partition("=")
            if _SECRET_OPT.search(name):
                if eq:
                    out.append(name + "=" + MASK)
                else:
                    out.append(a)
                    hide_next = True
                continue
            if eq and _SECRET_VAL.search(_val):
                out.append(name + "=" + MASK)
                continue
        elif _SECRET_VAL.search(a) and os.path.sep not in a:
            out.append(MASK)
            continue
        out.append(a[:512])
    return out[:128]


def _git_commit(start: str) -> Optional[str]:
    """Commit checked out at *start* or a parent directory, read from ``.git`` files only."""
    try:
        d = os.path.abspath(start)
        for _ in range(32):
            g = os.path.join(d, ".git")
            if os.path.isfile(g):  # worktree or submodule: "gitdir: <path>"
                with open(g, encoding="utf-8") as fh:
                    line = fh.readline().strip()
                if line.startswith("gitdir:"):
                    g = os.path.normpath(os.path.join(d, line[7:].strip()))
            if os.path.isdir(g):
                with open(os.path.join(g, "HEAD"), encoding="utf-8") as fh:
                    head = fh.readline().strip()
                if head.startswith("ref:"):
                    ref = head[4:].strip()
                    common = g
                    cd = os.path.join(g, "commondir")
                    if os.path.isfile(cd):
                        with open(cd, encoding="utf-8") as fh:
                            common = os.path.normpath(os.path.join(g, fh.readline().strip()))
                    for base in (g, common):
                        rp = os.path.join(base, *ref.split("/"))
                        if os.path.isfile(rp):
                            with open(rp, encoding="utf-8") as fh:
                                head = fh.readline().strip()
                            break
                    else:
                        pk = os.path.join(common, "packed-refs")
                        head = ""
                        if os.path.isfile(pk):
                            with open(pk, encoding="utf-8") as fh:
                                for ln in fh:
                                    parts = ln.split()
                                    if len(parts) == 2 and parts[1] == ref:
                                        head = parts[0]
                                        break
                return head if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", head) else None
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent
    except (OSError, ValueError, UnicodeError):
        pass
    return None


def _pkg_versions() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for name in PACKAGES:
        mod = sys.modules.get(name)
        ver = getattr(mod, "__version__", None) if mod is not None else None
        if isinstance(ver, str) and ver:
            out[name] = ver[:64]
    return out


def _hostname() -> str:
    try:
        return socket.gethostname() or platform.node() or ""
    except OSError:
        return ""


def _user() -> Optional[str]:
    try:
        import getpass
        return getpass.getuser()
    except (ImportError, KeyError, OSError):  # no account entry for this uid (containers)
        return None


def _basic(cwd: str) -> Dict[str, Any]:
    """The env record body at level ``basic``: nothing that names a machine or a person."""
    body: Dict[str, Any] = {"level": "basic"}
    try:
        u = platform.uname()
        osd = {k: v[:n] for k, v, n in (("system", u.system, 64), ("release", u.release, 128),
                                        ("machine", u.machine, 64)) if v}
        if osd:
            body["os"] = osd
        body["py"] = {"impl": platform.python_implementation()[:64],
                      "version": platform.python_version()[:64]}
    except Exception:  # noqa: S110 - a fact that cannot be read is left out
        pass
    body["vrsi"] = __version__
    try:
        cpus = os.cpu_count()
        if cpus:
            body["cpus"] = int(cpus)
        body["pid"] = os.getpid()
    except Exception:  # noqa: S110 - a fact that cannot be read is left out
        pass
    pk = _pkg_versions()
    if pk:
        body["pkgs"] = pk
    commit = _git_commit(cwd) if cwd else None
    if commit:
        body["git"] = commit
    return body


def _detail(run: str, host: str, cwd: str, store_root: str) -> Dict[str, Any]:
    """The local context file: host, user and directories. It never goes into the log."""
    det: Dict[str, Any] = {"format": DETAIL_FORMAT, "run": run, "hostname": host,
                           "cwd": cwd, "store": os.path.abspath(store_root),
                           "executable": sys.executable or "", "pid": os.getpid()}
    user = _user()
    if user:
        det["user"] = user
    try:
        det["ppid"] = os.getppid()
    except (AttributeError, OSError):
        pass
    argv = list(getattr(sys, "argv", []) or [])
    if argv and argv[0] not in ("", "-", "-c", "-m"):
        det["script"] = os.path.abspath(argv[0])
    if argv:
        det["argv"] = mask_argv(argv)
    env = {k: os.environ[k][:256] for k in ENV_ALLOW if k in os.environ}
    if env:
        det["env"] = env
    return det


def collect(level: str, store_root: str, run: str,
            pseudonym: Optional[Callable[[str], str]] = None,
            detail: bool = True) -> Dict[str, Any]:
    """Return ``{"body": <env record body>, "detail": <local context dict or None>}``.

    Never raises: a fact that cannot be read is left out.
    """
    try:
        cwd = os.getcwd()
    except OSError:
        cwd = ""
    body = _basic(cwd)
    if level != "host":
        return {"body": body, "detail": None}
    host = _hostname()
    if host and pseudonym is not None:
        body["host"] = pseudonym("vrsi-host|" + host)
    if not detail:
        return {"body": body, "detail": None}
    body["level"] = "host"
    return {"body": body, "detail": _detail(run, host, cwd, store_root)}


def _ctx_dir(store_root: str) -> str:
    return os.path.join(store_root, CONTEXT_DIR)


def write_detail(store_root: str, detail: Dict[str, Any], key_hmac: Callable[[bytes], str],
                 nonce: str) -> str:
    """Write the local context file and return its keyed hash (``hmac:<hex>``)."""
    d = _ctx_dir(store_root)
    os.makedirs(d, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    gi = os.path.join(d, ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# local debugging context: may identify a person or a site; never commit\n*\n")
    doc = dict(detail, nonce=nonce)
    data = (json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    ref = key_hmac(data)
    path = os.path.join(d, ref.split(":", 1)[1] + ".json")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return ref


def read_detail(store_root: str, ref: Optional[str],
                key_hmac: Optional[Callable[[bytes], str]] = None) -> Dict[str, Any]:
    """State of one local context file: ``{"state": present|erased|mismatch, "data": ...}``.

    ``mismatch`` means the file was changed after it was written (its keyed hash
    no longer equals the one in the log); its content is then not returned.
    """
    if not ref or not re.fullmatch(r"hmac:[0-9a-f]{64}", ref):
        return {"state": "none"}
    path = os.path.join(_ctx_dir(store_root), ref.split(":", 1)[1] + ".json")
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return {"state": "erased"}
    if key_hmac is not None and not hmac.compare_digest(key_hmac(data), ref):
        return {"state": "mismatch", "path": path}
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeError):
        return {"state": "mismatch", "path": path}
    doc.pop("nonce", None)
    return {"state": "present", "path": path, "data": doc}


def list_details(store_root: str) -> List[str]:
    d = _ctx_dir(store_root)
    try:
        return sorted(f for f in os.listdir(d) if re.fullmatch(r"[0-9a-f]{64}\.json", f))
    except OSError:
        return []


def erase_details(store_root: str) -> List[str]:
    """Delete every local context file; return the keyed hashes that were removed."""
    gone = []
    for f in list_details(store_root):
        try:
            os.remove(os.path.join(_ctx_dir(store_root), f))
            gone.append("hmac:" + f[:-5])
        except OSError:
            pass
    return gone
