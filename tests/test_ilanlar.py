"""İş alarmı maillerinden ilan çıkarma ve listeleme."""
from __future__ import annotations

import pytest

from stajbot import ilanlar
from stajbot.config import get_settings
from stajbot.enums import Direction, MailStatus
from stajbot.models import EmailMessage
from stajbot.utils import now_utc

HTML = """
<html><head><style>a{color:red}</style></head><body>
<table>
<tr><td><a href="https://e.kariyer.net/c?u=https%3A%2F%2Fwww.kariyer.net%2Fis-ilani%2Falfa-uretim-planlama-muhendisi-1&t=x">Üretim Planlama Mühendisi</a></td></tr>
<tr><td>Alfa Otomotiv A.Ş.</td><td>Sakarya (Arifiye)</td></tr>
<tr><td><a href="https://www.kariyer.net/is-ilani/beta-satis-danismani-2">Satış Danışmanı</a><br>Beta Mağazacılık<br>İzmir</td></tr>
<tr><td><a href="https://www.kariyer.net/is-ilani/alfa-uretim-planlama-muhendisi-1">Hemen Başvur</a></td></tr>
<tr><td><a href="https://www.kariyer.net/is-ilanlari">Tüm ilanları gör</a> <a href="https://www.kariyer.net/ayarlar">Alarmı düzenle</a></td></tr>
</table></body></html>
"""


@pytest.fixture()
def endustri(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "domain_profile", "endustri")
    monkeypatch.setattr(s, "target_cities", ["Sakarya", "İstanbul"])
    monkeypatch.setattr(s, "data_dir", tmp_path)
    return s


def test_extract_postings(endustri):
    rows = ilanlar.extract_postings(HTML, sender="kariyer.net")
    assert [p.title for p in rows] == ["Üretim Planlama Mühendisi", "Satış Danışmanı"]
    a, b = rows
    assert a.role_match and a.city == "Sakarya" and a.score == 3
    assert a.url == "https://www.kariyer.net/is-ilani/alfa-uretim-planlama-muhendisi-1"   # izleme bağlantısı çözüldü
    assert "Alfa Otomotiv" in a.detail
    assert not b.role_match and b.city is None and "Beta Mağazacılık" in b.detail


def test_list_and_mark(endustri, session):
    session.add(EmailMessage(direction=Direction.inbound, status=MailStatus.received, from_addr="ilan@mail.kariyer.net",
                             subject="Yeni ilanlar", body_html=HTML, received_at=now_utc()))
    session.add(EmailMessage(direction=Direction.inbound, status=MailStatus.received, from_addr="ik@sirket.com",
                             subject="Re: başvuru", body_html=HTML, received_at=now_utc()))   # alarm göndereni değil
    session.flush()
    rows = ilanlar.list_postings(session)
    assert [p.title for p in rows] == ["Üretim Planlama Mühendisi", "Satış Danışmanı"]
    assert ilanlar.mark([rows[0].key], "basvuruldu") == 1
    assert [p.title for p in ilanlar.list_postings(session)] == ["Satış Danışmanı"]
    assert len(ilanlar.list_postings(session, include_done=True)) == 2
    with pytest.raises(ValueError):
        ilanlar.mark(["x"], "olmaz")
