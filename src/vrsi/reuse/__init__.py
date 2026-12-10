"""Reuse mode: an RSI loop may ask vRSI about its own recorded data. Off by default.

A recorder in observe mode (the default) never loads this package. It is used only by
``Recorder(mode="reuse", reuse=[...])``, through :attr:`vrsi.Recorder.reuse`.
"""

from .client import Advice, ReuseClient

__all__ = ["ReuseClient", "Advice"]
