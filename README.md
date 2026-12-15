# GeoAir Studio (V0.7)

Windows i?in kamera tabanl? sanal havada yaz?, geometri, matematik grafi?i ve ders tahtas? uygulamas?.

**Teknoloji Y???n?:** Python 3.12 ? PySide6-Essentials ? MediaPipe ? OpenCV ? SymPy ? PyPDFium2 ? Matplotlib

## V0.7 Yenilikleri

### El Takibi, Yaz?m Hassasiyeti ve Kalibrasyon
- **2B El Takibi (`0.25 / 0.31`):** Tek kamerada derinlik g?r?lt?s?n? ortadan kald?ran saf 2B parmak oran? (`z_weight = 0.00`), One-Euro filtre (`min_cutoff = 0.85`, `beta = 0.030`) ve A/B testleriyle kilitlenen `0.25 / 0.31` varsay?lan e?ikleri.
- **H?zl? B?rakma + `sustained-open` Kesimi:** E?ik a??m?nda 2 karede an?nda kesim; yava? parmak ayr?m?nda 4 karelik `sustained-open` mekanizmas?yla yap??ma ve kuyruk sorununu ?nler.
- **Avu? ??i / Silgi Aray?z Kilidi:** Silgi ve avu? i?i hareketlerinde `600 ms` aray?z kilidi (`PALM_UI_LOCK_NS`) ve `1:1` silgi yar??ap?.
- **Kal?c? `?zel Ayar` ve 7 Alanl? Profil Senkronizasyonu:** Haz?r profiller (`Dengeli El Yaz?s?`, `Yumu?ak`, `H?zl?`, `Klasik`) aras?nda ge?i? yap?ld???nda 7 takip parametresi senkronize g?ncellenir; kullan?c?n?n kendi ?zel ayar? silinmeden saklan?r.
- **G?venli Kalibrasyon (`PinchCalibrator`):** Geni? a??k el ?l??mlerinde e?iklerin a??r? y?kselmesini ?nleyen ?st s?n?r korumas?.
- **ROI Yar?? Durumu D?zeltmesi:** El takibi kare i?leme hatt?ndaki e?zamanl?l?k/ROI yar?? durumu giderildi.

### Aray?z, Temalar ve Kullan?m Deneyimi
- **Birle?ik Ba?lang?? Kart? (`OnboardingCard`):** A??l?? ekran? ve tuval ipu?lar? tek kartta birle?tirildi; canl? kamera taramas?, a??l?r-kapan?r k?sayol ipu?lar? ve oturumluk fare/kalem modu eklendi.
- **3 Tema Birle?tirmesi:** **GoodNotes A??k** (varsay?lan), **Procreate Koyu** ve **Notion Karanl?k** temalar? t?m paneller, popover'lar ve ara? ?ubuklar?yla uyumlu hale getirildi.
- **2x HiDPI Vekt?r Mikrofon ?konlar? ve Bildirim:** Kay?t ara? ?ubu?undaki emojiler 2x HiDPI vekt?r ikonlarla de?i?tirildi; mikrofon a?/kapat i?leminde sa? ?stte `"Mikrofon a??k"` / `"Mikrofon kapal?"` kaps?l bildirimi g?sterilir.
- **Ara? ?ubu?u ve ?mle? D?zeltmeleri:** `AirToolbar` kenar tuza?? giderildi; popover hizalamalar?, spotlight imle?, `text` arac? senkronizasyonu ve kapan??ta zamanlay?c? temizli?i (`closeEvent`) sa?land?.

### Matematik, Otomatik Kurtarma, Kay?t ve Paketleme
- **`SymPy` G?venli?i ve Grafik `Undo/Redo`:** Denklem ayr??t?rma sertle?tirildi, ?izilen grafikler `Stroke.graph_id` ile geri al/yinele ge?mi?ine senkronize edildi ve OCR alfa maskesi iyile?tirildi.
- **Otomatik Kaydetme ve Kurtarma (`Autosave`):** Beklenmedik kapanmalara kar?? otomatik yedekleme ve a??l??ta kurtarma deste?i eklendi.
- **Sayfa K???k Resimleri, PDF ve `RasterCache`:** Sayfa k???k resimleri (thumbnails), g?venli `PyPDFium2`/`PyMuPDF` kaynak kapatma ve `RasterCache` ?izim optimizasyonu yap?ld?.
- **T?rk?e Karakterli Yollarda Sorunsuz MP4 Kay?t:** Windows kullan?c? ad?nda T?rk?e/ASCII-d??? karakter bulunan sistemlerde `%TEMP%` ?zerinden hatas?z video kayd? sa?land?.
- **Tek T?kla Windows `.exe` Paketleme:** `geoair.spec` ve `EXE_OLUSTUR.bat` ile ba??ms?z derleme deste?i eklendi.
- **Test Altyap?s?:** V0.6'daki 144 testten tam izole **228 otomatik birim ve Qt aray?z testine** (`unittest`) ??kar?ld?.

## Varsay?lan El Takibi Ayarlar? (V0.7)

| Parametre | Varsay?lan De?er |
| :--- | :---: |
| `pinch_start` | `0.25` |
| `pinch_end` | `0.31` |
| `sensitivity` | `1.00` |
| `min_cutoff` | `0.85` |
| `beta` | `0.030` |
| `active_margin` | `0.00` |
| `z_weight` | `0.00` |

## Kurulum ve ?al??t?rma

1. ?lk kurulum: `setup.bat`
2. Uygulamay? ba?latma: `run.bat`
3. Ba??ms?z `.exe` olu?turma: `EXE_OLUSTUR.bat`

## Testleri ?al??t?rma

```powershell
$env:PYTHONPATH = "$PWD\src"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
