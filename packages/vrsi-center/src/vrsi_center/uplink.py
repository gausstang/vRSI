"""Send the metrics of a store from a sub-node to a centre node.

What is sent is the metrics table (:mod:`vrsi.metrics`) as CSV and nothing else:
``POST /api/v1/metrics`` over the encrypted link (:mod:`vrsi_center.link`). It is
off unless started (``vrsi-center uplink``), and it goes only to the address given there.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import threading
from typing import Any, Callable, List, Optional

from vrsi.metrics import MIN_INTERVAL, to_csv
from vrsi.metrics.snapshot import snapshot

from .link import pinned

__all__ = ["send", "run", "on_this_machine", "UplinkError", "PATH"]

PATH = "/api/v1/metrics"
_TIMEOUT = 15


class UplinkError(Exception):
    """The table did not reach the centre node."""


def on_this_machine(host: str) -> bool:
    """True when *host* is a loopback name or address. A centre node must not share the
    sub-node's container, so the sub-node does not send to itself."""
    try:
        found = socket.getaddrinfo(host, None)
    except OSError:
        return False  # not resolvable: the connection will say so
    return any(ipaddress.ip_address(str(info[4][0]).split("%")[0]).is_loopback for info in found)


def send(text: str, host: str, port: int, context: Any, center: List[bytes]) -> None:
    """Post the CSV table *text*. *center* is the pinned certificate of the centre
    (:func:`vrsi_center.link.certificates`). Raises :class:`UplinkError`."""
    if on_this_machine(host):
        raise UplinkError("%s is this machine: the centre node must run in another container or machine" % host)
    conn = http.client.HTTPSConnection(host, port, context=context, timeout=_TIMEOUT)
    try:
        conn.connect()
        if pinned(conn.sock, center) is None:
            raise UplinkError("the centre showed another certificate than the pinned one")
        conn.request("POST", PATH, body=text.encode("utf-8"), headers={"Content-Type": "text/csv; charset=utf-8"})
        answer = conn.getresponse()
        detail = answer.read(200).decode("utf-8", "replace").strip()
        if answer.status != 204:
            raise UplinkError("the centre answered %d: %s" % (answer.status, detail))
    except (OSError, http.client.HTTPException) as exc:
        raise UplinkError("%s: %s" % (type(exc).__name__, exc)) from None
    finally:
        conn.close()


def run(store: Any, host: str, port: int, context: Any, center: List[bytes], interval: float = 30,
        once: bool = False, library: Optional[str] = None,
        report: Callable[[bool, str], None] = lambda ok, detail: None,
        stop: Optional[threading.Event] = None) -> int:
    """Send the store's metrics every *interval* seconds until *stop* is set (or once).

    A table goes out every time, changed or not, so the centre sees that the sub-node
    is alive. *report* is called with ``(True, "")`` when sending starts to work and with
    ``(False, reason)`` when it starts to fail, not once per table. Returns the number of
    tables that arrived.
    """
    stop = stop or threading.Event()
    sent = 0
    state: Optional[str] = None
    while True:
        try:
            send(to_csv(snapshot(store, library)["rows"]), host, port, context, center)
            sent, now = sent + 1, ""
        except UplinkError as exc:
            now = str(exc)
        if now != state:
            state = now
            report(not now, now)
        if once or stop.wait(max(interval, MIN_INTERVAL)):
            return sent
