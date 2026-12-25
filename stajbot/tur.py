"""Gönderim turu: aday seçimi -> (ajanların site doğrulaması + paragrafı) -> taslak -> onay.

Bir turun bütün dosyaları ``data/turlar/<ad>/`` klasöründe durur:

- ``cand.json``            seçilen bütün adaylar
- ``g_1.json`` ...         ajanlara dağıtılan gruplar (adayların bölünmüş hali)
- ``out_N.json``           ajan çıktısı: ``{"<id>": {"name", "template", "paragraph", "email"?}}``
- ``flags_N.json``         ajan çıktısı: ``{"<id>": "sorun notu"}`` (sorun yoksa ``{}``)
- ``final.json``           taslağa dönüşen kayıtlar
- ``send_ids.txt``         üretilen taslakların mesaj id'leri

``data/turlar/haric.json`` elle hariç tutulan şirket id'lerinin listesidir. Herhangi bir turda flag alan
şirket sonraki turlarda aday olmaz. Ayrıntılı akış: ``docs/TUR_AKISI.md``.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import services
from .config import get_settings
from .enums import AppStatus, Actor, Direction, EventType, MailStatus, ReviewStatus, is_target_city, normalize_city
from .log import get_logger
from .mail import compose
from .models import Company, EmailMessage

log = get_logger(__name__)

# Başvuru için uygun olmayan posta kutuları (satış, destek, muhasebe ...) ve KEP adresleri
BAD_LOCAL_RE = re.compile(
    r"^(satis|sales|destek|support|marketing|pazarlama|muhasebe|finans|accounting|siparis|order|noreply|no-reply|kvkk|abuse|webmaster)\b"
)
HR_LOCAL_RE = re.compile(r"^(hr|ik|kariyer|career|careers|insankaynaklari|insan\.kaynaklari|jobs|staj|intern|recruit)")
INFO_LOCAL_RE = re.compile(r"^(info|bilgi|iletisim|contact|hello|merhaba)")
_SKIP_DOMAIN_SUFFIXES = (".edu.tr", ".gov.tr", ".k12.tr")
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def tour_dir(name: str, *, create: bool = False) -> Path:
    if not _NAME_RE.match(name or ""):
        raise ValueError(f"Tur adı yalnızca harf, rakam, '-' ve '_' içerebilir: {name!r}")
    d = get_settings().abs_data_dir / "turlar" / name
    if create:
        d.mkdir(parents=True, exist_ok=True)
    elif not d.is_dir():
        raise ValueError(f"Tur klasörü yok: {d} (önce 'tur-sec {name}')")
    return d


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def excluded_ids() -> set[int]:
    """Önceki turlarda flag alanlar + ``data/turlar/haric.json`` içindeki id'ler."""
    root = get_settings().abs_data_dir / "turlar"
    out: set[int] = set()
    if not root.is_dir():
        return out
    for f in root.glob("*/flags_*.json"):
        try:
            out |= {int(k) for k in _read_json(f)}
        except (ValueError, OSError) as e:
            log.warning("Flag dosyası okunamadı (%s): %s", f, e)
    manual = root / "haric.json"
    if manual.exists():
        out |= {int(x) for x in _read_json(manual)}
    return out


def choose_email(company: Company) -> tuple[str | None, list[str]]:
    """Şirketin kendi alan adındaki adreslerden başvuru için en uygununu seçer: İK > genel (info@)."""
    domain = (company.domain or "").lower().removeprefix("www.")
    good = []
    for ct in sorted(company.contacts, key=lambda c: (not c.is_primary, c.priority)):
        e = (ct.email or "").lower()
        if "@" not in e or "kep.tr" in e:
            continue
        local, dom = e.split("@", 1)
        if BAD_LOCAL_RE.match(local) or not dom.endswith(domain):
            continue
        if e not in good:
            good.append(e)
    hr = [e for e in good if HR_LOCAL_RE.match(e)]
    info = [e for e in good if INFO_LOCAL_RE.match(e)]
    return (hr or info or [None])[0], good


def pick_candidates(session: Session, *, limit: int = 60, name_filter: str | None = None) -> list[dict]:
    """Henüz mail atılmamış, hedef şehirdeki, başvuruya uygun adresi olan şirketler (puana göre)."""
    settings = get_settings()
    cities = list(settings.target_cities)
    excl = excluded_ids()
    rx = re.compile(name_filter, re.I) if name_filter else None
    mailed_addr_domains = {
        a.split("@")[-1].lower()
        for (a,) in session.execute(select(EmailMessage.to_addr).where(EmailMessage.direction == Direction.outbound, EmailMessage.to_addr.is_not(None)))
    }
    mailed_company_ids = set(session.scalars(select(EmailMessage.company_id).where(EmailMessage.direction == Direction.outbound)))
    mailed_domains = mailed_addr_domains | {
        (d or "").lower() for (d,) in session.execute(select(Company.domain).where(Company.id.in_(mailed_company_ids))) if d
    }
    stmt = (
        select(Company)
        .where(Company.status == AppStatus.found, Company.blacklisted.is_(False), Company.website.is_not(None))
        .order_by(Company.score.desc(), Company.id)
    )
    out: list[dict] = []
    for co in session.scalars(stmt):
        if len(out) >= limit:
            break
        domain = (co.domain or "").lower()
        if co.id in excl or co.id in mailed_company_ids or not domain or domain in mailed_domains:
            continue
        if domain.endswith(_SKIP_DOMAIN_SUFFIXES) or not is_target_city(normalize_city(co.city), cities):
            continue
        haystack = f"{co.name} {co.sector or ''} {co.teknopark_name or ''} {co.district or ''} {' '.join(co.tags or [])} {co.description or ''}"
        if rx and not rx.search(haystack):
            continue
        email, good = choose_email(co)
        if not email:
            continue
        out.append({
            "id": co.id, "name": co.name, "city": co.city, "district": co.district, "score": co.score, "sector": co.sector,
            "tp": co.teknopark_name, "web": co.website, "email": email, "all_emails": good,
        })
    return out


def write_groups(name: str, candidates: list[dict], groups: int) -> list[Path]:
    d = tour_dir(name, create=True)
    for old in d.glob("g_*.json"):
        old.unlink()
    _write_json(d / "cand.json", candidates)
    groups = max(1, min(groups, len(candidates) or 1))
    paths = []
    for i in range(groups):
        p = d / f"g_{i + 1}.json"
        _write_json(p, candidates[i::groups])
        paths.append(p)
    return paths


@dataclass
class TourState:
    candidates: dict[int, dict] = field(default_factory=dict)
    paragraphs: dict[int, dict] = field(default_factory=dict)
    flags: dict[int, str] = field(default_factory=dict)


def load_tour(name: str) -> TourState:
    d = tour_dir(name)
    st = TourState()
    for f in sorted(d.glob("g_*.json")):
        st.candidates.update({int(x["id"]): x for x in _read_json(f)})
    for f in sorted(d.glob("out_*.json")):
        st.paragraphs.update({int(k): v for k, v in _read_json(f).items()})
    for f in sorted(d.glob("flags_*.json")):
        st.flags.update({int(k): str(v) for k, v in _read_json(f).items()})
    return st


@dataclass
class ApplyRow:
    company_id: int
    message_id: int | None
    name: str
    template: str | None
    to_addr: str | None
    error: str | None = None


def apply_tour(session: Session, name: str, *, include: set[int] | None = None, limit: int | None = None) -> list[ApplyRow]:
    """Ajan çıktılarından taslak üretir. Flag'li şirketler yalnızca ``include`` ile verilirse alınır.

    Taslaklar ONAYLANMAZ; ``approve_tour`` kullanıcı listeyi onayladıktan sonra çağrılır.
    """
    st = load_tour(name)
    include = include or set()
    keep = [cid for cid, p in st.paragraphs.items() if (p.get("paragraph") or "").strip() and (cid not in st.flags or cid in include)]
    if limit:
        keep = keep[:limit]
    templates = set(compose.available_templates()) - {"followup"}
    rows: list[ApplyRow] = []
    final: dict[str, dict] = {}
    for cid in keep:
        p = st.paragraphs[cid]
        co = session.get(Company, cid)
        if co is None:
            rows.append(ApplyRow(cid, None, p.get("name") or "?", None, None, "şirket veritabanında yok"))
            continue
        if co.status not in (AppStatus.found, AppStatus.ready, AppStatus.drafted):
            rows.append(ApplyRow(cid, None, co.name, None, None, f"durumu '{co.status.value}'; yeni taslak üretilmedi"))
            continue
        email = (p.get("email") or st.candidates.get(cid, {}).get("email") or "").strip().lower()
        contact = services.add_contact(session, co, email, source="tur") if email else co.primary_contact
        if contact is None:
            rows.append(ApplyRow(cid, None, co.name, None, email or None, "geçerli e-posta adresi yok"))
            continue
        services.set_primary_contact(session, co, contact)
        if co.review_status != ReviewStatus.approved:
            services.approve_company(session, co)
        template = p.get("template") if p.get("template") in templates else None
        res = compose.compose_for_company(co, session, template=template, paragraph=p["paragraph"], short_name=(p.get("name") or "").strip() or None)
        if not res.ok:
            rows.append(ApplyRow(cid, None, co.name, None, email, res.error))
            continue
        final[str(cid)] = p
        rows.append(ApplyRow(cid, res.message.id, p.get("name") or co.name, res.template_name, res.message.to_addr))
    d = tour_dir(name)
    _write_json(d / "final.json", final)
    (d / "send_ids.txt").write_text("\n".join(str(r.message_id) for r in rows if r.message_id) + "\n", encoding="utf-8")
    return rows


def tour_message_ids(name: str) -> list[int]:
    f = tour_dir(name) / "send_ids.txt"
    if not f.exists():
        raise ValueError(f"{f} yok (önce 'tur-uygula {name}')")
    return [int(x) for x in f.read_text(encoding="utf-8").split()]


def approve_tour(session: Session, name: str, *, exclude: set[int] | None = None) -> tuple[int, int]:
    """Turun taslaklarını onaylar (gönderim kuyruğuna alır). (onaylanan, atlanan) döner.

    ``exclude``: kullanıcının listeden çıkardığı ŞİRKET id'leri; taslakları 'draft' olarak kalır.
    """
    exclude = exclude or set()
    done = skipped = 0
    for mid in tour_message_ids(name):
        m = session.get(EmailMessage, mid)
        if m is None or m.status != MailStatus.draft or m.company_id in exclude or not (m.to_addr or "").strip():
            skipped += 1
            continue
        m.status = MailStatus.approved
        c = m.company
        if c is not None:
            if c.status == AppStatus.drafted:
                services.change_status(session, c, AppStatus.queued, actor=Actor.user, title=f"Taslak onaylandı ({name}), gönderim kuyruğunda", email_message=m)
            else:
                services.add_event(session, c, EventType.manual, f"Mail taslağı onaylandı ({name})", actor=Actor.user, email_message=m)
        done += 1
    session.flush()
    return done, skipped
