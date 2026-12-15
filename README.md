# GeoAir Studio (V0.7)

Windows için kamera tabanlı sanal havada yazı, geometri, matematik grafiği ve ders tahtası uygulaması.

**Teknoloji Yığını:** Python 3.12 · PySide6-Essentials · MediaPipe · OpenCV · SymPy · PyPDFium2 · Matplotlib

## V0.7 Yenilikleri

### El Takibi, Yazım Hassasiyeti ve Kalibrasyon
- **2B El Takibi (`0.25 / 0.31`):** Tek kamerada derinlik gürültüsünü ortadan kaldıran saf 2B parmak oranı (`z_weight = 0.00`), One-Euro filtre (`min_cutoff = 0.85`, `beta = 0.030`) ve A/B testleriyle kilitlenen `0.25 / 0.31` varsayılan eşikleri.
- **Hızlı Bırakma + `sustained-open` Kesimi:** Eşik aşımında 2 karede anında kesim; yavaş parmak ayrımında 4 karelik `sustained-open` mekanizmasıyla yapışma ve kuyruk sorununu önler.
- **Avuç İçi / Silgi Arayüz Kilidi:** Silgi ve avuç içi hareketlerinde `600 ms` arayüz kilidi (`PALM_UI_LOCK_NS`) ve `1:1` silgi yarıçapı.
- **Kalıcı `Özel Ayar` ve 7 Alanlı Profil Senkronizasyonu:** Hazır profiller (`Dengeli El Yazısı`, `Yumuşak`, `Hızlı`, `Klasik`) arasında geçiş yapıldığında 7 takip parametresi senkronize güncellenir; kullanıcının kendi özel ayarı silinmeden saklanır.
- **Güvenli Kalibrasyon (`PinchCalibrator`):** Geniş açık el ölçümlerinde eşiklerin aşırı yükselmesini önleyen üst sınır koruması.
- **ROI Yarış Durumu Düzeltmesi:** El takibi kare işleme hattındaki eşzamanlılık/ROI yarış durumu giderildi.

### Arayüz, Temalar ve Kullanım Deneyimi
- **Birleşik Başlangıç Kartı (`OnboardingCard`):** Açılış ekranı ve tuval ipuçları tek kartta birleştirildi; canlı kamera taraması, açılır-kapanır kısayol ipuçları ve oturumluk fare/kalem modu eklendi.
- **3 Tema Birleştirmesi:** **GoodNotes Açık** (varsayılan), **Procreate Koyu** ve **Notion Karanlık** temaları tüm paneller, popover'lar ve araç çubuklarıyla uyumlu hale getirildi.
- **2x HiDPI Vektör Mikrofon İkonları ve Bildirim:** Kayıt araç çubuğundaki emojiler 2x HiDPI vektör ikonlarla değiştirildi; mikrofon aç/kapat işleminde sağ üstte `"Mikrofon açık"` / `"Mikrofon kapalı"` kapsül bildirimi gösterilir.
- **Araç Çubuğu ve İmleç Düzeltmeleri:** `AirToolbar` kenar tuzağı giderildi; popover hizalamaları, spotlight imleç, `text` aracı senkronizasyonu ve kapanışta zamanlayıcı temizliği (`closeEvent`) sağlandı.

### Matematik, Otomatik Kurtarma, Kayıt ve Paketleme
- **`SymPy` Güvenliği ve Grafik `Undo/Redo`:** Denklem ayrıştırma sertleştirildi, çizilen grafikler `Stroke.graph_id` ile geri al/yinele geçmişine senkronize edildi ve OCR alfa maskesi iyileştirildi.
- **Otomatik Kaydetme ve Kurtarma (`Autosave`):** Beklenmedik kapanmalara karşı otomatik yedekleme ve açılışta kurtarma desteği eklendi.
- **Sayfa Küçük Resimleri, PDF ve `RasterCache`:** Sayfa küçük resimleri (thumbnails), güvenli `PyPDFium2`/`PyMuPDF` kaynak kapatma ve `RasterCache` çizim optimizasyonu yapıldı.
- **Türkçe Karakterli Yollarda Sorunsuz MP4 Kayıt:** Windows kullanıcı adında Türkçe/ASCII-dışı karakter bulunan sistemlerde `%TEMP%` üzerinden hatasız video kaydı sağlandı.
- **Tek Tıkla Windows `.exe` Paketleme:** `geoair.spec` ve `EXE_OLUSTUR.bat` ile bağımsız derleme desteği eklendi.
- **Test Altyapısı:** V0.6'daki 144 testten tam izole **228 otomatik birim ve Qt arayüz testine** (`unittest`) çıkarıldı.

## Varsayılan El Takibi Ayarları (V0.7)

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

1. İlk kurulum: `setup.bat`
2. Uygulamayı başlatma: `run.bat`
3. Bağımsız `.exe` oluşturma: `EXE_OLUSTUR.bat`

## Testleri Çalıştırma

~~~powershell
$env:PYTHONPATH = "$PWD\src"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~