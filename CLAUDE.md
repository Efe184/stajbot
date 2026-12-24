# StajBot

Şirket toplayan, kişiselleştirilmiş başvuru maili üreten ve cevapları izleyen araç (Python, FastAPI, SQLite). Arayüz ve açıklamalar Türkçe, kod İngilizce.

- Günlük gönderim turunu yürütürken `docs/TUR_AKISI.md` kılavuzunu izle.
- Kullanıcı listeyi açıkça onaylamadan `tur-onayla` ya da `send` çalıştırma; mail gönderme.
- Paragraf ve maillerde yalnızca `data/profil.md` içinde yazanı kullan; kullanıcı adına iddia uydurma.
- Veritabanını değiştiren her adımdan önce `data/stajbot.db` dosyasını yedekle.
- Komutlar için `.venv\Scripts\python -m stajbot ...` kullan; testler `.venv\Scripts\python -m pytest -q`.
- Alana özgü her şey `stajbot/profiles/<ad>/` altındadır; etkin profil `.env` → `DOMAIN_PROFILE`. Mimari: `MIMARI.md`.
- `.env`, `data/*.db`, `data/profil.md`, `data/turlar/` kişiye özeldir; commit etme, dışarı gönderme.
