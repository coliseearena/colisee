"""English first, French on demand.

`T("English", "Français")` returns the text in the current language:
- HTTP requests: the `X-Colisee-Lang` header (sent by the web UI toggle), else `Accept-Language`;
- CLI: English unless `COLISEE_LANG=fr` is set.

Stored identifiers (statuses, modes, categories, outcomes) stay as they are in the database; only
what people read is translated.
"""

from __future__ import annotations

import contextvars
import os

_lang: contextvars.ContextVar[str | None] = contextvars.ContextVar("colisee_lang", default=None)


def lang() -> str:
    v = _lang.get() or os.environ.get("COLISEE_LANG", "en")
    return "fr" if v.lower().startswith("fr") else "en"


def set_lang(value: str | None) -> contextvars.Token:
    return _lang.set(value)


def T(en: str, fr: str) -> str:  # noqa: N802 - court et lisible aux points d'appel
    return fr if lang() == "fr" else en


def from_headers(headers) -> str | None:
    v = headers.get("x-colisee-lang")
    if v:
        return v
    al = headers.get("accept-language", "")
    return "fr" if al.lower().startswith("fr") else None


# Labels of stored identifiers.
CATEGORY_LABELS = {
    "general": ("General", "Général"),
    "code": ("Code", "Code"),
    "resume": ("Summaries", "Résumé"),
    "francais": ("French", "Français"),
    "outils": ("Tool calling", "Outils"),
}
STATUS_LABELS = {
    "en_attente": ("queued", "en attente"),
    "en_cours": ("running", "en cours"),
    "termine": ("done", "terminé"),
    "annule": ("cancelled", "annulé"),
    "erreur": ("error", "erreur"),
    "interrompu": ("interrupted", "interrompu"),
}
MODE_LABELS = {"relais": ("relay", "relais"), "parallele": ("parallel", "parallèle")}

# English names accepted on input, mapped to stored identifiers.
MODE_ALIASES = {"relay": "relais", "parallel": "parallele", "auto": "auto"}
CATEGORY_ALIASES = {"summary": "resume", "french": "francais", "tools": "outils"}
OUTCOME_ALIASES = {
    "tie": "egalite",
    "=": "egalite",
    "egalite": "egalite",
    "bad": "tous_mauvais",
    "mauvais": "tous_mauvais",
    "all_bad": "tous_mauvais",
}


def label(table: dict, key: str | None) -> str:
    pair = table.get(key or "")
    return T(*pair) if pair else (key or "—")
