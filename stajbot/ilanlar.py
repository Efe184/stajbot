"""İş alarmı maillerinden ilan listesi.

İş siteleri (Kariyer.net vb.) kullanıcının kurduğu "iş alarmı" ile yeni ilanları e-postayla yollar.
Gelen kutusu taraması bu mailleri de ``email_messages`` tablosuna yazar; bu modül onların HTML gövdesindeki
ilan bağlantılarını ayıklar, etkin alan profilinin unvan desenine ve hedef şehirlere göre puanlar ve
daha önce görülenleri eler. Siteye hiçbir istek gönderilmez; başvuruyu kullanıcı kendisi yapar.

Durumlar (``basvuruldu`` / ``gec``) ``data/ilanlar.json`` dosyasında tutulur; veritabanı şeması değişmez.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .enums import Direction, ascii_fold
from .models import EmailMessage
from .profiles import get_profile
from .utils import now_utc

STATES = ("basvuruldu", "gec")
# İlan sayfası bağlantısı (yönlendirme parametresinin içinde de olabilir)
_POSTING_URL_RE = re.compile(r"/is-ilani/|/job/|/jobs/view/|/viewjob", re.I)
# İlan olmayan bağlantı metinleri
_SKIP_TEXT_RE = re.compile(
    r"^(?:tum ilanlar|ilanlari gor|tumunu gor|hemen basvur|basvur|ilana git|ilani incele|incele|detay|devamini gor"
    r"|buraya tiklayin|tiklayin|abonelikten cik|alarmi duzenle|ayarlar|gizlilik|yardim|giris yap|uygulamayi indir)\b"
)
_WS_RE = re.compile(r"\s+")


@dataclass
class Posting:
    key: str
    title: str
    detail: str
    url: str
    sender: str
    received_at: datetime | None
    role_match: bool = False
    city: str | None = None
    state: str | None = None

    @property
    def score(self) -> int:
        return (2 if self.role_match else 0) + (1 if self.city else 0)


class _Anchors(HTMLParser):
    """HTML'deki bağlantıları sırayla toplar: (href, bağlantı metni, bağlantıdan sonraki metin)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[list[str]] = []
        self._in_a = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self._skip += 1
        elif tag == "a":
            self.items.append([dict(attrs).get("href") or "", "", ""])
            self._in_a = True
        elif tag in ("br", "td", "tr", "p", "div", "li") and self.items and not self._in_a:
            self.items[-1][2] += " · "

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a":
            self._in_a = False

    def handle_data(self, data):
        if self._skip or not self.items:
            return
        self.items[-1][1 if self._in_a else 2] += data


def _clean(text: str) -> str:
    text = _WS_RE.sub(" ", unescape(text or "")).strip()
    text = re.sub(r"(?:\s*·\s*)+", " · ", text)
    return text.strip(" ·")


def _target_url(href: str) -> str:
    """Tıklama izleme bağlantısının içindeki asıl adresi çıkarır; yoksa bağlantının kendisini döner."""
    href = unescape(href or "").strip()
    if _POSTING_URL_RE.search(urlsplit(href).path):
        return href
    for _, value in parse_qsl(urlsplit(href).query):
        value = unquote(value)
        if value.startswith("http") and _POSTING_URL_RE.search(value):
            return value
    return href


def _find_city(folded: str, cities: list[str]) -> str | None:
    for city in cities:
        if re.search(r"(?<![a-z])" + re.escape(ascii_fold(city)) + r"(?![a-z])", folded):
            return city
    return None


def extract_postings(html: str | None, *, sender: str = "", received_at: datetime | None = None) -> list[Posting]:
    """Bir alarm mailinin HTML gövdesinden ilanları çıkarır.

    Bir bağlantı, adresi ilan sayfasına gidiyorsa ya da metni profilin unvan desenine uyuyorsa ilandır.
    Şirket ve şehir için mailin düzeni bilinmediğinden bağlantıdan sonraki metin ``detail`` olarak saklanır.
    """
    if not html:
        return []
    parser = _Anchors()
    try:
        parser.feed(html)
    except Exception:  # noqa: BLE001 - bozuk HTML: o ana kadar toplananla devam
        pass
    profile = get_profile()
    cities = list(get_settings().target_cities)
    out: dict[str, Posting] = {}
    for href, text, tail in parser.items:
        title = _clean(text)
        folded = ascii_fold(title)
        if not (4 <= len(title) <= 140) or _SKIP_TEXT_RE.match(folded) or href.startswith(("mailto:", "tel:", "#")):
            continue
        url = _target_url(href)
        role = bool(profile.posting_re.search(folded))
        if not role and not _POSTING_URL_RE.search(url):
            continue
        detail = _clean(tail)[:160]
        key = hashlib.sha1(f"{folded}|{ascii_fold(detail)[:60]}".encode()).hexdigest()[:6]
        if key in out:
            continue
        out[key] = Posting(
            key=key, title=title, detail=detail, url=url, sender=sender, received_at=received_at,
            role_match=role, city=_find_city(ascii_fold(f"{title} {detail}"), cities),
        )
    return list(out.values())


# --- durum dosyası -----------------------------------------------------------------

def _state_path() -> Path:
    return get_settings().abs_data_dir / "ilanlar.json"


def load_states() -> dict[str, str]:
    p = _state_path()
    if not p.exists():
        return {}
    return {str(k): str(v) for k, v in json.loads(p.read_text(encoding="utf-8")).items()}


def mark(keys: list[str], state: str) -> int:
    """İlanları 'basvuruldu' ya da 'gec' olarak işaretler; kaç kayıt değiştiğini döner."""
    if state not in STATES:
        raise ValueError(f"Durum şunlardan biri olmalı: {', '.join(STATES)}")
    states = load_states()
    changed = 0
    for k in keys:
        k = k.strip().lower()
        if k and states.get(k) != state:
            states[k] = state
            changed += 1
    p = _state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(states, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return changed


# --- liste -------------------------------------------------------------------------

def alert_senders() -> tuple[str, ...]:
    return tuple(s.strip().lower() for s in get_settings().job_alert_senders.split(",") if s.strip())


def list_postings(session: Session, *, days: int = 14, include_done: bool = False) -> list[Posting]:
    """Son ``days`` gündeki alarm maillerinden ilanlar: puana, sonra tarihe göre (yeniden eskiye)."""
    senders = alert_senders()
    since = now_utc() - timedelta(days=days)
    stmt = (
        select(EmailMessage)
        .where(EmailMessage.direction == Direction.inbound, EmailMessage.body_html.is_not(None), EmailMessage.received_at >= since)
        .order_by(EmailMessage.received_at.desc(), EmailMessage.id.desc())
    )
    states = load_states()
    seen: dict[str, Posting] = {}
    for msg in session.scalars(stmt):
        domain = (msg.from_addr or "").rsplit("@", 1)[-1].lower()
        if not any(domain == s or domain.endswith("." + s) for s in senders):
            continue
        for p in extract_postings(msg.body_html, sender=domain, received_at=msg.received_at):
            if p.key in seen:
                continue
            p.state = states.get(p.key)
            seen[p.key] = p
    rows = [p for p in seen.values() if include_done or p.state is None]
    rows.sort(key=lambda p: (-p.score, -(p.received_at.timestamp() if p.received_at else 0)))
    return rows
