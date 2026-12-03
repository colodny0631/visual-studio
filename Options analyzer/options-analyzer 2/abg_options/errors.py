"""Errors the API turns into friendly messages (see api/server.py -> error handlers)."""
from __future__ import annotations


class AnalyzerError(Exception):
    """Base class. ``code`` is sent to the page so it can react (e.g. ask for a new ticker)."""
    code = "error"
    status = 500


class InvalidTicker(AnalyzerError):
    code = "invalid_ticker"
    status = 404


class NoOptions(AnalyzerError):
    code = "no_options"
    status = 404


class DataUnavailable(AnalyzerError):
    """Yahoo didn't answer, timed out or returned something unusable."""
    code = "data_unavailable"
    status = 502


class BadRequest(AnalyzerError):
    code = "bad_request"
    status = 400
