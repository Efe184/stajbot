"""Tur akışı: aday seçimi, ajan çıktısından taslak, onay."""
from __future__ import annotations

import json

import pytest

from stajbot import services, tur
from stajbot.config import get_settings
from stajbot.enums import AppStatus, Direction, MailStatus, ReviewStatus
from stajbot.models import Company, EmailMessage


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    return tmp_path


def _company(session, name, domain, emails, *, city="İstanbul", score=50):
    c = Company(name=name, domain=domain, website=f"https://{domain}", city=city, score=score)
    session.add(c)
    session.flush()
    for e in emails:
        services.add_contact(session, c, e, source="test")
    session.flush()
    return c


def test_pick_candidates_filters(session, data_dir):
    a = _company(session, "Alfa Otomotiv A.Ş.", "alfa.com.tr", ["satis@alfa.com.tr", "info@alfa.com.tr", "ik@alfa.com.tr"], score=80)
    b = _company(session, "Beta Lojistik", "beta.com", ["info@beta.com"], score=70)
    _company(session, "Yalnız Satış", "satis.com", ["satis@satis.com"])            # uygun adres yok
    _company(session, "Uzak Şehir", "uzak.com", ["info@uzak.com"], city="Van")     # hedef dışı
    _company(session, "Okul", "okul.edu.tr", ["info@okul.edu.tr"])                 # .edu.tr
    sent = _company(session, "Gönderilmiş", "gitti.com", ["info@gitti.com"])
    session.add(EmailMessage(company=sent, direction=Direction.outbound, status=MailStatus.sent, to_addr="info@gitti.com"))
    flagged = _company(session, "Flagli", "flagli.com", ["info@flagli.com"])
    haric = _company(session, "Hariç", "haric.com", ["info@haric.com"])
    session.flush()
    old = data_dir / "turlar" / "eski"
    old.mkdir(parents=True)
    (old / "flags_1.json").write_text(json.dumps({str(flagged.id): "ajans"}), encoding="utf-8")
    (data_dir / "turlar" / "haric.json").write_text(json.dumps([haric.id]), encoding="utf-8")

    cands = tur.pick_candidates(session, limit=10)
    assert [c["id"] for c in cands] == [a.id, b.id]
    assert cands[0]["email"] == "ik@alfa.com.tr" and "satis@alfa.com.tr" not in cands[0]["all_emails"]
    assert [c["id"] for c in tur.pick_candidates(session, limit=10, name_filter="lojistik")] == [b.id]

    paths = tur.write_groups("tur01", cands, groups=5)
    assert len(paths) == 2 and (data_dir / "turlar" / "tur01" / "cand.json").exists()
    with pytest.raises(ValueError):
        tur.tour_dir("../kotu")


def test_apply_and_approve(session, data_dir):
    a = _company(session, "ALFA OTOMOTİV SAN. VE TİC. A.Ş.", "alfa.com.tr", ["info@alfa.com.tr"])
    b = _company(session, "Beta Lojistik", "beta.com", ["info@beta.com"])
    c = _company(session, "Gama Ajans", "gama.com", ["info@gama.com"])
    session.commit()
    tur.write_groups("t1", tur.pick_candidates(session), groups=1)
    d = data_dir / "turlar" / "t1"
    (d / "out_1.json").write_text(json.dumps({
        str(a.id): {"name": "Alfa Otomotiv", "template": "corporate", "paragraph": "Alfa Otomotiv'in üretim hatlarına katkı sunmak istiyorum.", "email": "kariyer@alfa.com.tr"},
        str(b.id): {"name": "Beta", "template": "yok-boyle", "paragraph": "Beta'nın dağıtım ağı ilgimi çekiyor, katkı sunmak isterim."},
        str(c.id): {"name": "Gama", "template": "default", "paragraph": "Gama ile çalışmak isterim, katkı sunmayı hedefliyorum."},
    }, ensure_ascii=False), encoding="utf-8")
    (d / "flags_1.json").write_text(json.dumps({str(c.id): "ajans"}), encoding="utf-8")

    rows = tur.apply_tour(session, "t1")
    assert {r.company_id for r in rows} == {a.id, b.id} and all(r.error is None for r in rows)
    ma = session.get(EmailMessage, next(r.message_id for r in rows if r.company_id == a.id))
    assert ma.status == MailStatus.draft and ma.to_addr == "kariyer@alfa.com.tr" and ma.template_name == "corporate"
    assert "Alfa Otomotiv'in üretim hatlarına" in ma.body_text and "SAN. VE TİC." not in ma.body_text
    assert a.review_status == ReviewStatus.approved and a.status == AppStatus.drafted
    assert next(r for r in rows if r.company_id == b.id).template != "yok-boyle"
    assert len(tur.tour_message_ids("t1")) == 2

    assert tur.approve_tour(session, "t1", exclude={b.id}) == (1, 1)
    assert ma.status == MailStatus.approved and a.status == AppStatus.queued
    assert tur.approve_tour(session, "t1", exclude={b.id}) == (0, 2)  # ikinci kez onaylamaz
    assert c.id in tur.excluded_ids()

    rows2 = tur.apply_tour(session, "t1", include={c.id})
    assert {r.company_id for r in rows2 if not r.error} >= {c.id}


def test_pick_candidates_filter_matches_district_and_tags(session, data_dir):
    a = _company(session, "Hendek Metal A.Ş.", "hendekmetal.com", ["info@hendekmetal.com"], city="Sakarya")
    a.tags = ["osb-hendek"]
    b = _company(session, "Arifiye Plastik", "arifiyeplastik.com", ["info@arifiyeplastik.com"], city="Sakarya")
    b.district = "Arifiye"
    _company(session, "Başka Yer", "baskayer.com", ["info@baskayer.com"], city="Sakarya")
    session.flush()
    assert [c["id"] for c in tur.pick_candidates(session, name_filter="osb-hendek")] == [a.id]
    assert [c["id"] for c in tur.pick_candidates(session, name_filter="arifiye")] == [b.id]
    assert len(tur.pick_candidates(session)) == 3
