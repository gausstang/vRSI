"""Templates: how one kind of RSI loop is connected to vRSI and shown.

A template is one sectioned CSV file (:mod:`vrsi.templates.format`). vRSI ships a
few and the user keeps their own in a library directory
(:mod:`vrsi.templates.library`). :func:`attach` sets a run up from a template.
"""

from .alerts import evaluate as evaluate_alerts
from .format import FORMAT, Template, TemplateError, parse
from .library import builtin_ids, default_library, listing, load, load_version, read_file, save, versions, write_file
from .resolve import Attached, attach, resolve
from .values import stage_values, stages_of

__all__ = ["FORMAT", "Template", "TemplateError", "parse", "builtin_ids", "default_library", "listing",
           "load", "load_version", "read_file", "save", "versions", "write_file", "Attached", "attach", "resolve", "stage_values",
           "stages_of", "evaluate_alerts"]
