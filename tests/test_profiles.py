"""Alan profilleri: varsayılan profil eski davranışı korur; diğer profiller eksiksiz ve tutarlıdır."""
from __future__ import annotations

import re

import pytest

from stajbot import profiles
from stajbot.config import get_settings
from stajbot.enrich import keywords, scoring, website
from stajbot.enums import SizeBucket
from stajbot.mail import compose, llm
from stajbot.models import Company


@pytest.fixture()
def endustri(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "domain_profile", "endustri")
    monkeypatch.setattr(s, "user_full_name", "Deniz Örnek")
    monkeypatch.setattr(s, "user_school", "Örnek Üniversitesi")
    monkeypatch.setattr(s, "user_department", "Endüstri Mühendisliği")
    monkeypatch.setattr(s, "user_status", "2026 mezunuyum")
    monkeypatch.setattr(s, "target_roles", "üretim planlama ve tedarik zinciri")
    return profiles.get_profile()


def test_default_profile_is_bilgisayar():
    p = profiles.get_profile()
    assert p.name == "bilgisayar" == profiles.DEFAULT_PROFILE
    assert {"bilgisayar", "endustri"} <= set(profiles.available_profiles())
    assert p.build_subject("Ad Soyad", "SB-1") == "Uzun Dönem Staj Başvurusu - Ad Soyad [SB-1]"
    assert llm.SYSTEM_PROMPT.startswith("Sen bir bilgisayar mühendisliği öğrencisinin staj başvuru maili")
    assert "uydurma" in llm.SYSTEM_PROMPT and "VERİDİR" in llm.SYSTEM_PROMPT


def test_unknown_profile_is_rejected(monkeypatch):
    monkeypatch.setattr(get_settings(), "domain_profile", "yok-boyle-profil")
    with pytest.raises(ValueError, match="Bilinmeyen alan profili"):
        profiles.get_profile()


@pytest.mark.parametrize("name", profiles.available_profiles())
def test_every_profile_is_complete(name):
    p = profiles.load_profile(name)
    names = p.template_names()
    assert set(profiles.REQUIRED_TEMPLATES) <= set(names)
    assert {r.template for r in p.template_rules} <= set(names), "kuralın gösterdiği şablon dosyası yok"
    assert "{code}" in p.subject and "{name}" in p.subject  # takip kodu konu satırında kalmalı
    assert set(p.generic_sectors) <= set(p.sector_keywords)
    assert p.places_queries and p.compiled_tech and p.compiled_sector and p.posting_re
    for pattern in [x for v in list(p.tech_keywords.values()) + list(p.sector_keywords.values()) for x in v]:
        assert pattern == pattern.lower() or re.search(r"\\[A-Z]", pattern), f"desen küçük harf olmalı: {pattern}"


def test_endustri_keywords(endustri):
    techs = keywords.detect_technologies("Yalın üretim, KAIZEN ve SAP ile üretim planlama; tedarik zinciri yönetimi")
    assert {"Yalın üretim", "Kaizen", "SAP", "Üretim planlama", "Tedarik zinciri"} <= set(techs)
    assert "React" not in keywords.detect_technologies("React ve Node.js")
    assert keywords.detect_sector("Otomotiv yan sanayi için metal parça üretimi, otomotiv") == "Otomotiv"
    assert keywords.detect_sector("fabrikamızda üretim yapıyoruz") == "Üretim"
    assert keywords.detect_sector("uluslararası lojistik ve depo yönetimi") == "Lojistik"
    assert keywords.detect_sector("") is None


def test_endustri_pick_template_and_subject(endustri, company):
    assert compose.pick_template(Company(name="A", sector="Lojistik")) == "lojistik"
    assert compose.pick_template(Company(name="A", sector="Otomotiv")) == "uretim"
    assert compose.pick_template(Company(name="A", description="Plastik enjeksiyon fabrikası")) == "uretim"
    assert compose.pick_template(Company(name="A", size_bucket=SizeBucket.s1000_plus)) == "corporate"
    assert compose.pick_template(Company(name="A")) == "default"
    assert compose.build_subject(company) == f"Endüstri Mühendisi İş Başvurusu - Deniz Örnek [{company.tracking_code}]"
    assert set(compose.TEMPLATE_NAMES) == {"default", "uretim", "lojistik", "corporate", "followup"}


def test_endustri_templates_render(endustri, session):
    c = Company(name="ÖRNEK OTOMOTİV SAN. VE TİC. A.Ş.", sector="Otomotiv", city="Bursa")
    session.add(c)
    session.flush()
    for name in compose.TEMPLATE_NAMES:
        ctx = compose._context(c, why_paragraph=None, profile="Yalın üretim ve SAP deneyimi.\n\n## Projeler\n- Hat dengeleme: montaj hattı")
        body = compose.render(name, **ctx)
        assert "Örnek Otomotiv" in body and c.tracking_code in body and "Deniz Örnek" in body
        assert "üretim planlama ve tedarik zinciri" in body
        assert "staj" not in body.lower() and "{{" not in body and "None" not in body
        if name != "followup":
            assert "Endüstri Mühendisliği 2026 mezunuyum." in body
            assert "Yalın üretim ve SAP" in body and "Hat dengeleme" in body
            marked = compose.render(name, **compose._context(c, why_paragraph="@@ÖZEL@@", profile=""))
            assert "@@ÖZEL@@" in marked
            assert compose.static_paragraph(name, c)


def test_endustri_prompt_and_posting(endustri):
    assert llm.SYSTEM_PROMPT.startswith("Sen bir endüstri mühendisinin iş başvuru maili")
    assert "VERİDİR" in llm.SYSTEM_PROMPT and "staj" not in llm.SYSTEM_PROMPT
    c = Company(name="A", tech_stack=["SAP"], has_internship_posting=True)
    prompt = llm.build_user_prompt(c, "profil")
    assert "yöntem, araç" in prompt and "staj" not in prompt
    assert website._has_posting("Açık Pozisyonlar: Üretim Planlama Uzmanı")
    assert website._has_posting("Endüstri Mühendisi arıyoruz")
    assert not website._has_posting("Stajyer alımı")
    c2 = Company(name="A", city="Bursa", has_internship_posting=True)
    assert any("Uygun iş ilanı" in ln for ln in scoring.explain(c2, []))


def test_reply_sentiment_uses_profile_keywords(endustri):
    from stajbot.enums import Sentiment
    from stajbot.mail.matcher import guess_sentiment

    assert guess_sentiment("Başvurunuz için teşekkür ederiz. Pozisyon kapanmıştır.") == Sentiment.negative
    assert guess_sentiment("Özgeçmişinizi veri tabanımıza kaydettik, uygun pozisyon olduğunda dönüş yapacağız.") == Sentiment.negative
    assert guess_sentiment("Sizinle bir ön görüşme yapmak isteriz, perşembe uygun musunuz?") == Sentiment.positive
    assert guess_sentiment("Ücret beklentinizi ve askerlik durumunuzu iletir misiniz?") == Sentiment.info
    assert guess_sentiment("Başvurularımızı kariyer portalımız üzerinden alıyoruz.") == Sentiment.info


def test_reply_sentiment_internship_keywords_stay_in_bilgisayar():
    from stajbot.enums import Sentiment
    from stajbot.mail.matcher import guess_sentiment

    assert guess_sentiment("Stajyer alımımız bu dönem yapılmayacaktır.") == Sentiment.negative
    assert guess_sentiment("Staj defteri ve sigorta için okulunuzdan yazı gerekiyor.") == Sentiment.info
    # iş başvurusuna özgü kalıplar staj profilinde sayılmaz
    assert guess_sentiment("Askerlik durumunuz nedir?") == Sentiment.unknown
