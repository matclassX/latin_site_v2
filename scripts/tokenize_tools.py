# /Users/mat/Desktop/latin_site_v2/scripts/tokenize_tools.py
# Tokenisation canonique — Contrat V1-A
# - quotes ' = tokens distincts
# - ponctuation séparée
# - enclitiques non splittées
#
# API exposée (pour seed.py et autres scripts):
#   - normalize_token(line: str) -> str
#   - tokenize_phrase(line: str) -> list[str]
# API bas niveau (si besoin):
#   - Token (dataclass)
#   - normalize_line(line: str) -> str
#   - tokenize_line_v1a(line: str) -> list[Token]
#   - tokenize_verses_v1a(verses: list[str]) -> list[list[Token]]
#   - render_tokens_v1a(tokens: list[Token]) -> str

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List

# Ponctuation isolée (tokens dédiés)
_PUNCT = set([",", ".", ";", ":", "?", "!", "(", ")", "[", "]", "{", "}", "…"])
_QUOTE = "'"


@dataclass(frozen=True)
class Token:
    kind: str   # "WORD" | "PUNCT" | "QUOTE"
    text: str


def normalize_line(line: str) -> str:
    """
    Normalisation minimale, déterministe.
    - tabs -> espace
    - espaces multiples -> 1 espace
    - trim
    - apostrophe typographique ’ -> '
    """
    if line is None:
        return ""
    s = line.replace("\t", " ").replace("’", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def tokenize_line_v1a(line: str) -> List[Token]:
    """
    Contrat V1-A:
    - 1) normalisation (voir normalize_line)
    - 2) découpe caractère par caractère
    - 3) séparation stricte:
         * espaces = séparateurs
         * ponctuation (,_PUNCT) = tokens dédiés
         * quote ' (ASCII) = token dédié
         * reste = WORD (y compris lettres, chiffres, tiret interne, etc.)
    - enclitiques (longeque) : restent dans WORD (aucun split)
    """
    s = normalize_line(line)
    out: List[Token] = []
    buf: List[str] = []

    def flush_word() -> None:
        nonlocal buf
        if buf:
            out.append(Token(kind="WORD", text="".join(buf)))
            buf = []

    for ch in s:
        if ch == " ":
            flush_word()
            continue

        if ch == _QUOTE:
            flush_word()
            out.append(Token(kind="QUOTE", text=ch))
            continue

        if ch in _PUNCT:
            flush_word()
            out.append(Token(kind="PUNCT", text=ch))
            continue

        # tout le reste va dans WORD
        buf.append(ch)

    flush_word()
    return out


def tokenize_verses_v1a(verses: List[str]) -> List[List[Token]]:
    return [tokenize_line_v1a(v) for v in verses]


def render_tokens_v1a(tokens: List[Token]) -> str:
    """
    Re-rendu lisible (pour debug) :
    - WORD et QUOTE séparés par espaces selon règles simples
    - PUNCT collée au token précédent (pas d’espace avant), sauf si début de ligne
    - QUOTE collée au token précédent (pas d’espace avant).
      (NB: ceci est un rendu de debug, pas une règle de reconstruction canonique.)
    """
    parts: List[str] = []

    def last_char() -> str:
        return parts[-1][-1] if parts else ""

    for t in tokens:
        if t.kind == "PUNCT":
            if not parts:
                parts.append(t.text)
            else:
                parts[-1] = parts[-1] + t.text
            continue

        if t.kind == "QUOTE":
            if not parts:
                parts.append(t.text)
            else:
                parts[-1] = parts[-1] + t.text
            continue

        # WORD
        if not parts:
            parts.append(t.text)
            continue

        # si le dernier char est une quote collée, on colle le mot
        if last_char() == _QUOTE:
            parts[-1] = parts[-1] + t.text
        else:
            parts.append(" " + t.text)

    return "".join(parts).strip()


# =========================================================
# API "simple" (utilisée par seed.py / ref_tool)
# =========================================================
def normalize_token(s: str) -> str:
    """
    Alias stable pour normaliser une "ligne/phrase" avant tokenisation.
    (Nom conservé pour compatibilité avec seed.py.)
    """
    return normalize_line(s)


def tokenize_phrase(s: str) -> list[str]:
    """
    Tokenise une phrase et renvoie directement une liste de strings (text),
    compatible avec seed.py (WORD/PUNCT/QUOTE inclus).
    """
    return [t.text for t in tokenize_line_v1a(s)]
