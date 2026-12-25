"""Endüstri mühendisliği — iş başvurusu profili.

"Teknoloji" sözlüğü burada endüstri mühendisinin yöntem, araç ve uzmanlık alanlarıdır (yalın üretim,
üretim planlama, tedarik zinciri, SAP ...). Desenler ASCII'ye indirgenmiş, küçük harfli metin üzerinde
aranır (``enums.ascii_fold``); kanonik adlar kullanıcıya ve mail metnine görünür.

Şablonlar ``settings.user_status`` ("2026 mezunuyum" gibi) ve ``settings.target_roles`` ("üretim planlama ve
tedarik zinciri" gibi) alanlarını kullanır; staj dönemi / sınıf alanlarını kullanmaz.
"""
from __future__ import annotations

from ...enums import SizeBucket
from .. import DomainProfile, TemplateRule, make_system_prompt

# kanonik ad -> desenler (ASCII, küçük harf)
TECH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Yalın üretim": (r"\byalin\s*(?:uretim|yonetim|donusum|dusunce)", r"\blean\s*(?:manufacturing|production|management)", r"\blean\b"),
    "Kaizen": (r"\bkaizen\b", r"\bsurekli\s*iyilestirme", r"\bcontinuous\s*improvement"),
    "5S": (r"\b5s\b",),
    "Altı Sigma": (r"\balti\s*sigma\b", r"\bsix\s*sigma\b", r"\b6\s*sigma\b", r"\bdmaic\b", r"\b(?:yesil|kara)\s*kusak\b", r"\b(?:green|black)\s*belt\b"),
    "TPM": (r"\btpm\b", r"\btoplam\s*(?:uretken|verimli)\s*bakim", r"\btotal\s*productive\s*maintenance"),
    "OEE": (r"\boee\b", r"\bekipman\s*etkinlig"),
    "Üretim planlama": (r"\buretim\s*(?:planlama|plani|cizelgeleme)", r"\bproduction\s*(?:planning|scheduling)", r"\bkapasite\s*planlama", r"\bcizelgeleme\b"),
    "MRP": (r"\bmrp\b", r"\bmalzeme\s*ihtiyac\s*planlama"),
    "ERP": (r"\berp\b", r"\bkurumsal\s*kaynak\s*planlama", r"\bcanias\b", r"\blogo\s*(?:tiger|netsis)", r"\bnetsis\b"),
    "SAP": (r"\bsap\b", r"\bs/4\s*hana\b"),
    "MES": (r"\bmes\s*(?:sistem|yazilim|cozum)", r"\bmanufacturing\s*execution", r"\buretim\s*yonetim\s*sistem"),
    "Tedarik zinciri": (r"\btedarik\s*zincir", r"\bsupply\s*chain"),
    "Satın alma": (r"\bsatin\s*alma", r"\bsatinalma", r"\bprocurement\b", r"\bpurchasing\b", r"\btedarikci\s*(?:yonetim|gelistirme|degerlendirme)"),
    "Lojistik": (r"\blojisti[kg]", r"\blogistics\b", r"\bnakliye\b", r"\btasimacilik\b", r"\bsevkiyat\b", r"\bfreight\b", r"\bdagitim\s*(?:agi|merkezi|planlama)"),
    "Depo yönetimi": (r"\bdepo\s*(?:yonetim|operasyon|planlama)", r"\bwarehouse\b", r"\bwms\b", r"\bantrepo\b", r"\bintralojistik\b"),
    "Stok yönetimi": (r"\bstok\s*(?:yonetim|kontrol|planlama|takip)", r"\benvanter\b", r"\binventory\b"),
    "Talep planlama": (r"\btalep\s*(?:planlama|tahmin)", r"\bdemand\s*(?:planning|forecast)", r"\bs&op\b", r"\bsatis\s*ve\s*operasyon\s*planlama"),
    "Kalite yönetimi": (r"\bkalite\s*(?:yonetim|guvence|kontrol|sistem)", r"\bquality\s*(?:management|assurance|control)", r"\biso\s*9001\b", r"\biatf\s*16949\b", r"\btoplam\s*kalite"),
    "FMEA": (r"\bfmea\b", r"\bhata\s*turu\s*ve\s*etki", r"\bppap\b", r"\bapqp\b", r"\b8d\b"),
    "SPC": (r"\bspc\b", r"\bistatistiksel\s*(?:proses|surec)\s*kontrol"),
    "İş etüdü": (r"\bis\s*etud", r"\bzaman\s*etud", r"\bmetot\s*etud", r"\bwork\s*study\b", r"\btime\s*study\b", r"\bmtm\b"),
    "Süreç iyileştirme": (r"\bsurec\s*(?:iyilestirme|gelistirme|yonetim|analiz|tasarim)", r"\bprocess\s*improvement", r"\bis\s*surecleri", r"\bbpm\b"),
    "Değer akışı haritalama": (r"\bdeger\s*akis", r"\bvalue\s*stream", r"\bvsm\b"),
    "Ergonomi": (r"\bergonomi",),
    "Tesis planlama": (r"\btesis\s*(?:planlama|yerlesim|tasarim)", r"\bfabrika\s*yerlesim", r"\bfacility\s*(?:planning|layout)", r"\byerlesim\s*plan"),
    "Simülasyon": (r"\bsimulasyon\b", r"\bsimulation\b", r"\banylogic\b", r"\bflexsim\b", r"\bsimio\b", r"\barena\s*simul", r"\bdijital\s*ikiz\b", r"\bdigital\s*twin\b"),
    "Optimizasyon": (r"\boptimizasyon\b", r"\boptimization\b", r"\byoneylem\s*arastirma", r"\boperations\s*research\b", r"\bdogrusal\s*programlama", r"\blinear\s*programming", r"\bcplex\b", r"\bgurobi\b", r"\bgams\b"),
    "Veri analizi": (r"\bveri\s*analiz", r"\bdata\s*analy", r"\bistatistik", r"\bminitab\b", r"\bspss\b", r"\braporlama\b"),
    "Excel": (r"\bexcel\b", r"\bvba\b"),
    "Power BI": (r"\bpower\s*bi\b", r"\btableau\b", r"\bqlik"),
    "SQL": (r"\bsql\b",),
    "Python": (r"\bpython\b",),
    "Proje yönetimi": (r"\bproje\s*yonetim", r"\bproject\s*management", r"\bpmp\b", r"\bms\s*project\b", r"\bprimavera\b"),
    "Maliyet analizi": (r"\bmaliyet\s*(?:analiz|muhasebe|yonetim|kontrol|hesap)", r"\bcost\s*(?:analysis|accounting|control)", r"\bbutcele", r"\bbudget"),
    "Bakım planlama": (r"\bbakim\s*(?:planlama|yonetim|onarim)", r"\bmaintenance\b"),
    "Endüstri 4.0": (r"\bendustri\s*4\.0\b", r"\bindustry\s*4\.0\b", r"\bdijital\s*donusum", r"\bakilli\s*fabrika", r"\bsmart\s*factory"),
    "Otomasyon": (r"\botomasyon\b", r"\bautomation\b", r"\bscada\b", r"\bplc\b"),
    "İSG": (r"\bis\s*sagligi\s*ve\s*guvenligi", r"\bisg\b", r"\biso\s*45001\b"),
    "CAD": (r"\bautocad\b", r"\bsolidworks\b", r"\bcatia\b"),
    "İş analizi": (r"\bis\s*analiz", r"\bis\s*analist", r"\bbusiness\s*analy"),
    "İş zekâsı": (r"\bis\s*zekasi", r"\bbusiness\s*intelligence"),
    "İş geliştirme": (r"\bis\s*gelistirme", r"\bbusiness\s*development"),
    "Operasyon yönetimi": (r"\boperasyon\s*(?:yonetim|planlama|uzman|muhendis)", r"\boperasyonel\s*mukemmel", r"\boperations\s*management", r"\boperational\s*excellence"),
    "Stratejik planlama": (r"\bstratejik\s*planlama", r"\bstrategic\s*planning", r"\bperformans\s*yonetim"),
    "Satış operasyonları": (r"\bsatis\s*(?:operasyon|planlama|analiz)", r"\bticari\s*operasyon", r"\bsales\s*operations?\b"),
}

# Sektör etiketi; sıra, eşit sayıda eşleşmede önceliği belirler
SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Otomotiv": (r"\botomotiv", r"\bautomotive\b", r"\byan\s*sanayi", r"\boem\b", r"\btreyler\b", r"\bticari\s*arac"),
    "Savunma": (r"\bsavunma\b", r"\bdefen[cs]e\b", r"\bhavacilik\b", r"\baerospace\b"),
    "Beyaz eşya": (r"\bbeyaz\s*esya", r"\bev\s*aletleri", r"\bhome\s*appliance", r"\bdayanikli\s*tuketim"),
    "Makine imalatı": (r"\bmakin[ae]\s*(?:imalat|uretim|sanayi|parca)", r"\bmachinery\b", r"\btakim\s*tezgah"),
    "Metal": (r"\bmetal\b", r"\bdokum\b", r"\bcelik\b", r"\baluminyum\b", r"\bsac\s*(?:isleme|sekillendirme)", r"\btalasli\s*imalat"),
    "Plastik ve ambalaj": (r"\bplastik\b", r"\bambalaj\b", r"\bpackaging\b", r"\benjeksiyon\b"),
    "Tekstil": (r"\btekstil\b", r"\btextile\b", r"\bkonfeksiyon\b", r"\bhazir\s*giyim", r"\biplik\b", r"\bkumas\b"),
    "Gıda": (r"\bgida\b", r"\bfood\b", r"\bicecek\b", r"\bbeverage\b", r"\bsut\s*urunleri", r"\bunlu\s*mamul"),
    "Kimya ve ilaç": (r"\bkimya", r"\bchemical", r"\bilac\b", r"\bpharma", r"\bboya\b", r"\bkozmetik\b"),
    "Lojistik": TECH_KEYWORDS["Lojistik"] + TECH_KEYWORDS["Depo yönetimi"] + (r"\bkargo\b", r"\b3pl\b", r"\bgumruk"),
    "Perakende": (r"\bperakende\b", r"\bretail\b", r"\bmagazacilik\b", r"\bzincir\s*market", r"\bsupermarket"),
    "E-ticaret": (r"\be-?\s*ticaret\b", r"\be-?\s*commerce\b", r"\bpazaryeri\b"),
    "Enerji": (r"\benerji\b", r"\benergy\b", r"\byenilenebilir\b", r"\bgunes\s*paneli"),
    "Elektrik-elektronik": (r"\belektronik\b", r"\bkablo\b", r"\btrafo\b", r"\baydinlatma\b", r"\belektrik\s*malzeme"),
    "Yapı malzemeleri": (r"\byapi\s*malzeme", r"\bcimento\b", r"\bseramik\b", r"\bcam\s*(?:sanayi|uretim)", r"\binsaat\s*malzeme"),
    "Mobilya": (r"\bmobilya\b", r"\bfurniture\b"),
    "Sağlık": (r"\bhastane\b", r"\bmedikal\b", r"\bmedical\b", r"\btibbi\s*cihaz"),
    "Danışmanlık": (r"\bdanismanli[kg]", r"\bconsulting\b"),
    "Üretim": (r"\buretim\b", r"\bimalat\b", r"\bfabrika", r"\bmanufactur", r"\bsanayi\b"),
}

PROFILE = DomainProfile(
    name="endustri",
    label="Endüstri Mühendisliği – iş başvurusu",
    tech_keywords=TECH_KEYWORDS,
    sector_keywords=SECTOR_KEYWORDS,
    generic_sectors=("Üretim", "Danışmanlık"),
    template_rules=(
        TemplateRule("lojistik", pattern=r"\b(lojistik|logistics|tasimacilik|kargo|depo yonetimi|tedarik zinciri|perakende|e-ticaret)\b"),
        TemplateRule("uretim", pattern=(
            r"\b(uretim|imalat|fabrika\w*|otomotiv|beyaz esya|makine imalati|metal|plastik ve ambalaj|tekstil|gida|"
            r"kimya ve ilac|yapi malzemeleri|mobilya|elektrik-elektronik|yalin uretim|uretim planlama)\b"
        )),
        TemplateRule("corporate", pattern=r"\b(kurumsal|holding)\b", sizes=(SizeBucket.s201_1000, SizeBucket.s1000_plus)),
    ),
    subject="Endüstri Mühendisi İş Başvurusu - {name} [{code}]",
    system_prompt=make_system_prompt(
        "Sen bir endüstri mühendisinin iş başvuru maili için tek bir paragraf yazan asistansın.",
        "Paragraf 'neden bu şirket' sorusuna cevap verir: şirketin verilen sektörü, faaliyetleri ya da açıklamasıyla "
        "adayın profilindeki gerçek deneyim, proje, yöntem ve araçlar (satın alma, tedarik zinciri, planlama, lojistik, "
        "süreç iyileştirme, kalite, veri analizi vb.) arasında somut bir bağ kur. Şirketin sektörü ne olursa olsun bağı "
        "adayın çalışabileceği işlev (departman) üzerinden kur.",
    ),
    places_queries=(
        "fabrika",
        "üretim tesisi",
        "imalat sanayi",
        "otomotiv yan sanayi",
        "makine imalat",
        "gıda üretim",
        "lojistik şirketi",
        "dağıtım merkezi",
    ),
    places_extended_queries=(
        "tekstil fabrikası",
        "plastik enjeksiyon",
        "ambalaj üretim",
        "metal işleme",
        "beyaz eşya üretim",
        "kimya üretim",
        "mobilya fabrikası",
        "depo antrepo",
        "kargo aktarma merkezi",
        "yönetim danışmanlığı",
    ),
    posting_pattern=(
        r"\bacik\s*pozisyon|\bis\s*ilan|\bopen\s*positions?\b|\bjob\s*openings?\b|\bvacanc"
        r"|\bendustri\s*muhendis|\bindustrial\s*engineer"
        # hedef departmanların unvanları: "<alan> uzmanı / mühendisi / sorumlusu / analisti"
        r"|\b(?:satin\s*alma|satinalma|tedarik\s*(?:zinciri|planlama)|uretim(?:\s*planlama)?|malzeme\s*planlama|operasyon"
        r"|lojistik(?:\s*(?:planlama|operasyon))?|surec\s*(?:gelistirme|iyilestirme)|proje|kalite(?:\s*(?:guvence|sistemleri))?"
        r"|is\s*gelistirme|stok\s*(?:kontrol|planlama)|envanter|raporlama|yalin\s*uretim|verimlilik|surekli\s*iyilestirme"
        r"|(?:talep|satis)\s*planlama|maliyet(?:\s*kontrol)?|erp|sap|dijital\s*donusum|stratejik\s*planlama|performans\s*yonetimi"
        r"|e-?ticaret(?:\s*operasyon)?|pazaryeri|(?:satis|ticari)\s*operasyon)\s*(?:uzman|muhendis|sorumlu|analist)"
        r"|\b(?:is|surec|veri|maliyet|satis|strateji)\s*analist|\b(?:business|bi)\s*analyst|\bsupply\s*chain\s*specialist|\bdemand\s*planner"
    ),
    posting_label="Uygun iş ilanı var",
    reply_negative=(
        "pozisyon kapan", "pozisyon dol", "pozisyonumuz bulunm", "pozisyonumuz yok", "pozisyon bulunm", "pozisyonumuz olmadigi",
        "kadro acigimiz", "kadromuz dolu", "baska bir aday", "baska adayla", "farkli bir aday", "diger aday",
        "ilerleyemiyoruz", "devam edemiyoruz", "devam etmeme", "degerlendiremiyoruz", "degerlendiremedik",
        "veri tabanimiza", "veritabanimiza", "aday havuzu", "havuzumuza", "uygun pozisyon oldugunda", "uygun bir pozisyon oldugunda",
        "pozisyon acildiginda", "pozisyon olusmasi", "ihtiyac olusmasi", "ihtiyac dogmasi", "ileride degerlendir",
        "position has been filled", "other candidates", "not moving forward", "not to proceed", "keep your resume",
    ),
    reply_positive=(
        "on gorusme", "ik gorusmesi", "teknik gorusme", "yuz yuze", "vaka calismasi", "case study", "is teklif", "teklif",
        "fabrikamiza", "tesisimize", "ise baslama", "ne zaman baslayabilir", "next step", "bir sonraki asama",
    ),
    reply_info=(
        "ucret beklenti", "maas beklenti", "askerlik", "ikamet", "referans", "ingilizce seviye", "yabanci dil", "surucu belgesi",
        "ehliyet", "vardiya", "seyahat engeli", "kariyer portali", "kariyer sayfamiz", "ilana basvur", "ilan uzerinden",
        "kariyer.net", "linkedin uzerinden", "basvurunuzu su adresten", "is tecrube", "deneyim sure", "mezuniyet",
    ),
    posting_note="kariyer sayfasında açık pozisyon / uygun ilan görünüyor",
    stack_label="Şirketin andığı yöntem, araç ve çalışma alanları",
)
