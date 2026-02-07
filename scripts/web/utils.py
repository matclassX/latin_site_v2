# latin_site_v2/scripts/web/utils.py
from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any, Optional

_PUNCT_ONLY = re.compile(r"[^\w\s]", re.UNICODE)


def ns(row: Any | None) -> Optional[SimpleNamespace]:
    if not row:
        return None
    return SimpleNamespace(**dict(row))


def strip_accents_basic(s: str) -> str:
    return (
        (s or "")
        .replace("é", "e").replace("è", "e").replace("ê", "e")
        .replace("à", "a").replace("ù", "u")
        .replace("î", "i").replace("ï", "i")
        .replace("ô", "o").replace("ç", "c")
    )


def norm_cat(s: Optional[str]) -> str:
    v = (s or "").strip().lower()
    v = strip_accents_basic(v)
    if v == "préposition":
        v = "preposition"
    return v


def cat_is_empty_or_unknown(s: Optional[str]) -> bool:
    v = norm_cat(s)
    return (not v) or (v == "inconnu")


def norm(s: Optional[str]) -> str:
    return (s or "").strip().lower()


def is_punct_token(mot: str) -> bool:
    return bool(_PUNCT_ONLY.fullmatch(mot or ""))


def underline_from_overall(state_class: str) -> str:
    if state_class == "token-ok":
        return "is-ok"
    if state_class == "token-wrong":
        return "is-wrong"
    return "is-empty"
