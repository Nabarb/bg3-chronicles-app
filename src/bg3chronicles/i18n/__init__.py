"""Catalogs for the text Python shows itself: the CLI now, exports and job texts later (ADR-009).

``en.json`` is the reference: ``it.json`` must have the same keys and the same ``{placeholders}``
(``tests/unit/test_i18n.py``). The GUI has its own catalogs (``frontend/messages``): the API
returns codes, never sentences. Dates and numbers go through Babel.
"""

from __future__ import annotations

import ctypes
import datetime
import json
import locale as _locale
import os
import sys
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any, Literal

from babel.dates import format_date as _format_date
from babel.dates import format_datetime as _format_datetime
from babel.numbers import format_decimal

Locale = Literal["en", "it"]
LOCALES: tuple[Locale, ...] = ("en", "it")
BASE: Locale = "en"
_HERE = Path(__file__).resolve().parent
_LANG_ITALIAN = 0x10  # primary language id in a Windows LANGID


@cache
def catalog(locale: Locale) -> dict[str, str]:
    data: dict[str, str] = json.loads((_HERE / f"{locale}.json").read_text(encoding="utf-8"))
    return data


def t(key: str, locale: Locale = BASE, **params: Any) -> str:
    """The text of ``key`` in ``locale`` (English if missing there, the key itself if missing
    everywhere), with ``{name}`` replaced by ``params["name"]``."""
    text = catalog(locale).get(key) or catalog(BASE).get(key) or key
    for name, value in params.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def normalize(tag: str | None) -> Locale | None:
    """``it_IT.UTF-8``, ``it-CH``, ``Italian_Italy`` -> ``it``; unknown languages -> ``None``."""
    if not tag:
        return None
    head = tag.replace("-", "_").split("_")[0].split(".")[0].lower()
    if head in ("it", "italian", "italiano"):
        return "it"
    if head in ("en", "english"):
        return "en"
    return None


def _windows_ui_language() -> int | None:
    if sys.platform != "win32":
        return None
    try:
        return int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    except (AttributeError, OSError):
        return None


def system_language(env: Mapping[str, str] = os.environ, langid: int | None = None) -> Locale:
    """The language to propose (architecture: Italian if Windows is in Italian, else English).

    On Windows the display language of the user (``GetUserDefaultUILanguage``); elsewhere the
    usual ``LC_ALL``/``LC_MESSAGES``/``LANG`` variables, then the C library's locale.
    """
    lid = langid if langid is not None else _windows_ui_language()
    if lid is not None:
        return "it" if lid & 0x3FF == _LANG_ITALIAN else "en"
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if found := normalize(env.get(var)):
            return found
    return normalize(_locale.getlocale()[0]) or BASE


def format_date(value: datetime.date, locale: Locale, fmt: str = "medium") -> str:
    return str(_format_date(value, format=fmt, locale=locale))


def format_datetime(value: datetime.datetime, locale: Locale, fmt: str = "medium") -> str:
    return str(_format_datetime(value, format=fmt, locale=locale))


def format_number(value: float, locale: Locale) -> str:
    return str(format_decimal(value, locale=locale))
