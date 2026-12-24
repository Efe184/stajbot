"""Anahtar kelime eşleştirme (MIMARI.md bölüm 7). Sözlüğün kendisi etkin alan profilinden gelir
(``stajbot/profiles/<ad>/__init__.py``).

Eşleştirme ASCII'ye indirgenmiş, küçük harfli metin üzerinde yapılır (``enums.ascii_fold``).
"""
from __future__ import annotations

import re
from typing import Iterable

from ..enums import ascii_fold
from ..profiles import get_profile

def fold(text: str | None) -> str:
    """Metni eşleştirme için hazırlar: ASCII, küçük harf, tek boşluk."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", ascii_fold(str(text)))


def detect_technologies(text: str | None, *, extra: Iterable[str] | None = None) -> list[str]:
    """Metinde geçen teknolojileri (kanonik adlarla, sözlük sırasında) döner."""
    folded = fold(text)
    if not folded:
        return []
    found = [name for name, rx in get_profile().compiled_tech.items() if rx.search(folded)]
    for e in extra or []:
        if e and e not in found:
            found.append(e)
    return found


def count_matches(text: str | None, patterns: dict[str, re.Pattern[str]] | None = None) -> dict[str, int]:
    folded = fold(text)
    out: dict[str, int] = {}
    for name, rx in (patterns or get_profile().compiled_sector).items():
        n = len(rx.findall(folded)) if folded else 0
        if n:
            out[name] = n
    return out


def detect_sector(text: str | None) -> str | None:
    """En çok eşleşen sektör etiketi; genel etiketler ('Yazılım') yalnızca başka eşleşme yoksa."""
    counts = count_matches(text)
    if not counts:
        return None
    profile = get_profile()
    specific = {k: v for k, v in counts.items() if k not in profile.generic_sectors}
    pool = specific or counts
    order = list(profile.sector_keywords)
    return max(pool.items(), key=lambda kv: (kv[1], -order.index(kv[0])))[0]


def profile_technologies(profile_text: str | None) -> list[str]:
    """Kullanıcının profil metninden teknolojileri çıkarır (puanlamada tech_stack kesişimi için)."""
    return detect_technologies(profile_text)


def __getattr__(name: str):
    """Geriye dönük uyumluluk: ``TECH_KEYWORDS`` / ``SECTOR_KEYWORDS`` etkin profilden okunur."""
    if name == "TECH_KEYWORDS":
        return get_profile().tech_keywords
    if name == "SECTOR_KEYWORDS":
        return get_profile().sector_keywords
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
