# -*- coding: utf-8 -*-
"""
JARVIS v13 Formatters — Multi-format output plugins.
"""

from __future__ import annotations

# Lazy availability flags — try/except with OSError catch for Windows DLL issues
try:
    import weasyprint
    _HAS_WEASYPRINT = True
except (ImportError, OSError):
    _HAS_WEASYPRINT = False

try:
    import jinja2
    _HAS_JINJA = True
except ImportError:
    _HAS_JINJA = False

try:
    import openpyxl
    _HAS_OPENPYXL = True
except ImportError:
    _HAS_OPENPYXL = False

try:
    import pandas
    _HAS_PANDAS = True
except ImportError:
    _HAS_PANDAS = False


def get_formatter_status() -> dict[str, bool]:
    """Return availability of each formatter backend."""
    return {
        "pdf": _HAS_WEASYPRINT,
        "html": _HAS_JINJA,
        "spreadsheet": _HAS_OPENPYXL or _HAS_PANDAS,
        "code": True,  # stdlib only
    }
