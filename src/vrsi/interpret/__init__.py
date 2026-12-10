"""vRSI's interpretation of recorded facts: evidence levels E0-E4.

Not part of the recorded data and not needed to record, verify or show it. It is
loaded only when asked for: ``Recorder(interpret=True)``, :meth:`vrsi.Recorder.evidence`,
``vrsi evidence`` and ``--interpret`` on the command line.
"""

from .evidence import LEVELS, Evidence, evidence_for

__all__ = ["Evidence", "evidence_for", "LEVELS"]
