# GeoAir Studio (V0.8)

Kamera tabanlı sanal havada yazı, geometri, matematik grafiği ve ders tahtası uygulaması.

**Teknoloji Yığını:** Python 3.12 · PySide6-Essentials · MediaPipe · OpenCV · SymPy · PyPDFium2 · Matplotlib

## V0.8 Yenilikleri

### İki Elle Etkileşim & Seçili Şekil Düzenleme
- **Tek Elle Tutarken İki Elle Döndürme & Büyütme:** Seçili şekil, çizim veya arka plan görselini bir elinizle tutup ikinci elinizi sıktığınız anda kesintisiz döndürme ve ölçekleme (`±8°` ölü bölge ile titreşimsiz dönüş, tek adımda `Ctrl+Z` geri alma).
- **Fare ile Döndürme:** Seçili şekil ve görsellerde **Sağ Tık + Sürükle** ve **`Shift + Tekerlek`** (10° adımlı) döndürme desteği; görsellerde döndürülmüş köşe tutamaçları ve PDF dışa aktarımda açı koruması.
- **Seçili Şekil Stil Düzenleme:** Seçim üzerindeki kompakt Aero cam kapsülünde (`✓ Tamam · 🎨 Stil · ✕ Sil`) hızlı renk paleti ve `− / +` kalınlık ayarı; ayrıca seçim modundayken alt dock'tan seçilen renk ve kalınlığın doğrudan seçili şekle uygulanması (`Ctrl+Z` destekli).
- **Akıllı Avuç İçi Silgi (Gidiş-Geliş Süpürme):** Boşluk bırakmak için elinizi açtığınızda yanlışlıkla silmez; gerçek tahta siler gibi kısa bir sağ-sol (veya yukarı-aşağı) süpürme hareketiyle devreye girer. Seçim (`select`) ve şekil (`shape`) modlarında otomatik devre dışı kalır.

### Hareket Algılama & Havadan Kontrol
- **2× Açık El ile Tahta Temizleme:** Kısa aralıkla iki kez el açıp kapama hareketiyle 3 temayla uyumlu Aero cam **"Tahta temizlensin mi?"** onay kapsülü (`✓ Temizle` / `✕ İptal`, havadan bekleme/tıklama, `Esc` ve 6 sn otomatik kapanma).
- **El Takibi İyileştirmeleri:** Hızlı hareketlerde çimdik takibinin kopmasını önleyen zıplama koruması, baskın el (sağ/sol) eşleme düzeltmesi ve daha rahat silgi boyutu.
- **Yanlış Tıklama Koruması:** Üst araç çubuğu (`Ortam`, `Kılavuz`, `f(x)`, `Belge`, `Kaydet`) ve denklem paneli havadan tıklanabilirken; üst başlık, Ayarlar çekmecesi, tam ekran ve güncelleme bandı yanlışlıkla tetiklenmemesi için fare odaklı kilitlendi.
- **Alt Kenar Çizim Koruması & Dikey Kadraj Kırpması:** Ekranın alt kısmında oluşan yanlış çizimleri ve aşağı doğru sarkmaları önlemek için kamera görüntüsünün alt yaklaşık %10'luk bölgesi etkin çizim alanından ayrıldı; bu özellik ayarlardan isteğe bağlı olarak kapatılıp açılabiliyor.


### f(x) Matematik Grafik Motoru
- **Havadan Canlı Sürgü Kontrolü:** `f(x)` panelindeki canlı parametre sürgüleri havadan çimdikle tutulup sağa-sola sürüklenebilir.
- **Otomatik Sürgü Animasyonu (`▶ / ⏸`):** Parametre değişimlerini derste canlı izletmek için ileri-geri animasyon modu.
- **Yüksek DPI Vektör Etiketler & Çarpı (`*`) İşareti Olmadan Yazım:** Fonksiyon etiketleri ve `K / Y / T` (kök, y-kesişim, tepe) noktaları yüksek çözünürlüklü vektör olarak çizilir; `ax^2 + b`, `mx + c` gibi ifadeler `*` olmadan doğrudan tanınır.
- **Geliştirilmiş Panel Deneyimi:** Açılıp kapanabilen `X-Y Eksen` & `Alan Seç (R)` kontrolleri, canlı sürgüler açıldığında otomatik daralan tuş takımı ve temiz kaydırma görünümü.

### Kamera, Arayüz (Aero Cam) & Ders Araçları
- **Kamera Arka Plan Efektleri & Kalite Seçimi:** Yerel `selfie_segmenter.tflite` modeliyle gerçek zamanlı arka plan bulanıklaştırma ve arka plan kaldırma; Ortam menüsünden tek tıkla `480p / 720p / 1080p` kamera kalitesi geçişi.
- **Aero Cam Tasarım Cilaları:** 3 tema (Açık, Koyu, Kömür) genelinde tutarlı Aero cam arayüz, PDF/Sayfa çekmecesine Aero cam efekti, Serbest modda genişleyen alt dock ve sol alt sayfa/PDF çubuğu.
- **Ders Zamanlayıcısı / Kronometre:** Hızlı süre (`∞`, `1–30 dk`) ve özel dakika/saniye ayarlı cam popover.
- **Akıcı Kullanım:** Tahtada yazmaya başlayınca açık olan Ayarlar çekmecesi otomatik kapanır; uygulama açılışta ekranı tam kaplayacak (`maximized`) şekilde başlar.

### Ders Kaydı (Video & Ses), Güncelleme & Test Altyapısı
- **Kararlı Ses-Görüntü Senkronu & Temiz Ses:** Duvar saati tabanlı kayıt senkronu, yumuşatılmış gürültü azaltma filtresi ve isteğe bağlı ayrı `.mp3` ses kaydı.
- **Araç Çubuklarını Kayda Dahil Etme:** Kayıt menüsündeki yeni seçenekle isterseniz sadece temiz tahta (+ PDF çekmecesi), isterseniz tüm araç çubukları ve paneller Aero camıyla birlikte videoya kaydedilebilir.
- **Yeni Vektör Kayıt İkonu:** Üst çubukta tema uyumlu, keskin vektör kayıt ikonu.
- **Otomatik Güncelleme Bildirimi:** GitHub Releases üzerinden arka planda yeni sürüm kontrolü, Aero bildirim bandı ve Ayarlar'dan manuel kontrol butonu.
- **Test Altyapısı:** Tam izole **309 otomatik birim ve Qt arayüz testi** (`unittest`).

## Varsayılan El Takibi Ayarları (Kilitli)

| Parametre | Varsayılan Değer |
| :--- | :---: |
| `pinch_start` | `0.25` |
| `pinch_end` | `0.31` |
| `sensitivity` | `1.00` |
| `min_cutoff` | `0.85` |
| `beta` | `0.030` |
| `active_margin` | `0.00` |
| `z_weight` | `0.00` |

## Kurulum ve Çalıştırma

### Windows
1. İlk kurulum: `setup.bat`
2. Uygulamayı başlatma: `run.bat`
3. Bağımsız `.exe` oluşturma: `EXE_OLUSTUR.bat`

### Linux (Fedora KDE vb.)
~~~bash
sudo dnf install -y python3.12 portaudio mesa-libGL xcb-util-cursor libxkbcommon-x11 v4l-utils
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt imageio-ffmpeg
QT_QPA_PLATFORM=xcb PYTHONPATH=src python -m geoair
~~~

## Testleri Çalıştırma

~~~powershell
$env:PYTHONPATH = "$PWD\src"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~
