"""The centre node: one page for the metrics of many sub-nodes.

A sub-node (``vrsi-center uplink``) sends the metrics table of its store over the
encrypted link; the centre keeps the latest table of every store and shows them
to a logged-in user. The centre holds numbers only. It has no code that opens a
store or a log file, and it refuses a sub-node that runs in its own container.

This package is installed separately from ``vrsi`` (``pip install vrsi-center``): it
holds the only code of vRSI that listens on the network beyond this machine
(:mod:`.server`) and the only code that connects to another machine (:mod:`.uplink`).
"""

from ._version import __version__
from .server import make_center, serve
from .tables import Tables

__all__ = ["make_center", "serve", "Tables", "__version__"]
