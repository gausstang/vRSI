"""What the centre node holds: the latest metrics table of every store of every sub-node.

One CSV file per store, ``<directory>/metrics/<node>/<store>.csv``, exactly as the
sub-node sent it (after the check of :func:`vrsi.metrics.from_csv`); the file's
time is when it arrived. Deleting a node's folder erases what the centre holds of it.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, Iterable, List, Tuple

from vrsi.metrics import TableError, from_csv

__all__ = ["Tables", "TooManyStores", "MAX_STORES"]

#: Stores one sub-node may have tables of; a further one is refused until a file is deleted.
MAX_STORES = 64


class TooManyStores(Exception):
    """The sub-node already has :data:`MAX_STORES` stores at the centre."""


class Tables:
    def __init__(self, directory: str, nodes: Iterable[str]) -> None:
        """Load what *directory* holds of the sub-nodes named *nodes*."""
        self.root = os.path.join(directory, "metrics")
        self._lock = threading.Lock()
        self._held: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._arrived: Dict[Tuple[str, str], float] = {}  # when a table last came in, since this start
        for node in sorted(nodes):
            folder = os.path.join(self.root, node)
            for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
                path = os.path.join(folder, name)
                try:
                    with open(path, encoding="utf-8", newline="") as fh:
                        rows = from_csv(fh.read())
                except (OSError, UnicodeDecodeError, TableError):
                    continue  # not a table the centre wrote: left alone, not shown
                if name == rows[0]["store"] + ".csv":
                    self._held[(node, rows[0]["store"])] = self._entry(node, rows, os.path.getmtime(path))

    @staticmethod
    def _entry(node: str, rows: List[Dict[str, Any]], received: float) -> Dict[str, Any]:
        return {"node": node, "store": rows[0]["store"], "snapshot": rows[0]["snapshot"],
                "received": int(received), "rows": rows}

    def put(self, node: str, text: str, min_seconds: float = 0) -> bool:
        """Keep the table *text* (CSV) as the latest of its store on *node*.

        Returns False, keeping nothing, when the last table of that store arrived less
        than *min_seconds* ago. Raises :class:`vrsi.metrics.TableError` when the text is
        not a metrics table and :class:`TooManyStores` when it is of a new store and
        *node* already has :data:`MAX_STORES`.
        """
        rows = from_csv(text)
        key = (node, rows[0]["store"])
        folder = os.path.join(self.root, node)
        path = os.path.join(folder, key[1] + ".csv")
        with self._lock:
            now = time.time()
            if key in self._held:
                if now - self._arrived.get(key, 0) < min_seconds:
                    return False
            elif sum(1 for held in self._held if held[0] == node) >= MAX_STORES:
                raise TooManyStores("%s already has %d stores here" % (node, MAX_STORES))
            os.makedirs(folder, mode=0o700, exist_ok=True)
            # readable by the owner only, like the accounts and the keys beside it
            fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            os.replace(path + ".new", path)
            self._held[key] = self._entry(node, rows, now)
            self._arrived[key] = now
        return True

    def all(self) -> List[Dict[str, Any]]:
        """Every held table, by node and store: ``{"node", "store", "snapshot", "received", "rows"}``."""
        with self._lock:
            return [self._held[key] for key in sorted(self._held)]
