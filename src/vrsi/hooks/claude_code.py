"""Record the tool calls of a Claude Code session through its hooks.

Claude Code runs a configured command after each tool call and passes one JSON
object on standard input. ``vrsi hook claude-code STORE`` is such a command.
Set it up once::

    vrsi hook claude-code STORE --settings

creates the store if needed and prints the settings to merge into
``.claude/settings.json``.

Tool-call events, one ``tool_call`` record each:

* ``PostToolUse``: the tool ran and returned (outcome ``ok``)
* ``PostToolUseFailure``: the tool ran and failed (outcome ``error``)
* ``PermissionDenied``: the call was refused before it ran (outcome ``denied``)

Not observable through these events, and therefore not in the log: a call the
user cancelled while it ran, a call the user refused in a permission dialog, and
a call rejected before any hook ran (unknown tool, invalid input).

What a record holds: tool name, MCP server, agent type, outcome, duration as
Claude Code measured it, the size of the input and of the result, and keyed
hashes of the input, the result, the session id and the call id. The input and
the result themselves, the working directory and the transcript path are not
stored.

Two steps, because a store starts a new log segment for every writer and one
segment per tool call would bury the log in segment files:

1. After each tool call the hook process builds the record body (already
   hashed, no content) and appends it to the spool file ``spool/<id>.jsonl`` in
   the store, with the time of the call in ``at``.
2. When Claude finishes a turn (``Stop``) or the session ends (``SessionEnd``),
   the hook writes the spooled bodies into the hash-chained log in one segment
   and removes the spool file. ``vrsi hook claude-code STORE --flush`` does the
   same by hand.

Until step 2 a call is in the spool only: not yet hash-chained and not yet
visible to ``vrsi verify``, the dashboard or exports.

The hook cannot influence Claude Code: it prints nothing, always exits with
status 0, and is registered as ``async`` so that Claude Code does not wait for
it. A failure is appended as one line to ``hook-errors.log`` in the store.
Encrypted stores are not supported (the spool would be clear text beside them).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from typing import Any, Dict, Iterator, Optional

__all__ = ["HARNESS", "DEFAULT_RUN", "EVENTS", "FLUSH_EVENTS", "tool_call_facts", "spool_event",
           "flush", "setup", "settings", "main", "ERROR_LOG", "SPOOL_DIR"]

HARNESS = "claude-code"
DEFAULT_RUN = "claude-code"
#: Hook event name -> outcome of the tool call it reports.
EVENTS = {"PostToolUse": "ok", "PostToolUseFailure": "error", "PermissionDenied": "denied"}
#: Hook events at which the spooled tool calls are written into the log.
FLUSH_EVENTS = ("Stop", "SessionEnd")
ERROR_LOG = "hook-errors.log"
SPOOL_DIR = "spool"
_MCP_NAME = re.compile(r"mcp__(.+?)__.+")


def tool_call_facts(event: Any) -> Optional[Dict[str, Any]]:
    """Keyword arguments for :func:`vrsi.core.recorder.tool_call_body` from one hook event
    (plus ``inferred``, the names of fields that were not observed directly), or
    ``None`` for an event that does not report a tool call."""
    if not isinstance(event, dict):
        return None
    outcome = EVENTS.get(str(event.get("hook_event_name")))
    tool = event.get("tool_name")
    if outcome is None or not isinstance(tool, str) or not tool:
        return None
    facts: Dict[str, Any] = {"tool": tool[:256], "harness": HARNESS, "outcome": outcome,
                             "args": event.get("tool_input"), "inferred": []}
    for key, src in (("session", "session_id"), ("call", "tool_use_id"), ("agent", "agent_type")):
        v = event.get(src)
        if isinstance(v, str) and v:
            facts[key] = v[:128]
    server = event.get("mcp_server")
    if isinstance(server, dict) and isinstance(server.get("name"), str) and server["name"]:
        facts["server"] = server["name"][:128]
    else:
        # Older Claude Code versions send no mcp_server object; the tool name
        # mcp__<server>__<tool> still names the server, which is then marked as inferred.
        m = _MCP_NAME.fullmatch(tool)
        if m:
            facts["server"] = m.group(1)[:128]
            facts["inferred"] = ["server"]
    ms = event.get("duration_ms")
    if isinstance(ms, (int, float)) and not isinstance(ms, bool) and 0 <= ms < float("inf"):
        facts["latency_ms"] = ms
    if outcome == "ok":
        facts["result"] = event.get("tool_response")
    elif outcome == "error":
        facts["result"] = event.get("error")
        if isinstance(event.get("is_interrupt"), bool):
            facts["interrupt"] = event["is_interrupt"]
    return facts


def _spool_path(store: str, run: str) -> str:
    """One spool file per run; the file name is a hash because a run name may hold ``/``."""
    name = hashlib.sha256(run.encode("utf-8")).hexdigest()[:16] + ".jsonl"
    return os.path.join(store, SPOOL_DIR, name)


def _open_store(store: str) -> Any:
    from ..core.store import Store, StoreError
    st = Store(store)
    if st.encrypted:
        raise StoreError("the Claude Code hook does not support encrypted stores")
    return st


def _spool_lock(store: str, wait: float) -> Any:
    """The spool's own lock, so that hook processes of parallel tool calls append one
    after the other and a flush sees whole lines. Retried for up to *wait* seconds."""
    from ..core.store import StoreLocked, _FileLock
    os.makedirs(os.path.join(store, SPOOL_DIR), exist_ok=True)
    lock = _FileLock(os.path.join(store, SPOOL_DIR, ".lock"))
    deadline = time.monotonic() + wait
    while True:
        try:
            lock.acquire()
            return lock
        except StoreLocked:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def spool_event(event: Any, store: str, run: Optional[str] = None, wait: float = 10.0) -> bool:
    """Step 1: append the record body of one tool-call event to the spool of the store
    at path *store*. Returns false for an event that reports no tool call. Raises
    when the store does not exist, is encrypted, or the spool stays locked."""
    from ..core.recorder import tool_call_body
    facts = tool_call_facts(event)
    if facts is None:
        return False
    st = _open_store(store)
    inferred = facts.pop("inferred")
    lock = _spool_lock(store, wait)
    try:
        body = tool_call_body(st.pseudonymizer(), at=time.time_ns(), **facts)
        line = json.dumps({"body": body, "inferred": inferred}, sort_keys=True) + "\n"
        with open(_spool_path(store, run or DEFAULT_RUN), "ab") as fh:
            fh.write(line.encode("utf-8"))
    finally:
        lock.release()
    return True


def _spooled(path: str) -> Iterator[Optional[Dict[str, Any]]]:
    """The entries of a spool file; ``None`` for a line that is not a usable entry (a
    hook process killed while writing leaves a cut line)."""
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                entry = json.loads(line)
            except ValueError:
                entry = None
            ok = isinstance(entry, dict) and isinstance(entry.get("body"), dict) \
                and isinstance(entry.get("inferred"), list)
            yield entry if ok else None


def flush(store: str, run: Optional[str] = None, wait: float = 5.0) -> Dict[str, int]:
    """Step 2: write the spooled tool calls of *run* into the log, in one segment, then
    remove the spool file. Returns counts: ``written``, ``duplicate`` (already in the
    log, from a flush that was interrupted before it removed the spool) and
    ``skipped`` (unusable lines and bodies the format rejects).

    Nothing is opened or written when the spool is empty. A store that another
    writer holds is retried for up to *wait* seconds; the spool is then left as it
    is for the next flush, and the error is raised.
    """
    from ..core.recorder import Recorder
    from ..core.schema import ValidationError
    from ..core.store import StoreLocked
    run = run or DEFAULT_RUN
    path = _spool_path(store, run)
    counts = {"written": 0, "duplicate": 0, "skipped": 0}
    if not os.path.exists(path):
        return counts
    _open_store(store)
    deadline = time.monotonic() + wait
    while True:
        try:
            rec = Recorder(store, run=run, framework={"name": HARNESS}, context="off")
            break
        except StoreLocked:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)
    lock = None
    try:
        lock = _spool_lock(store, wait)
        earlier = rec.view.tool_calls.get(run, [])
        seen = {(c.get("call"), c.get("at"), c.get("outcome")) for c in earlier}
        if not earlier:
            rec.record_environment()  # once per run, not once per flush
        # the hook events carry tool calls only; model calls and decisions pass it by
        rec.declare_adapter(HARNESS, via="callback", observes=("tool_call",))
        for entry in _spooled(path):
            if entry is None:
                counts["skipped"] += 1
                continue
            body = entry["body"]
            key = (body.get("call"), body.get("at"), body.get("outcome"))
            if key in seen:
                counts["duplicate"] += 1
                continue
            try:
                rec.tool_call_prepared(body, inferred=entry["inferred"])
            except ValidationError:
                counts["skipped"] += 1
                continue
            seen.add(key)
            counts["written"] += 1
        rec.close()  # the records are on disk before the spool goes
        os.remove(path)
    finally:
        rec.close()
        if lock is not None:
            lock.release()
    return counts


def setup(store: str) -> None:
    """Create the store at path *store* if it does not exist, and its pseudonymisation
    key, so that the first hook processes, which may run in parallel, find both."""
    from ..core.store import Store
    if not os.path.exists(os.path.join(store, "vrsi.json")):
        Store.create(store)
    _open_store(store).pseudonymizer()


def settings(store: str, run: Optional[str] = None) -> Dict[str, Any]:
    """The ``hooks`` settings that make Claude Code call this adapter, to merge into
    ``.claude/settings.json`` (project) or ``~/.claude/settings.json``. The command
    is this Python interpreter, so it works without ``vrsi`` on ``PATH``."""
    args = ["-m", "vrsi", "hook", "claude-code", os.path.abspath(store)]
    if run:
        args += ["--run", run]
    handler = {"type": "command", "command": sys.executable, "args": args, "async": True}
    hooks: Dict[str, Any] = {name: [{"matcher": "*", "hooks": [handler]}] for name in EVENTS}
    for name in FLUSH_EVENTS:
        hooks[name] = [{"hooks": [handler]}]
    return {"hooks": hooks}


def main(store: str, run: Optional[str] = None, stdin: Any = None) -> int:
    """Body of ``vrsi hook claude-code``: read one event from standard input and handle
    it. Always returns 0 and prints nothing, so that it cannot affect Claude Code."""
    name = "?"
    try:
        raw = (stdin if stdin is not None else sys.stdin.buffer).read()
        event = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        if isinstance(event, dict):
            name = str(event.get("hook_event_name"))[:64]
        if name in FLUSH_EVENTS:
            skipped = flush(store, run)["skipped"]
            if skipped:
                _note_error(store, name, "%d-spool-entries-skipped" % skipped)
        else:
            spool_event(event, store, run)
    except Exception as exc:  # a hook must never fail the agent's tool call; the error is noted in the store
        _note_error(store, name, type(exc).__name__)
    return 0


def _note_error(store: str, event_name: str, what: str) -> None:
    """One line per failed hook call: time, event name, exception class. No message
    text, which could quote the tool input. The file is in the store, or beside the
    path when no store is there (a file inside would stop the store being created)."""
    is_store = os.path.exists(os.path.join(store, "vrsi.json"))
    path = os.path.join(store, ERROR_LOG) if is_store else store.rstrip("/\\") + "." + ERROR_LOG
    line = "%s\t%s\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                             re.sub(r"[^A-Za-z0-9_.-]", "_", event_name), what)
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        pass  # nowhere to write: nothing more can be done without disturbing Claude Code
