"""gettext setup. ``_()`` always uses the currently active translator."""

from __future__ import annotations

import gettext
import os
from pathlib import Path
from typing import List, Optional

DOMAIN = "snapmark"

_translator: gettext.NullTranslations = gettext.NullTranslations()


def locale_dirs() -> List[str]:
    """Locale directories, source tree first, system directory last."""
    repo_root = Path(__file__).resolve().parent.parent
    return [str(repo_root / "locale"), "/usr/share/locale"]


def _find_translation(languages: Optional[List[str]]) -> gettext.NullTranslations:
    for localedir in locale_dirs():
        try:
            return gettext.translation(DOMAIN, localedir=localedir, languages=languages)
        except OSError:
            continue
    return gettext.NullTranslations()


def setup_i18n(language: str = "auto") -> None:
    """Select the UI language: ``auto`` (environment), ``en`` or ``vi``."""
    global _translator
    if language == "en":
        _translator = gettext.NullTranslations()
    elif language == "auto":
        _translator = _find_translation(None)
    else:
        _translator = _find_translation([language])


def _(message: str) -> str:
    return _translator.gettext(message)
