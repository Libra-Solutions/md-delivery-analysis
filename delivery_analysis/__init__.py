"""Delivery analytics: connector-agnostic ingest, store, and app."""

__version__ = "0.1.0"

import logging as _logging

# Library default: no output unless the server configures it (see delivery_analysis.logs).
_logging.getLogger(__name__).addHandler(_logging.NullHandler())
