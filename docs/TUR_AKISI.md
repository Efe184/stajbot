# Tur akışı

Bu kılavuz, sistemi Claude Code ile yürüten kişi ve onun Claude Code oturumu içindir. Bir "tur", bir günde gönderilecek başvuru maillerinin seçilmesi, doğrulanması, yazılması, onaylanması ve gönderilmesidir.

Komutlar PowerShell içindir ve proje klasöründe çalıştırılır. `stajbot` yerine `.venv\Scripts\python -m stajbot` yazılır.

## Değişmez kurallar

1. **Kullanıcı onaylamadan hiçbir mail gönderilmez.** Taslak listesi kullanıcıya gösterilir; `tur-onayla` ve `send` yalnızca açık onaydan sonra çalıştırılır. Onay o tur için geçerlidir, sonrakine taşınmaz.
2. **Uydurma yok.** Paragrafta yalnızca `data/profil.md` içinde yazan deneyim, proje ve araçlar geçer. Şirket hakkında yalnızca sitesinde görülen bilgi kullanılır.
3. **Her işlemden önce yedek.** Veritabanını değiştiren her adımdan önce `data/stajbot.db` kopyalanır.
4. **Kararsız şirket gönderilmez.** Flag alan şirket listeye girmez; eksik kalan yer yeni adayla doldurulur.
5. **Günlük limit kullanıcının kararıdır.** `DAILY_SEND_LIMIT` ilk hafta 15–25 arasında tutulur; artırmak için kullanıcıya sorulur.

## İlk kurulum (bir kez)

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env                                   # sonra düzenle
Copy-Item data\profil.endustri.example.md data\profil.md      # sonra düzenle
.venv\Scripts\python -m stajbot init-db
```

`.env` içinde doldurulacaklar:

| Ayar | Açıklama |
|---|---|
| `DOMAIN_PROFILE` | `endustri` (iş başvurusu) ya da `bilgisayar` (uzun dönem staj) |
| `USER_FULL_NAME`, `USER_PHONE`, `USER_SCHOOL`, `USER_DEPARTMENT` | Mailde ve imzada geçer |
| `USER_STATUS` | "2026 mezunuyum" gibi; cümlenin sonuna gelir |
| `TARGET_ROLES` | "üretim planlama ve tedarik zinciri" gibi |
| `TARGET_CITIES` | Virgülle; yalnızca bu şehirlerdeki şirketler aday olur |
| `MAIL_USER`, `MAIL_PASSWORD` | Gmail adresi ve uygulama şifresi (2 adımlı doğrulama gerekir) |
| `MAIL_MODE` | Önce `dry`; her şey doğrulanınca `send` |
| `ATTACHMENTS` | CV'nin yolu (ör. `data/cv.pdf`) |

`data/profil.md` kişinin gerçek deneyim, proje ve araçlarıyla doldurulur. Mailde geçebilecek her şey buradan gelir.

Şablonlar `stajbot/profiles/<profil>/templates/` altındadır. İlk turdan önce kullanıcı şablonları okuyup kendi üslubuna göre düzeltmelidir.

## Şirket havuzu

Havuz boşsa tur yapılamaz. Kaynaklar:

```powershell
.venv\Scripts\python -m stajbot import-csv data\sirketler.endustri.csv   # hazır liste: 770 üretici (TAYSAD + Çerkezköy OSB)
.venv\Scripts\python -m stajbot import-csv data\sirketler.endustri.sakarya.csv   # Sakarya: Arifiye 1. OSB + Hendek 2. OSB + Ferizli OSB (214 firma)
.venv\Scripts\python -m stajbot import-csv liste.csv            # kendi listen (OSB rehberi, İSO 500, okul listesi)
.venv\Scripts\python -m stajbot collect --source google_places  # profilin sorgularıyla (API anahtarı gerekir)
.venv\Scripts\python -m stajbot collect --source argem          # Ar-Ge merkezleri (büyük üreticiler)
.venv\Scripts\python -m stajbot enrich --only-pending --limit 200   # siteleri tara: e-posta, sektör, ilan
.venv\Scripts\python -m stajbot score
```

`import-csv --print-template` CSV başlıklarını gösterir; yalnızca `name` zorunludur. Elle derlenen listelerde şirket adı, web sitesi ve şehir yeterlidir; e-postayı `enrich` bulur.

## Bir turun adımları

### 1. Gelen kutusu ve yedek

```powershell
Copy-Item data\stajbot.db data\stajbot.before-tur01.db
.venv\Scripts\python -m stajbot inbox
```

Yeni cevaplar kullanıcıya özetlenir: olumlu, ret, bounce, form isteyenler. Bilinen kusurlar:

- Gmail'in geçici "Delay" bildirimi de bounce sayılır; kalıcı hata değilse şirket elle `sent` durumuna geri alınır.
- Olumlu/olumsuz tahmini yanılabilir; her insan cevabı okunup gerekirse elle düzeltilir.
- Kullanıcının Gmail'den elle attığı cevaplar veritabanına düşmez; rapor yazmadan önce Gönderilmiş klasörüne bakılır.

### 2. Aday seçimi

```powershell
.venv\Scripts\python -m stajbot tur-sec tur01 --limit 70 --gruplar 5
```

Komut şunları eler: hedef dışı şehir, daha önce mail atılmış alan adı, yalnızca satış/destek/muhasebe adresi olanlar, KEP adresleri, okul ve kamu alan adları, önceki turlarda flag alanlar ve `data/turlar/haric.json` listesindekiler. Adres seçimi İK adresi, yoksa genel adres (info@) yönündedir.

Flag'siz çıkma oranı düşüktür (yazılım turlarında %35–45). 45 mail için yaklaşık 100 aday seçilir. `--filtre 'otomotiv|lojistik'` ile sektöre göre daraltılabilir.

**Bölge önceliği.** Filtre şirketin adında, sektöründe, ilçesinde, etiketlerinde ve açıklamasında aranır. Belirli bir bölgeden başlamak için önce `TARGET_CITIES` değerini o şehirle sınırla (ör. yalnızca `Sakarya`), sonra turları bölge etiketiyle sırayla seç:

```powershell
.venv\Scripts\python -m stajbot tur-sec tur01 --filtre "osb-arifiye"    # Arifiye 1. OSB
.venv\Scripts\python -m stajbot tur-sec tur02 --filtre "osb-hendek"     # Hendek 2. OSB
.venv\Scripts\python -m stajbot tur-sec tur03 --filtre "osb-ferizli"    # Ferizli OSB
.venv\Scripts\python -m stajbot tur-sec tur04                           # şehirde kalan herkes
```

Bir bölge tükenince (komut "Aday bulunamadı" der) sıradakine geç; şehir bitince `TARGET_CITIES` değerine yeni şehri ekle. Hazır listelerdeki etiketler: `osb-arifiye`, `osb-hendek`, `osb-ferizli`, `osb-yatirim-asamasinda` (fabrikası henüz kurulmamış), `taysad`.

### 3. Site doğrulama ve paragraf (alt ajanlar)

Her grup dosyası (`data/turlar/tur01/g_N.json`) bir alt ajana verilir; ajanlar paralel çalışır. Ajan talimatı aşağıdaki şablondan, köşeli parantezli yerler doldurularak yazılır.

```text
Görev: iş başvuru maili için şirket doğrulama + "neden siz" paragrafı.

Bağlam: [Ad Soyad], [okul/bölüm, durum]; [hedef roller] alanında tam zamanlı iş arıyor ve şirketlere
başvuru maili atıyor. Mail gövdesi sabit şablon; senin yazacağın tek şey şirkete özel bir paragraf.

Profil: [proje klasörü]/data/profil.md — ÖNCE BUNU OKU. Paragrafta yalnızca bu dosyada geçen deneyim,
proje ve araçları kullan; olmayan bir şey iddia etme, rakam uydurma.

Grubun: [proje klasörü]/data/turlar/[tur]/g_[N].json. Her şirket için: id, name (resmi unvan), city,
sector (çoğu zaman yanlış), web, email (seçili adres), all_emails.

Her şirket için:
1. Web sitesini aç. Şirketin gerçekte ne ürettiğini / hangi hizmeti verdiğini öğren. Site açılmazsa
   başka bir sayfasını dene; yine olmazsa flag'le.
2. Doğrula ve doğrulanamayanı flag notuna yaz:
   (a) Seçili e-posta adresi sitede gerçekten görünüyor mu?
   (b) Hedef şehirde (gruptaki "city") tesis ya da ofis adresi sitede yazıyor mu?
   (c) Alan adı gerçekten bu şirkete mi ait?
3. Sitede ik@ / kariyer@ / hr@ gibi bir İK adresi varsa çıktıya "email" olarak yaz. satis@, destek@
   ve kişisel çalışan adreslerini önerme.
4. "name": selamlama ve paragrafta kullanılacak doğru yazımlı marka adı (I/İ, ş, ğ'ye dikkat).
   Resmi unvanı ("... Sanayi ve Ticaret A.Ş.") kullanma.
5. "template": [profilin şablon adları ve hangisinin ne zaman seçileceği].
6. "paragraph": Türkçe, 2 cümle, 55–75 kelime.
   Cümle 1: şirketin somut ürünü / işi ve adayın orada hangi alanda çalışmak istediği.
   Cümle 2: profilden bu şirketle en ilgili 1–2 deneyim ve bunu orada nasıl sürdürmek istediği.
   Yasak: genel övgü, profilde olmayan beceri, "daha önce stajyer/mezun almış olmanız" türü cümleler.
7. Flag yaz (paragrafı yine de yaz): alan dışı şirket / bayi-dağıtıcı / ajans / danışmanlık-outsourcing /
   site açılmıyor ya da güncel değil / alan adı başka şirkete ait / başvuru yalnızca portal ya da form ile /
   hedef şehirde tesis yok / (a)(b)(c) doğrulanamadı. Hiçbir sorunu olmayan şirkete flag yazma.

Çıktı (UTF-8, ensure_ascii=False):
- data/turlar/[tur]/out_[N].json   : {"<id>": {"name": "...", "template": "...", "paragraph": "...", "email": "..."}}
  ("email" yalnızca seçili adresten daha iyi bir adres bulduysan)
- data/turlar/[tur]/flags_[N].json : {"<id>": "kısa not"}   (flag yoksa {})
Başka hiçbir dosyaya dokunma, veritabanını değiştirme, mail gönderme.
Son mesajında: işlenen şirket sayısı, flag'lenenlerin id + tek satır nedeni, flag'siz id listesi.
```

`endustri` profilinde şablon seçimi: `uretim` (fabrika, imalat), `lojistik` (lojistik, depo, tedarik zinciri, perakende operasyonu), `corporate` (holding, çok büyük kurumsal yapı), `default` (diğerleri).

### 4. Taslak üretimi

```powershell
Copy-Item data\stajbot.db data\stajbot.before-uygula-tur01.db
.venv\Scripts\python -m stajbot tur-uygula tur01
```

Flag'siz ve paragrafı olan her şirket için taslak üretilir; marka adı, şablon ve paragraf ajan çıktısından alınır. Flag'li bir şirket kullanıcı isterse `--dahil 123,456` ile eklenir. Taslaklar onaysızdır.

Üretilen taslaklardan birkaçı okunur: selamlama, marka adının yazımı ve ekleri ("Arçelik'in", "Ford Otosan'da"), paragrafın şablonla uyumu.

### 5. Kullanıcı onayı

Liste kullanıcıya gösterilir: şirket, şehir, adres, şablon ve varsa flag notları ayrı ayrı. Kullanıcı çıkarmak istediklerini söyler. Büyük şirketler çoğunlukla yalnızca portal ya da formla başvuru alır; bunlar mail listesine alınmaz, kullanıcıya elle başvurması için ayrıca listelenir.

```powershell
.venv\Scripts\python -m stajbot tur-onayla tur01 --haric 123,456
```

### 6. Gönderim

```powershell
.venv\Scripts\python -m stajbot send --dry-run
.venv\Scripts\python -m stajbot send
```

Gönderim hafta içi 09:00–17:30 penceresinde, mailler arasında 2–6 dakika bekleyerek ilerler; 45 mail yaklaşık 3 saat sürer. Bilgisayar uykuya geçerse gönderim sessizce kesilir; kalanlar için `send` yeniden çalıştırılır. İleri bir saate planlamak için Windows Görev Zamanlayıcı kullanılır.

### 7. Tur sonrası

- Ertesi gün `inbox`: bounce olan şirketler için sitede başka adres aranır.
- 10 günü geçen cevapsız şirketler için `followups` hatırlatma taslağı üretir; bunlar da onaya tabidir.
- Bir şirkete bir daha yazılmayacaksa id'si `data/turlar/haric.json` dosyasına eklenir (ör. `[123, 456]`).

## Gönderilmeyecek adresler

- Satış, destek, pazarlama, muhasebe kutuları ve KEP adresleri
- Kişisel çalışan adresleri (birincil görünüyorsa genel adrese çevrilir)
- `.edu.tr` ve `.gov.tr` alan adları
- Aynı alan adına 14 gün içinde ikinci mail

## Dosyalar

| Yol | İçerik |
|---|---|
| `data/stajbot.db` | Kişiye özel veritabanı; paylaşılmaz, git'e girmez |
| `data/profil.md` | Kişinin profili |
| `data/turlar/<tur>/` | Turun aday, ajan çıktısı ve taslak dosyaları |
| `data/turlar/haric.json` | Elle hariç tutulan şirket id'leri |
| `stajbot/profiles/<profil>/` | Sözlük, şablon kuralları, şablonlar, LLM talimatı |


## İş alarmı ilanları (Kariyer.net)

Mail turlarından bağımsız ikinci kanal. Kullanıcı Kariyer.net'te hedef unvanlar ve şehir için **iş alarmı** kurar (bildirim adresi `MAIL_USER` ile aynı olmalı). Alarm mailleri gelen kutusu taramasında kaydedilir; ilanlar şöyle listelenir:

```powershell
.venv\Scripts\python -m stajbot inbox                       # gelen kutusunu tara
.venv\Scripts\python -m stajbot ilanlar                     # son 14 günün ilanları; ★★ unvan uyumu, ★ hedef şehir
.venv\Scripts\python -m stajbot ilan-isaretle a1b2c3,d4e5f6       # başvurdum
.venv\Scripts\python -m stajbot ilan-isaretle a1b2c3 --gec        # ilgilenmiyorum
```

Kurallar: siteye otomatik istek gönderilmez, hesaba otomatik girilmez, başvuruyu kullanıcı kendi eliyle yapar. Komut yalnızca maildeki ilanları ayıklar ve sıralar. Başka bir sitenin alarmı için `.env` içindeki `JOB_ALERT_SENDERS` değerine alan adını ekle.
