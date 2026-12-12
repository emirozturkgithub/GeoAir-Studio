# GeoAir Studio V0.6
GeoAir Studio, başparmağınla işaret parmağını birleştirerek veya yalnızca işaret parmağını kaldırarak kamera görüntüsü, Lightboard veya sınıf tahtası üzerinde yazı yazabileceğin modern bir Windows masaüstü tahtasıdır. Tek el takibi bilgisayarın işlemcisinde çalışır ve kamera kareleri bellekte işlenir.

# V0.6 Yenilikleri
3 yeni arayüz teması ve ilk açılış tema seçicisi eklendi. Apple, GoodNotes, Procreate ve Notion tasarım çizgisinden esinlenen GoodNotes Açık (varsayılan), Procreate Koyu ve Notion Karanlık temaları eklendi. İlk açılışta canlı önizlemeli tema seçici karşılar; istediğin zaman Ayarlar çekmecesinden temayı değiştirebilirsin.

HiDPI / Retina görüntü kalitesi yenilendi. Renk paleti daireleri, gökkuşağı çemberi, araç ikonları ve sayfa önizlemeleri 2x yüksek çözünürlüklü vektörel anti-aliasing ile yeniden çizildi; Windows ClearType metin kenar haleleri giderildi.

Tek tıkla Windows .exe derleyici (EXE_OLUSTUR.bat) eklendi. EXE_OLUSTUR.bat ve geoair.spec ile Python kurulu olmayan Windows bilgisayarlarda doğrudan çalışabilen tek dosya dist\GeoAirStudio.exe üretebilirsin. Ayarlar (geoair_settings.json) ve otomatik kurtarma dosyası .exe yanında kalıcı olarak saklanır.

Resim aracı Belge olarak genişletildi (PDF + Görsel). Artık hem çok sayfalı PDF belgelerini hem de PNG, JPG ve JPEG görsellerini tek menüden açabilir veya doğrudan tahtaya sürükleyip bırakabilirsin.

Sayfalar çekmecesi ve alt sayfa çubuğu iyileştirildi. Sayfa kartları gerçek çizim önizlemelerini gösterir, uzun sayfa adları sağdaki düzenleme/silme düğmelerini taşırmadan kısaltılır ve alt sayfa çubuğu sadeleştirildi (tüm defteri PDF kaydetme özelliği Sayfalar çekmecesinde ve Ctrl+Shift+P kısayolunda yer alır).

Birim Çember kılavuzuna açılır-kapanır açı etiketleri eklendi. Kılavuz menüsünden Birim Çember seçildiğinde derece ve radyan etiketlerini tek tıkla açıp kapatabilirsin.

Serbest Mod düzenlendi. Yatay araç çubuğundaki Metin ve Şekil hizalaması, 9 renkli palet yerleşimi, simetri davranışı ve sayfa çekmecesi geçişleri kararlı hale getirildi.

# GeoAir Studio V0.5

GeoAir Studio, başparmağınla işaret parmağını birleştirerek veya yalnızca işaret parmağını kaldırarak kamera görüntüsü, Lightboard veya sınıf tahtası üzerinde yazı yazabileceğin modern bir Windows masaüstü tahtasıdır. Tek el takibi bilgisayarın işlemcisinde çalışır ve kamera kareleri bellekte işlenir.

## V0.5 Yenilikleri

- **Studio ve Ders arayüzleri yenilendi.** Studio, mat antrasit yüzeyler ve ölçülü mavi vurgular kullanır. Ders modu sıcak kâğıt tonlarıyla daha ferah bir çalışma alanı sunar.
- **Tahta Araçları tek menüde toplandı.** Akıllı Şekil, Şekle Dönüştür, Kılavuz ve Ortam Ayarları’na Studio, Ders ve Odak modlarından erişebilirsin.
- **Görsel Aç ve sürükle bırak eklendi.** PNG, JPG ve JPEG görsellerini tahtaya ekleyebilir, çizimlerini görselin üzerinde yapabilir ve görseli kaldırabilirsin. Görseli değiştirmek veya kaldırmak mevcut çizimleri ve geri alma geçmişini korur.
- **Hızlı kalem renkleri tüm modlarda aynı.** Siyah, beyaz, kırmızı ve canlı yeşil (`#00FF00`) seçenekleri Studio, Ders ve Odak’ta kullanılabilir.
- **Studio varsayılan görünüm olarak açılır.** Kamera kapalıyken fare ve kalemle çizim yapılabilir. Kamera açıkken el hareketiyle çizim davranışı sürer.

## Windows kurulumu

1. Arşivi bir klasöre çıkar. [Python 3.12 x64](https://www.python.org/downloads/windows/) kurulu olmalı (`setup.bat` eksikse `winget` ile otomatik kurulum da önerir).
2. Proje klasöründe `setup.bat` çalıştır (isteğe bağlı yerel denklem OCR ağırlıkları için `setup.bat --with-ocr` kullanabilirsin). Betik yerel bir `.venv` oluşturur, sabitlenmiş paketleri kurar ve yaklaşık 7,5 MiB boyutundaki Google modelini indirip SHA-256 ile doğrular.
3. `run.bat` dosyasını aç. İlk açılışta seçicinin dolmasını bekle, ardından **Kamerayı aç** düğmesine bas.
4. Elini kameraya göster ve parmaklarını ayır. İmleci görmek için işaret parmağını hareket ettir. Yazmak için parmak uçlarını birleştir (veya **Çizim Jesti** olarak **Tek Parmak** modunu seçip yalnızca işaret parmağını aç), durmak için bırak.
   - İmleç **gezinirken** içi boş halka, **çizim aktifken** içi aktif kalem rengiyle dolu parlak nokta olarak görünür.
5. **Geliştirici** panelinden pinch hassasiyetini ve filtreyi ayarlayabilirsin.

Kurulumdan sonra internet bağlantısını keserek de kullanabilirsin. Python 3.12 farklı bir konumdaysa PowerShell’de `$env:GEOAIR_PYTHON = 'C:\yol\python.exe'` ayarlayıp `.\setup.bat` çalıştır. Eksik model için [yerel model yönergesine](assets/models/README.md) bak.

## Arayüz Görünümleri (`V`)

Üst başlıktan veya `V` kısayoluyla 3 modern görünüm arasında anında geçiş yapabilirsin:

- **Studio (Varsayılan):** Mat antrasit arayüz; sol araç şeridi ve kalem denetimleriyle birlikte Akıllı Şekil, Kılavuz ve Ortam Ayarları’nı içeren Tahta Araçları paneli.
- **Ders:** Sıcak kâğıt tonlarında çalışma alanı; üst araç şeridinde *Kalem*, *Silgi*, *Şekiller*, *Geri al*, *İleri al*, hızlı renkler ve *Tahta Araçları* bulunur.
- **Odak:** Tam kanvas deneyimi; altta yüzen araç çubuğu, hızlı renkler ve tahtanın sağ üstünde Tahta Araçları paneline erişim bulunur.
- Kamera, profil, jest (`Çimdik` / `Tek Parmak`) ve telemetri kontrolleri **Ayarlar** çekmecesinde yer alır. Tahta ortamı ile kılavuz ayarları **Tahta Araçları** içindedir.
- Hızlı kalem renkleri her modda siyah, beyaz, kırmızı ve canlı yeşildir.

## V0.3 Yenilikleri

- **Özgün Stüdyo Araç Çubuğu (`T` ile tema değiştir):**
  - 3 yerleşik tema: **Obsidian Studio** (varsayılan), **Emerald Chalkboard** ve **Nordic Frosted**.
  - Kalem menüsünde 3 uç tipi (*İnce Uç*, *Kaligrafi*, *Fosforlu*), dairesel renk seçimi (Gökkuşağı + özel renk çemberi dahil) ve 6 kalınlık noktası.
  - Silgi menüsünde orantılı kesikli çember boyutları (`12, 20, 32, 48 px`), Geri Al, İleri Al ve Tahtayı Temizle.
  - Şekiller menüsünde Düz Çizgi, Kesikli Çizgi, Ok, Dikdörtgen, Elips, Üçgen ve **Akıllı Şekil Düzeltme** anahtarı.
  - Hem **pinch dokunuşuyla** hem **0,6 sn bekleterek (dwell)** parmakla seçilebilir; fare tıklaması da desteklenir.
- **Sınıf Tahtası ve Lightboard Ortamları (`B`) + Kılavuz Çizgileri (`K`):**
  - **Canlı Kamera**, **Lightboard** (düşük CPU LUT ile koyu stüdyo derinliği), **Yeşil Tahta**, **Koyu Tahta**, **Yeşil Perde** ve **Mavi Perde** (Chroma Key, parmak uçlarını korur).
  - Statik önbelleğe tek seferde işlenen kılavuzlar: *Yok*, *Kareli Defter*, *Çizgili Tahta*, *Koordinat Ekseni (X-Y)*.
- **Akıllı Geometrik Şekil Tanıma (`S` ve `G`):**
  - `S` ile açılan Akıllı Şekil modunda serbest çizilen doğru parçası (yatay/dikey `±5°` hizalı), üçgen, kare, dikdörtgen, çember ve elipsler otomatik vektörel şekle dönüşür; `S`, `M`, `2` gibi açık harfler bozulmaz.
  - Serbest kalem modunda `G` tuşu en son çizgiyi akıllı şekle dönüştürür; `Ctrl+Z` tek adımda geri alır.

## Araçlar ve kısayollar

| Kısayol | İşlem |
| --- | --- |
| `V` | Arayüz görünümünü değiştir (Studio / Ders / Odak) |
| `I` | Giriş kaynağını değiştir (Hibrit / Yalnızca Fare-Kalem / Yalnızca Kamera) |
| `M` | `f(x)` Denklem → Grafik panelini aç veya kapat |
| `R` | El yazısı denklem için OCR alan seçimini (ROI) başlat / iptal et |
| `T` | Araç çubuğu temasını değiştir (Obsidian / Emerald / Nordic) |
| `B` | Tahta ortam modunu değiştir (Kamera / Lightboard / Tahta / Perde) |
| `K` | Tahta kılavuzunu değiştir (Yok / Kareli / Çizgili / Eksen) |
| `S` | Akıllı Şekil Düzeltme modunu aç / kapat (ilk `Ctrl+Z` ham çizgiye döner) |
| `G` | En son tamamlanan çizgiyi akıllı şekle dönüştür |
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
