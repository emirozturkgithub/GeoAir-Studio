# GeoAir Studio V0.6

GeoAir Studio, başparmağınla işaret parmağını birleştirerek veya yalnızca işaret parmağını kaldırarak kamera görüntüsü, Lightboard veya sınıf tahtası üzerinde yazı yazabileceğin modern bir Windows masaüstü tahtasıdır. Tek el takibi bilgisayarın işlemcisinde çalışır ve kamera kareleri bellekte işlenir.

## V0.6 Yenilikleri

- **3 yeni arayüz teması ve ilk açılış tema seçicisi eklendi.** Apple, GoodNotes, Procreate ve Notion tasarım çizgisinden esinlenen **GoodNotes Açık** (varsayılan), **Procreate Koyu** ve **Notion Karanlık** temaları eklendi. İlk açılışta canlı önizlemeli tema seçici karşılar; istediğin zaman **Ayarlar** çekmecesinden temayı değiştirebilirsin.
- **HiDPI / Retina görüntü kalitesi yenilendi.** Renk paleti daireleri, gökkuşağı çemberi, araç ikonları ve sayfa önizlemeleri 2x yüksek çözünürlüklü vektörel anti-aliasing ile yeniden çizildi; Windows ClearType metin kenar haleleri giderildi.
- **Tek tıkla Windows `.exe` derleyici (`EXE_OLUSTUR.bat`) eklendi.** `EXE_OLUSTUR.bat` ve `geoair.spec` ile Python kurulu olmayan Windows bilgisayarlarda doğrudan çalışabilen tek dosya `dist\GeoAirStudio.exe` üretebilirsin. Ayarlar (`geoair_settings.json`) ve otomatik kurtarma dosyası `.exe` yanında kalıcı olarak saklanır.
- **Resim aracı `Belge` olarak genişletildi (PDF + Görsel).** Artık hem çok sayfalı **PDF** belgelerini hem de **PNG, JPG ve JPEG** görsellerini tek menüden açabilir veya doğrudan tahtaya sürükleyip bırakabilirsin.
- **Sayfalar çekmecesi ve alt sayfa çubuğu iyileştirildi.** Sayfa kartları gerçek çizim önizlemelerini gösterir, uzun sayfa adları sağdaki düzenleme/silme düğmelerini taşırmadan kısaltılır ve alt sayfa çubuğu sadeleştirildi (tüm defteri PDF kaydetme özelliği Sayfalar çekmecesinde ve `Ctrl+Shift+P` kısayolunda yer alır).
- **Birim Çember kılavuzuna açılır-kapanır açı etiketleri eklendi.** Kılavuz menüsünden Birim Çember seçildiğinde derece ve radyan etiketlerini tek tıkla açıp kapatabilirsin.
- **Serbest Mod düzenlendi.** Yatay araç çubuğundaki `Metin` ve `Şekil` hizalaması, 9 renkli palet yerleşimi, simetri davranışı ve sayfa çekmecesi geçişleri kararlı hale getirildi.

## Windows kurulumu

1. Arşivi bir klasöre çıkar. [Python 3.12 x64](https://www.python.org/downloads/windows/) kurulu olmalı (`setup.bat` eksikse `winget` ile otomatik kurulum da önerir).
2. Proje klasöründe `setup.bat` çalıştır (isteğe bağlı yerel denklem OCR ağırlıkları için `setup.bat --with-ocr` kullanabilirsin). Betik yerel bir `.venv` oluşturur, sabitlenmiş paketleri kurar ve yaklaşık 7,5 MiB boyutundaki Google modelini indirip SHA-256 ile doğrular.
3. `run.bat` dosyasını aç. İlk açılışta seçicinin dolmasını bekle, ardından **Kamerayı aç** düğmesine bas.
4. *(İsteğe bağlı — Tek Dosya `.exe`)* Başka bir Windows bilgisayarda Python kurmadan çalıştırmak için `EXE_OLUSTUR.bat` dosyasını çalıştırıp `dist\GeoAirStudio.exe` üretebilirsin.
5. Elini kameraya göster ve parmaklarını ayır. İmleci görmek için işaret parmağını hareket ettir. Yazmak için parmak uçlarını birleştir (veya **Çizim Jesti** olarak **Tek Parmak** modunu seçip yalnızca işaret parmağını aç), durmak için bırak.
   - İmleç **gezinirken** içi boş halka, **çizim aktifken** içi aktif kalem rengiyle dolu parlak nokta olarak görünür.
6. **Geliştirici** panelinden pinch hassasiyetini ve filtreyi ayarlayabilirsin.

Kurulumdan sonra internet bağlantısını keserek de kullanabilirsin. Python 3.12 farklı bir konumdaysa PowerShell’de `$env:GEOAIR_PYTHON = 'C:\yol\python.exe'` ayarlayıp `.\setup.bat` çalıştır. Eksik model için [yerel model yönergesine](assets/models/README.md) bak.

## Arayüz Temaları ve Görünümleri (`V`)

- **Temalar:** **GoodNotes Açık** (sıcak kâğıt zemin ve sade beyaz kapsüller — varsayılan), **Procreate Koyu** (nötr grafit koyu) ve **Notion Karanlık** (sıcak mat kömür yüzeyler).
- **Çalışma / Serbest Mod:** Ders anlatımı ve geometri için **Çalışma Modu**, dikkat dağıtmayan çizim ve simetri için **Serbest Mod** bağımsız tuvallerde çalışır.
- **Görünümler (`V`):**
  - **Studio:** Tam araç şeridi, kalem denetimleri, Akıllı Şekil, Kılavuz ve Ortam Ayarları.
  - **Ders:** Sadeleştirilmiş üst şerit ve ferah çalışma alanı.
  - **Odak:** Tam kanvas deneyimi ve yüzen alt kapsül araç çubuğu.
- Kamera, profil, jest (`Çimdik` / `Tek Parmak`), tema ve telemetri kontrolleri **Ayarlar** çekmecesinde yer alır.

## Araçlar ve kısayollar

| Kısayol | İşlem |
| --- | --- |
| `V` | Arayüz görünümünü değiştir (Studio / Ders / Odak) |
| `I` | Giriş kaynağını değiştir (Hibrit / Yalnızca Fare-Kalem / Yalnızca Kamera) |
| `M` | `f(x)` Denklem → Grafik panelini aç veya kapat |
| `R` | El yazısı denklem için OCR alan seçimini (ROI) başlat / iptal et |
| `T` | Araç çubuğu temasını değiştir |
| `B` | Tahta ortam modunu değiştir (Kamera / Lightboard / Tahta / Perde) |
| `K` | Tahta kılavuzunu değiştir (Yok / Kareli / Çizgili / Eksen / Birim Çember) |
| `S` | Akıllı Şekil Düzeltme modunu aç / kapat (ilk `Ctrl+Z` ham çizgiye döner) |
| `G` | En son tamamlanan çizgiyi akıllı şekle dönüştür |
| `Ctrl+Shift+P` | Tüm sayfaları PDF olarak kaydet |
| `Ctrl+Z` | Son çizgiyi, şekli, grafiği, şekil dönüşümünü, silinenleri veya temizlemeyi geri al |
| `Ctrl+Y` / `Ctrl+Shift+Z` | Geri alınan işlemi ileri al |
| `E` | Kalem ve silgi arasında geçiş yap |
| `Ctrl+Shift+Delete` | Tahtayı temizle |
| `F11` / `Esc` | Tam ekranı aç veya kapat |
| `F8` | Geliştirici panelini aç veya kapat |

## Fare, Grafik Kalemi ve Matematik Motoru

- **Doğrudan Fare & Stylus Girişi (`I`):** `Hibrit`, `Yalnızca Fare/Kalem` (kamera kapalıyken sıfır gecikmeyle) ve `Yalnızca Kamera` modları arasından seçim yapılabilir. Grafik kaleminin arka silgi ucu (`PointerType.Eraser`) otomatik silgi olarak çalışır; fare ve el takibi aynı anda çakışmaz ve araç çubuğu tıklamaları tuvale sızmaz.
- **Denklem → Grafik (`M` ve `R`):** [math_engine](src/geoair/math_engine/__init__.py) paketi `SymPy` tabanlı güvenli ayrıştırma (`eval()` yok, örtük çarpma ve LaTeX `\frac`, `\sqrt`, `sin/cos/tan/cot/ln/exp` desteği) ile `1/x` ve `tan(x)` gibi asimptotları bölerek grafiği tahtaya çizer; çakışan denklem etiketleri otomatik olarak boş yuvalara hizalanır. `R` ile seçilen alanda yalnızca el yazısı çizgileri okunur ve grafik seçimi korunur (`setup.bat --with-ocr` ile çevrimdışı `rapid-latex-ocr==0.0.9` ağırlıkları `assets/models/latex_ocr/` altına kurulabilir).
- **Yumruk Koruması & Kalıcı Eşik Ayarı:** Kapalı yumrukta yanlış çizim engellenir; Geliştirici Paneli’nden anlık `pinch_ratio` canlı izlenebilir ve ayrı **Başlangıç / Bırakma eşikleri** yerel JSON yapılandırmasına kaydedilir.

| Profil | İstenen kamera biçimi | Takip girdisi en fazla | Önizleme zamanlayıcısı |
| --- | --- | --- | --- |
| Lite | 640×480, 30 FPS | 320 px genişlik | 30 Hz |
| Balanced | 1280×720, 30 FPS | 480 px genişlik | 45 Hz |
| Studio | 1920×1080, 60 FPS | 640 px genişlik | 60 Hz |

## Geliştirme

PowerShell, proje klasörü:

```powershell
$env:PYTHONPATH = "$PWD\src"
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tools\benchmark.py --profile all --mode realtime --seconds 8
```

- [Mimari ve çizim algoritmaları](docs/ARCHITECTURE.md)
- [Windows, AVX2 ve bağımlılıklar](docs/COMPATIBILITY.md)
- [Ölçümler, tekrar komutları ve 30 dakika testi](docs/BENCHMARK.md)
