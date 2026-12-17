# GeoAir Studio (V0.8)

**GeoAir Studio**, ekstra bir grafik tablete ihtiyaç duymadan standart bir web kamerasıyla havada yazı yazmayı, geometrik şekiller çizmeyi, canlı matematik grafikleri (`f(x)`) incelemeyi ve sesli ders videosu kaydetmeyi sağlayan masaüstü beyaz tahta uygulamasıdır.

- **Ne işe yarar?** Çevrimiçi ders anlatan eğitmenler, ekranda soru çözen öğrenciler ve ders içeriği üretenler için kamerayı akıcı bir çizim ve geometri tahtasına dönüştürür.
- **Tamamen yerel ve gizlilik odaklı:** El takibi (`hand_landmarker.task`) ve kamera arka plan ayırma (`selfie_segmenter.tflite`) modelleri doğrudan bilgisayarınızda çalışır; kamera görüntüsü veya ses hiçbir bulut sunucusuna gönderilmez.
- **Teknoloji Yığını:** Python 3.12 · PySide6-Essentials · MediaPipe · OpenCV · SymPy · PyPDFium2 · Matplotlib

---

## Kurulum ve Çalıştırma

### 1. Kurulumsuz Çalıştırma (Önerilen · Windows `.exe`)
Python veya herhangi bir ek kütüphane kurmanıza gerek yoktur:
1. Sağdaki **Releases** (Sürümler) bölümünden **`GeoAirStudio.exe`** dosyasını indirin.
2. Dosyaya çift tıklayarak doğrudan çalıştırın (el takibi ve arka plan ayırma modelleri `.exe` içine gömülüdür, ek indirme beklemeden çevrimdışı çalışır).

### 2. Kaynak Koddan / Taşınabilir ZIP ile Çalıştırma (Windows)
1. **Releases** bölümünden **`GeoAir-Studio-v0.8.zip`** paketini indirip klasöre çıkarın (veya repoyu klonlayın).
2. İlk kurulum için **`setup.bat`** dosyasını çalıştırın (gerekli Python ortamını otomatik kurar).
3. Uygulamayı başlatmak için **`run.bat`** dosyasına çift tıklayın.
4. İsterseniz kendi bağımsız `.exe` dosyanızı üretmek için **`EXE_OLUSTUR.bat`** dosyasını çalıştırabilirsiniz.

### 3. Linux

**Fedora (KDE):**
~~~bash
sudo dnf install -y git python3.12 portaudio mesa-libGL xcb-util-cursor libxkbcommon-x11 v4l-utils && \
git clone https://github.com/emirozturkgithub/GeoAir-Studio && \
cd GeoAir-Studio && \
python3.12 -m venv .venv && \
.venv/bin/pip install --upgrade pip && \
.venv/bin/pip install -r requirements.txt imageio-ffmpeg && \
OPENCV_LOG_LEVEL=SILENT QT_QPA_PLATFORM=xcb PYTHONPATH=src .venv/bin/python -m geoair.main
~~~

**Ubuntu / Debian (24.04):**
~~~bash
sudo apt update && sudo apt install -y git python3 python3-venv libportaudio2 libgl1 libxcb-cursor0 libxkbcommon-x11-0 v4l-utils && \
git clone https://github.com/emirozturkgithub/GeoAir-Studio && \
cd GeoAir-Studio && \
python3 -m venv .venv && \
.venv/bin/pip install --upgrade pip && \
.venv/bin/pip install -r requirements.txt imageio-ffmpeg && \
OPENCV_LOG_LEVEL=SILENT QT_QPA_PLATFORM=xcb PYTHONPATH=src .venv/bin/python -m geoair.main
~~~

---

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
- **Arayüz Düzeltmeleri (Bugfix):** `F1` Hızlı Rehber & Kısayollar penceresi 3 tema diline (Açık, Koyu, Kömür) uyarlandı, sağ sütundaki metin kesilmeleri giderilip eksik kısayollar (`I`, `R`, `S/G`, `V`, `F8`, `Esc` vb.) eklendi; **Temalar** butonuna açıkken tekrar basıldığında menünün kapanmayıp yeniden açılması hatası düzeltildi.

### Ders Kaydı (Video & Ses), Güncelleme & Test Altyapısı
- **Kararlı Ses-Görüntü Senkronu & Temiz Ses:** Uzun kayıtlarda ses kaymasını önleyen gerçek zamanlı senkron yapısı, yumuşatılmış gürültü azaltma filtresi ve isteğe bağlı ayrı `.mp3` ses kaydı.
- **Araç Çubuklarını Kayda Dahil Etme:** Kayıt menüsündeki yeni seçenekle isterseniz sadece temiz tahta (+ PDF çekmecesi), isterseniz tüm araç çubukları ve paneller Aero camıyla birlikte videoya kaydedilebilir.
- **Yeni Vektör Kayıt İkonu:** Üst çubukta tema uyumlu, keskin vektör kayıt ikonu.
- **Otomatik Güncelleme Bildirimi:** GitHub Releases üzerinden arka planda yeni sürüm kontrolü, Aero bildirim bandı ve Ayarlar'dan manuel kontrol butonu.
- **Test Altyapısı:** Tam izole **309 otomatik birim ve Qt arayüz testi** (`unittest`).

---

## Klavye Kısayolları

| Kısayol | İşlev |
| :--- | :--- |
| `I` | Giriş modu değiştir (El / Fare / Hibrit) |
| `A` / `L` / `E` | Seç & Taşı / Lazer / Silgi |
| `Ctrl + T` | Metin aracı (tahtaya yazı ekle) |
| `M` / `R` | `f(x)` Grafik paneli / Alan Seç (OCR) |
| `S` / `G` | Akıllı Şekil aç-kapat / Son çizimi şekle çevir |
| `V` / `Ctrl + Shift + F` | Ders–Serbest modu / Odak perdesi |
| `B` / `K` / `T` | Ortam / Kılavuz / Tema değiştir |
| `Ctrl + Z` / `Ctrl + Y` | Geri Al / İleri Al (`Ctrl + Shift + Z`) |
| `Delete` / `Backspace` | Seçili çizim veya şekli sil |
| `Ctrl + Shift + Delete` | Tahtayı temizle |
| `Ctrl + V` / `Ctrl + Shift + C` | Resim yapıştır / Tahtayı kopyala |
| `Ctrl + S` | Tahtayı PNG olarak kaydet |
| `Ctrl + Shift + S` / `Ctrl + O` | `.geoair` proje kaydet / aç |
| `Ctrl + Shift + P` | Tüm sayfaları PDF defter yap |
| `PgUp` / `PgDown` | Önceki / Sonraki sayfa |
| `Ctrl + Shift + N` | Yeni sayfa ekle |
| `Sağ Tık + Sürükle` / `Shift + Tekerlek` | Seçili şekil veya görseli döndür (10° adımlı) |
| `F11` / `Esc` | Tam Ekran / Tam ekrandan çık & iptal |
| `F1` / `F8` | Hızlı Yardım Kartı / Geliştirici paneli |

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

## Testleri Çalıştırma

~~~powershell
$env:PYTHONPATH = "$PWD\src"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~
