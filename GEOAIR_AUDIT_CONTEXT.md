# GeoAir Studio — Teknik Denetim Bağlam Belgesi (`GEOAIR_AUDIT_CONTEXT.md`)

> **Belge Amacı ve Metodoloji:** Bu belge, GeoAir Studio projesinin bağımsız bir yapay zekâ veya mühendis tarafından kapsamlı teknik denetime tabi tutulabilmesi için yalnızca mevcut kaynak kod, Git geçmişi ve bu ortamda doğrudan çalıştırılan salt-okunur doğrulamalara dayanılarak hazırlanmıştır. Belge boyunca **Doğrulanmış** bulgular ile **Tahmin / Doğrulanmamış** değerlendirmeler açıkça ayrılmıştır. Bu hazırlık aşamasında kaynak koda, bağımlılıklara veya mevcut dosyalara herhangi bir müdahale yapılmamıştır.
>
> **İncelenen Commit:** `02ae35d` (dal: `master`, tarih: `2026-12-07`)

---

## 1. Projenin Amacı ve Mevcut Sürümü

### Amaç (Doğrulanmış)
GeoAir Studio, Windows x64 masaüstü bilgisayarlarda haricî GPU/CUDA gerektirmeden (yalnızca CPU üzerinde) çalışan, kamera tabanlı temassız çizim ve etkileşimli ders/stüdyo tahtası uygulamasıdır. Temel işlevleri:
- Web kamerasından alınan görüntü üzerinde tek el takibi yaparak **Çimdik (Pinch)** veya **Tek Parmak (İşaret)** jestleriyle `1280×720` mantıksal tuval üzerine çizim yapma.
- Doğrudan **fare ve grafik kalemi (`tabletEvent`)** girişiyle (kamera kapalıyken dahi) sıfır gecikmeli hibrit veya yalnızca işaretçi çizimi.
- 6 arka plan/ortam modu (Canlı Kamera, Lightboard, Yeşil/Koyu Sınıf Tahtası, Yeşil/Mavi Perde Chroma Key), 4 tahta kılavuzu (Yok, Kareli, Çizgili, X-Y Koordinat Ekseni) ve 3 arayüz düzeni (`Studio`, `Ders`, `Odak`).
- Serbest çizimlerden geometrik şekil tanıma (`shapes.py`) ve `SymPy` tabanlı **Denklem → Grafik** çizim motoru (`src/geoair/math_engine/`) ile opsiyonel çevrimdışı el yazısı LaTeX OCR desteği.

### Mevcut Sürüm ve Sürüm Tutarsızlığı (Doğrulanmış)
Projede sürüm numarası dosyalar arasında tutarsızdır:
- `src/geoair/__init__.py`: `__version__ = "0.4.0"`
- `README.md`: `# GeoAir Studio V0.4`
- `setup.bat`: `GeoAir Studio v0.4.1 kurulumu baslatiliyor...`
- Git geçmişi: `e430dd6` (`V0.4.1`) commit'inden sonra sürüm etiketi güncellenmeden 8 hata düzeltme/iyileştirme commit'i daha eklenmiştir (`HEAD = 02ae35d`).

---

## 2. Güncel Dosya ve Klasör Mimarisi

*(Doğrulanmış — `.venv/`, `.git/`, `__pycache__/` hariç repo ağacı)*

```text
GeoAir-Studio/
├── .gitignore                        (124 B)
├── BENI_OKU.txt                      (6,975 B)   — Son kullanıcı/testçi Türkçe rehberi
├── GEOAIR_AUDIT_CONTEXT.md           — Bu teknik denetim bağlam belgesi
├── README.md                         (7,120 B)   — Genel proje tanıtımı ve kısayollar
├── requirements.txt                  (503 B)     — Sabitlenmiş çekirdek Python bağımlılıkları
├── requirements-ocr.txt              (382 B)     — Opsiyonel çevrimdışı OCR bağımlılıkları
├── run.bat                           (553 B)     — .venv ile uygulamayı başlatır
├── setup.bat                         (5,116 B)   — Python 3.12 x64 .venv kurulumu + model indirme
├── assets/
│   └── models/
│       ├── README.md                 (1,158 B)   — Model kaynağı ve SHA-256 doğrulama bilgisi
│       └── hand_landmarker.task      (7,819,105 B, .gitignore içinde, çalışma dizininde mevcut)
├── docs/
│   ├── ARCHITECTURE.md               (10,401 B)  — Mimari dokümantasyon (kısmen güncel değil; bkz. Bölüm 11)
│   ├── BENCHMARK.md                  (6,569 B)   — Eski sentetik ölçüm tablosu ve test prosedürü
│   └── COMPATIBILITY.md              (4,716 B)   — Windows/AVX2 uyumluluk notları (kısmen güncel değil)
├── src/
│   └── geoair/
│       ├── __init__.py               (3 satır)
│       ├── board.py                  (446 satır)
│       ├── camera.py                 (123 satır)
│       ├── config.py                 (8 satır)
│       ├── drawing.py                (678 satır)
│       ├── filtering.py              (53 satır)
│       ├── geometry.py               (288 satır)
│       ├── gestures.py               (373 satır)
│       ├── icons.py                  (151 satır)
│       ├── mailbox.py                (79 satır)
│       ├── main.py                   (12 satır)
│       ├── observations.py           (15 satır)
│       ├── pipeline.py               (103 satır)
│       ├── profiles.py               (19 satır)
│       ├── raster.py                 (645 satır)
│       ├── settings.py               (25 satır)
│       ├── shapes.py                 (308 satır)
│       ├── telemetry.py              (123 satır)
│       ├── toolbar.py                (1,007 satır)
│       ├── tracking.py               (95 satır)
│       ├── ui.py                     (1,685 satır)
│       └── math_engine/              (MediaPipe bağımlılığı olmayan alt paket)
│           ├── __init__.py           (17 satır)
│           ├── coords.py             (45 satır)
│           ├── ocr.py                (175 satır)
│           ├── panel.py              (165 satır)
│           ├── parser.py             (230 satır)
│           ├── sampler.py            (86 satır)
│           └── worker.py             (25 satır)
├── tests/
│   ├── test_core.py                  (676 satır, 28 test)
│   ├── test_gestures.py              (1,032 satır, 27 test)
│   ├── test_math_engine.py           (373 satır, 9 test)
│   ├── test_native.py                (264 satır, 6 test)
│   ├── test_shapes.py                (266 satır, 6 test)
│   └── test_ui_layouts.py            (89 satır, 2 test)
└── tools/
    ├── benchmark.py                  (320 satır)
    ├── check_native.py               (95 satır)
    ├── install_model.py              (39 satır)
    └── install_ocr_model.py          (54 satır)
```

Toplam Python kod hacmi (Doğrulanmış): `src/geoair/` altında 28 dosya / **6,964 satır**, `tests/` altında 6 dosya / **2,700 satır**, `tools/` altında 4 dosya / **508 satır**.

---

## 3. Kullanılan Teknolojiler, Kütüphaneler ve Sürümleri

### Çalışma Zamanı Hedefi (Doğrulanmış)
- **İşletim Sistemi / Mimari:** Windows x64 (`setup.bat` AMD64 / 64-bit kontrolü zorunlu kılar; `camera.py` Windows için `DSHOW`/`MSMF`, diğer platformlar için `AUTO` seçer ancak kurulum/dağıtım yalnızca Windows hedeflidir).
- **Python:** CPython `3.12` x64 zorunlu (`setup.bat` tarafından sıkı kontrol edilir). Mevcut geliştirme ortamında doğrulanan sürüm: **Python `3.12.14` AMD64**, **Windows 11 (`10.0.26200`)**.

### Çekirdek Bağımlılıklar (`requirements.txt` — Doğrulanmış)
Aşağıdaki paketlerin tamamı `requirements.txt` içinde sabitlenmiş ve mevcut `.venv` içinde aynı sürümlerle kurulu olduğu doğrulanmıştır:

| Paket | Sürüm | `src/geoair/` İçinde Doğrudan Kullanım | Notlar |
| :--- | :--- | :--- | :--- |
| `mediapipe` | `0.10.32` | Evet (`tracking.py`) | Tasks API `HandLandmarker`, CPU delegesi (TFLite XNNPACK) |
| `opencv-contrib-python` | `4.11.0.86` | Evet (`camera.py`, `tracking.py`, `board.py`) | Tek OpenCV dağıtımı (MediaPipe gereksinimi); `cv2.LUT`, `GaussianBlur`, `cvtColor`, `VideoCapture` |
| `numpy` | `1.26.4` | Evet (`board.py`, `math_engine/ocr.py`, `math_engine/sampler.py`) | NumPy 1.x serisi |
| `PySide6-Essentials` | `6.8.3` | Evet (`ui.py`, `board.py`, `raster.py`, `icons.py`, `toolbar.py`, `math_engine/panel.py`, `worker.py`) | Yalnızca Essentials (`QWidget`/`QPainter` CPU raster) |
| `shiboken6` | `6.8.3` | Dolaylı (PySide6) | PySide6 bağlayıcı katmanı |
| `psutil` | `7.0.0` | Evet (`telemetry.py`, opsiyonel fallback mevcut) | RSS bellek ölçümü; yoksa Win32 `psapi` `ctypes` yedeği kullanılır |
| `sympy` | `1.14.0` | Evet (`math_engine/parser.py`, `sampler.py`) | Güvenli denklem ayrıştırma ve `lambdify` |
| `mpmath` | `1.3.0` | Dolaylı (`sympy`) | Saf Python |
| `Pillow` | `11.3.0` | Yalnızca opsiyonel OCR (`math_engine/ocr.py`) | Kırpılan ROI görüntüsünü bellekte PNG baytlarına çevirir |
| `absl-py`, `flatbuffers`, `sounddevice`, `cffi`, `pycparser`, `matplotlib`, `contourpy`, `cycler`, `fonttools`, `kiwisolver`, `packaging`, `pyparsing`, `python-dateutil`, `six` | `2.3.1`, `25.9.23`, `0.5.3`, `1.17.1`, `2.22`, `3.10.3`, `1.3.2`, `0.12.1`, `4.58.5`, `1.4.8`, `25.0`, `3.2.3`, `2.9.0.post0`, `1.17.0` | Hayır (`src/geoair/` doğrudan import etmez) | MediaPipe'ın geçişli (transitive) bağımlılıklarının sabitlenmiş pinleri (`check_native.py` native uzantı yükleme kontrolü yapar) |

### Opsiyonel Çevrimdışı OCR Bağımlılıkları (`requirements-ocr.txt` — Doğrulanmış)
- `onnxruntime==1.20.1`, `tokenizers==0.23.3`, `PyYAML==6.0.4`, `chardet==7.7.0`, `requests==2.34.2`, `tqdm==4.70.1`
- `rapid-latex-ocr==0.0.9` (`setup.bat --with-ocr` içinde `--no-deps` ile kurulur; böylece `opencv-contrib-python` üzerine ikinci bir `opencv-python` paketi yazılmaz).
- **Mevcut `.venv` durumu (Doğrulanmış):** Yukarıdaki OCR Python paketleri `.venv` içinde kuruludur, **ancak** `assets/models/latex_ocr/` klasörü ve 4 ONNX/tokenizer ağırlık dosyası (`image_resizer.onnx`, `encoder.onnx`, `decoder.onnx`, `tokenizer.json`) disk üzerinde **mevcut değildir**.

### Yerel Model Dosyaları (Doğrulanmış)
- `assets/models/hand_landmarker.task`: Google MediaPipe Hand Landmarker float16 v1 (`7,819,105` bayt). Diskteki dosyanın SHA-256 özeti `fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1` olarak doğrulandı (`tools/install_model.py` ile birebir eşleşiyor).

---

## 4. Uçtan Uca Veri Akışı (Kameradan Ekrana)

*(Doğrulanmış — `camera.py`, `mailbox.py`, `pipeline.py`, `tracking.py`, `gestures.py`, `drawing.py`, `raster.py`, `board.py`, `ui.py` kaynak kodundan)*

```text
[Kamera Donanımı]
   │  cap.read() + perf_counter_ns() + BGR normalizasyonu (GeoAir-Camera thread)
   ▼
LatestFrame (tek yuvalı slot, Condition lock; eski kare ezilir → overwritten++)
   ├──► peek()  ───────────────────────────────────────────┐ (yalnızca fallback / pointer_only / diyalog)
   │                                                       │
   ▼ claim(after=seq)  (GeoAir-Tracking thread)            │
HandTrackingEngine.detect(frame.pixels, time_ns, tracking_width)
   │  aspect-korumalı cv.resize → BGR→RGB → VideoTimestamps(ms) → MediaPipe detect_for_video
   ▼
CameraPipeline._track():
   ├─ 1) _tracked_frames.append(frame)   [deque(maxlen=8), Lock altında]
   └─ 2) Observations.publish(HandObservation)  [deque(maxlen=8), Lock altında]
             │
             ▼ drain()  (Ana UI Thread — QTimer PreciseTimer: 30/45/60 Hz)
MainWindow._tick():
   ├─ 1) Gözlem döngüsü (her kabul edilen HandObservation için):
   │      ├─ GestureEngine.update(observation)
   │      │    ├─ PinchMetrics / FingerPosture + is_fist()
   │      │    ├─ 75/25 pinch anchor karışımı + Fit.cover → raw_cursor
   │      │    ├─ OneEuroFilter.update(raw_cursor, time_ns) → filtered_cursor
   │      │    └─ Durum makinesi → tuple[PenEvent("begin"|"point"|"end")]
   │      ├─ AirToolbar hit-test (begin) & 600 ms hover dwell kontrolü
   │      ├─ ROI modu aktifse roi_rect güncelleme → bitişte OcrWorker(QThread)
   │      └─ StrokeEngine.handle(event, start_ratio) → ActiveStroke / ActiveShape / Silgi
   ├─ 2) Senkron kare seçimi:
   │      └─ session.tracked_frame(latest_obs.time_ns) → Board.set_frame(frame)
   │         (gözlem yoksa ve <=150 ms ise mevcut senkron kare tutulur; >150 ms ise frames.peek() fallback)
   │         Board.set_frame() → _normalize_bgr() → Lightboard LUT / Chroma Key → QImage(BGR888)
   └─ 3) Board.update() → Board.paintEvent():
          ├─ RasterCache.update(drawing, guide, guide_light, camera_backdrop)
          ├─ Katman kompozisyonu (Fit.inside → 1280×720 mantıksal uzay):
          │    1. Arka plan dolgusu
          │    2. Kamera görüntüsü (Fit.cover + opsiyonel yatay ayna scale(-1,1))
          │    3. Sınıf tahtası opaklık perdesi (%65–%85)
          │    4. RasterCache.static (kılavuzlar + bitmiş çizgiler + şekiller + grafik etiketleri)
          │    5. RasterCache.active (aktif çizginin stable kısmı) + canlı active.tail / active_shape
          │    6. AirToolbar (dock + açık popover)
          │    7. Göstergeler: 21 el eklemi (opsiyonel), ROI çerçevesi, imleç, geliştirici ham/filtreli nokta, kamera rozeti
          └─ Telemetry.rendered(perf_counter_ns())
```

### Fare ve Grafik Kalemi Paralel Akışı (Doğrulanmış)
`Board.mousePress/Move/ReleaseEvent` ve `tabletEvent`, pencere koordinatını `Fit.inside.unproject()` ile `1280×720` tahta uzayına çevirir. Araç çubuğu tarafından yakalanmayan olaylar `OneEuroFilter` ve `GestureEngine`'i tamamen atlayarak doğrudan `StrokeEngine.handle()` metoduna iletilir. `_pointer_active = True` iken el takibi `PenEvent` olayları ve imleç çizimi kilitlenir; `QPointingDevice.PointerType.Eraser` algılandığında geçici silgi aracına geçilip bırakıldığında eski araca dönülür.

---

## 5. El Takibi ve Gesture Recognition Algoritmaları

### El Takibi (`src/geoair/tracking.py` — Doğrulanmış)
- **Model ve Mod:** MediaPipe Tasks `HandLandmarker`, `RunningMode.VIDEO`, `num_hands=1`, `Delegate.CPU`.
- **Güven Eşikleri:** `min_hand_detection_confidence=0.45`, `min_hand_presence_confidence=0.45`, `min_tracking_confidence=0.35`.
- **Ön İşleme:** Görüntü genişliği profilin `tracking_width` sınırından (Lite: `320`, Balanced: `480`, Studio: `640`) büyükse `cv2.INTER_AREA` ile en-boy oranı korunarak küçültülür, ardından `BGR→RGB` çevrilir.
- **Zaman Damgası:** `VideoTimestamps`, oturumun ilk karesinden itibaren tamsayı milisaniye üretir ve `last_ms = max(last_ms + 1, ...)` ile MediaPipe `VIDEO` modunun tekdüze artan zaman şartını garanti eder.
- **Çıktı Doğrulaması:** 21 noktanın `(x, y)` değerleri `isfinite` değilse tespit boşaltılır; derinlik (`z`) değerleri sonlu değilse `depths = ()` yapılır. Handedness skoru kullanılmaz.

### Gesture Durum Makinesi (`src/geoair/gestures.py` — Doğrulanmış)
`GestureEngine` iki çizim modunu destekler (`"pinch"` varsayılan, `"index"` tek parmak):

1. **Çimdik Modu (`mode="pinch"`):**
   - **Kurulum (Arming):** El ilk göründüğünde veya sıfırlandıktan sonra çizime izin verilmeden önce açık el gerekir (`armed = start_ratio >= end`). Yumruk (`fist`) algılandığında `armed = False` yapılır ve başlangıç sayacı sıfırlanır.
   - **Başlatma Onayı (Anti-False-Start):**
     - `start_ratio <= start` olduğunda başlangıç çıpası (`close_since`, `close_point`, `close_raw_point`, `close_marginal`) kaydedilir.
     - Normal onay süresi: `CLOSE_CONFIRM_NS = 24 ms`.
     - Sınırda yakınlaşma (`start_ratio > start - 0.04`): `CLOSE_MARGINAL_CONFIRM_NS = 55 ms`.
     - Başlangıç kayma koruması: Çıpadan ham imleç uzaklığı `MAX_START_DRIFT = 75.0 px` değerini (veya yakınlaşma sınırda başladı/kaldıysa `start_ratio > start - 0.06` için `MAX_MARGINAL_START_DRIFT = 42.0 px` değerini) aşarsa çıpa sıfırlanıp o kareye yeniden yerleştirilir.
     - Onaylandığında aynı karede `("begin", close_since, close_point)` ve `("point", time_ns, cursor)` yayınlanır.
   - **Bırakma / Çizgi Sonlandırma Koşulları (aktifken):**
     - `clear_open`: `ratio >= end + RELEASE_CLEAR_MARGIN` (`end + 0.10`) → anında keser.
     - `confirmed_open`: Sınırda açılma (`end <= ratio < end + 0.10`) yeni nokta eklemeden kalemi dondurur (`_pending_release_frames += 1`) ve sonraki karelerle onaylar:
       - Tekrar kapanma eğilimi (`dr <= -0.004`): `3` bekleme karesi gerekir.
       - Hızlı hareket sıyırması (`ratio < end + 0.05` ve `jump_dist >= 8.0 px`): `2` bekleme karesi gerekir.
       - Normal sınırda açılma: `1` ek onay karesi gerekir.
     - `fast_opening`: `ratio >= start + 0.65*(end - start)`, `dr >= 0.025` ve `opening_rate >= 1.2 /s` koşulu `2` ardışık kare sağlanırsa eşik altında dahi hızlı bırakma tetiklenir.
     - `jump_release`: `jump_dist > JUMP_LIMIT` (`0.12 × 1280 = 153.6 px`) ve `opening_tendency` (`ratio > start` veya `dr >= 0.03`).
     - `fist_confirmed`: Gerçek yumruğun en az `FIST_END_FRAMES = 3` ardışık kare **ve** `FIST_END_NS = 150 ms` sürmesi gerekir. Tek/iki karelik belirsiz yumruk şüphesinde yeni nokta eklenmez ancak aktif çizgi bölünmez.

2. **Tek Parmak Modu (`mode="index"`, `geometry.finger_posture`):**
   - Bilekten (0) parmak ucuna ve PIP eklemine olan 3B izotropik uzaklık oranlarını (`d(0, tip) / d(0, pip)`) kullanır (elin dönmesine dayanıklı).
   - Başlatma: `index_ext >= 1.22` ve orta/yüzük/serçe `<= 1.10` ve başparmak kapalı (`not (thumb_spread >= 0.64 and thumb_ext >= 1.12)`), `24 ms` onay sonrası.
   - Bırakma: `index_ext < 1.12` veya herhangi bir diğer parmağın `>= 1.18` (başparmak `spread >= 0.72 & ext >= 1.15`) olması durumunda 1 karede bırakır.

3. **Yumruk Algılama (`geometry.is_fist`):**
   - Yalnızca tüm dört parmak (`işaret, orta, yüzük, serçe`) birlikte `ext < 0.92`, `d(mcp, tip) < 0.65 * palm` **ve** `d(0, tip) < 1.32 * palm` şartlarını sağladığında `True` döner (önceki sürümlerdeki tek başına bükülü işaret parmağının yumruk sanılması hatası kaldırılmıştır). `d(6, 8) < 0.05 * palm` olan dejenere sentetik veriler için koruma vardır.

4. **Kısa El Kaybı Köprüleme (`_handle_missing`):**
   - `MAX_BRIEF_LOSS_FRAMES = 2` kare ve `BRIEF_LOSS_NS = 95 ms` altındaki anlık tespit kayıpları çizgiyi bölmez.
   - El geri döndüğünde son ham konumdan `REAPPEAR_RESET_LIMIT = 128.0 px` (`0.10 × 1280`) uzakta belirirse çizgi güvenli biçimde kapatılıp sıfırlanır.
   - İki gözlem arası `TRACKING_GAP_NS = 250 ms` aşılırsa durum makinesi sıfırlanır.

---

## 6. Pinch Detection ve Kalibrasyon Mekanizması

### Pinch Metrikleri (`src/geoair/geometry.py`, `gestures.py` — Doğrulanmış)
- **3B İzotropik Uzaklık (`_iso_distance`):** Normalize koordinatlardaki en-boy farkı `dx = (a.x - b.x) * aspect`, `dy = a.y - b.y` ile düzeltilir. 21 derinlik değeri geçerliyse `dz = (a.z - b.z) * aspect * z_weight` (`z_weight = 0.38`) eklenerek 3B Öklid uzaklığı alınır.
- **Avuç Ölçeği (`palm`):** `max(d(0, 9), d(5, 17) * 1.25)`. Avuç öne eğildiğinde bilek–orta kök (`0–9`) kısaldığı için avuç genişliği (`5–17 × 1.25`) taban ölçek olarak kullanılır. `palm < 0.012` ise ölçüm reddedilir.
- **Başlangıç Oranı (`start_ratio`):** `d(4, 8) / palm` (başparmak ucu – işaret ucu).
- **Aktif Tutma Oranı (`ratio` — DIP destekli + avuç stabilizasyonu):**
  - Çizim aktifken başparmak ucu işaret parmağının yan/DIP yastığına kayabildiği için anatomik geçerlilik sağlanıyorsa (`0.02*palm < d78 < 0.45*palm`, `d67 + d78 <= 1.35 * d68`, `i_ext < 1.28`), başparmağın `7–8` doğru parçasına olan en kısa 3B uzaklığı (`d_seg`) hesaplanır ve `hold_distance = 0.5 * (tip_distance + d_seg)` kullanılır.
  - `_active_palm`, aktif çizim sırasında yukarı yönde `0.35`, aşağı yönde `0.08` oranında sönümlenerek (`0.82 * _active_palm` alt sınırıyla) avuç küçülmesi kaynaklı yapay oran sıçramalarını bastırır; `ratio = hold_distance / max(metrics.palm, _active_palm)`.
- **Eşikler:** `DEFAULT_PINCH_START = 0.30`, `DEFAULT_PINCH_END = 0.40`. Etkin eşikler `start = pinch_start * sensitivity`, `end = max(start + 0.04, pinch_end * sensitivity)` şeklinde hesaplanır.
- **Görsel Yakınlık Geri Bildirimi:** `GestureEngine.pinch_closeness`, `ratio` değeri `[start, end + 0.16]` aralığında azaldıkça `0.0 → 1.0` üretir; `raster.draw_cursor` gezinme halkasını küçültüp vurgu rengine kaydırır.

### Kalibrasyon Mekanizması (Doğrulanmış — Sınırlarıyla Birlikte)
- **Otomatik/rehberli kalibrasyon sihirbazı YOKTUR** (kullanıcıdan açık el / kapalı çimdik örneği toplayıp eşik öneren bir akış bulunmamaktadır).
- **Mevcut mekanizma tamamen manueldir:** Geliştirici Paneli (`F8`) içindeki spinbox'larla şu 5 parametre değiştirilebilir:
  - `Başlangıç eşiği`: `0.12 – 0.45` (varsayılan `0.30`)
  - `Bırakma eşiği`: `0.20 – 0.60` (varsayılan `0.40`, otomatik `>= başlangıç + 0.04` zorlanır)
  - `Pinch hassasiyeti`: `0.60 – 1.50` (varsayılan `1.00`)
  - `Kesim frekansı (Hz)`: `0.30 – 8.00` (varsayılan `1.85`)
  - `Hıza duyarlılık (β)`: `0.000 – 0.250` (varsayılan `0.015`)
- **Tanı araçları:** Canlı `pinch_ratio` metin göstergesi (`_update_live_ratio_label`) ve Geliştirici Paneli açıkken tuvalde görünen ham (`#f59e0b`) vs filtreli (`#22d3ee`) imleç noktaları (`draw_debug_cursors`).
- **Kalıcılık:** Değişiklikler `src/geoair/settings.py` üzerinden atomik `.tmp → replace` yöntemiyle kök dizindeki `geoair_settings.json` dosyasına kaydedilir (ayna, jest modu ve giriş modu dahil). `deadband` (`1.0 px`) ve `z_weight` (`0.38`) arayüzden veya ayar dosyasından değiştirilemez.

---

## 7. Koordinat Dönüşümleri, Smoothing, Interpolation ve Jitter Önleme

*(Doğrulanmış — `geometry.py`, `filtering.py`, `gestures.py`, `drawing.py`, `raster.py`, `math_engine/coords.py`)*

1. **Koordinat Dönüşümleri:**
   - **Kamera → Mantıksal Tahta (`1280×720`):** `Fit.cover(frame_size, (1280, 720))` kullanılır (`scale = max(tw/sw, th/sh)`). Bu sayede `4:3` (`640×480`) kameralar dahi tahtanın tüm köşelerine ulaşır; görüntü dikeyde/yatayda taşan kenarlardan kırpılır. Yatay ayna açıksa `x → 1 - x` uygulanır ve sonuç `[0, 1280] × [0, 720]` aralığına kırpılır.
   - **Mantıksal Tahta → Pencere:** `Board.paintEvent` ve `_board_point`, `Fit.inside((1280, 720), (widget_w, widget_h))` (letterbox) ile oranı koruyarak ölçekler.
   - **Tahta ↔ Matematik Uzayı:** `MathCoordinateSystem` varsayılan `x_range = (-10.0, 10.0)`, `pixels_per_unit = 64.0`, orijin `(640.0, 360.0)`, `y_range = (-5.625, 5.625)` kullanır ve `raster.draw_guides(..., "axes")` çizgileriyle 1:1 hizalıdır.

2. **Çimdik Noktası Stabilizasyonu (`gestures.py`):**
   - Çimdik modunda oran `end` altına indikçe çimdik referans noktası, işaret ucundan (`8`) başparmak ucuna (`4`) doğru en fazla `%25` (`75% işaret + 25% başparmak`) doğrusal olarak karıştırılır; parmak ayrılırken oran açıldıkça ağırlık tekrar `%100` işaret ucuna döner.

3. **One Euro Filter (`filtering.py`):**
   - Varsayılan parametreler: `min_cutoff = 1.85 Hz`, `beta = 0.015`, `derivative_cutoff = 1.0 Hz`, `deadband = 1.0 px`.
   - Gerçek `dt = (time_ns - prev_time_ns) * 1e-9` kullanır; X ve Y eksen hızlarını ayrı hesaplayıp ayrı uyarlanabilir kesim frekansı (`min_cutoff + beta * |v|`) uygular.
   - `0 < dist < deadband` aralığında filtre katsayısını `dist / deadband` ile orantılı sönümleyerek durgun elde mikro titreşimi (jitter) bastırır.

4. **Örnek Seyreltme, Eğri İnterpolasyonu ve Kuyruk Temizliği:**
   - **Mesafe filtresi (`drawing.py`):** `ActiveStroke.append()`, önceki noktaya uzaklığı `< 0.65 px` olan yeni örnekleri eklemez.
   - **Eğri interpolasyonu (`raster.py`):** `_build_smooth_path()`, ardışık noktaların orta noktalarını düğüm olarak alıp kuadratik Bézier (`QPainterPath.quadTo`) çizer (`marker` tek renk ve `highlighter` için geçerlidir; `fountain` ve `rainbow` kalemleri segment bazlı `drawLine` kullanır).
   - **Bırakma kuyruğu kırpma (`ActiveStroke.finalized`):** Çizgi açılmayla (`opening=True`) bittiğinde, son `RELEASE_TRIM_NS = 140 ms` penceresinde 2 geçişli temizlik uygulanır:
     - *Geçiş 1 (en çok 3 nokta):* `> 45 px` ani savrulma (`is_fling`), geri dönüş (`cos_angle < 0`) veya açılma oranıyla (`ratio > start + 0.05`) birlikte keskin kırılma (`cos < 0.25` veya hız sıçraması).
     - *Geçiş 2 (en çok `TAIL_POINTS = 6` nokta):* `<= 45 px` toplam uzunluktaki çok noktalı ters yönlü kancalar (öncesinde `>= 8 px` kiriş referansı aranır) veya duraklama sonrası açılma sıçramaları (`inst_len < 16 px`, `onset_step > 22 px`, hız `> 2.5x`, `ratio >= start + 0.07`).

---

## 8. Çizim Motoru, Vektörel ve Raster Katmanların Çalışma Mantığı

### Vektörel Katman (`src/geoair/drawing.py`, `src/geoair/shapes.py` — Doğrulanmış)
- **Veri Yapıları:**
  - `Sample(point, time_ns, ratio)`
  - `ActiveStroke`: `stable: list[Sample]` ve `tail: deque[Sample]`. `append()` sırasında `len(tail) >= 6` (`TAIL_POINTS`) veya yaş `>= 55 ms` (`TAIL_NS`) olan noktalar `tail`'dan `stable`'a aktarılır.
  - `Stroke` (değişmez/frozen): `uid`, `samples`, `color`, `width`, `bounds`, `pen_type`, `shape`, `angle`, `label`, `label_point`, `is_graph`.
  - `UndoAction`: `added`, `removed`, `added_many` alanlarıyla tek çizgi, toplu silme, tahta temizleme, şekil dönüşümü veya çok dallı denklem grafiğini tek geri alma birimi olarak tutar.
- **Bellek ve Geçmiş Sınırları:** Tek çizgi en fazla `MAX_STROKE_POINTS = 4,096` nokta; tahta toplamı en fazla `MAX_HISTORY_POINTS = 40,000` nokta; undo/redo yığınları en fazla `MAX_HISTORY_ACTIONS = 32` işlem veya `40,000` ağırlık birimi.
- **Silgi:** Önce AABB `bounds` çakışmasını kontrol eder, ardından `segment_distance` ile süpürülen silgi segmenti ile çizgi/şekil kenar parçaları arasındaki uzaklığı `eraser_radius + effective_width/2` ile karşılaştırır (çizgi bazlı silme; kısmi parça silme değil).
- **Akıllı Şekil Tanıma (`shapes.py`):** Serbest çizimleri izotropik uzayda doğru (`±5°` yatay/dikey hizalama), üçgen, kare, dikdörtgen (Ramer-Douglas-Peucker çokgen sadeleştirme) veya PCA tabanlı dönme-değişmez çember/elips olarak tanır; açık harfleri (`S`, `M`, `2`) kapanma boşluğu ve izoperimetrik dairesellik (`< 0.25`) eşikleriyle eler. Akıllı modda (`S`) otomatik dönüşüm iki undo kaydı oluşturur (1. `Ctrl+Z` ham çizgiye döner).

### Raster Katman (`src/geoair/raster.py`, `src/geoair/board.py` — Doğrulanmış)
- `RasterCache`, iki adet `QImage(1280, 720, Format_ARGB32_Premultiplied)` offscreen katmanı tutar:
  - **`static` katmanı:** Tahta kılavuzlarını (`draw_guides`), tamamlanmış tüm `Stroke` nesnelerini ve çakışmayan denklem etiket rozetlerini (`layout_label_rects`) taşır. Yeni çizgi tamamlandığında yalnızca `strokes[static_count:]` artımlı olarak çizilir. Revizyon (`undo/redo/erase/clear/convert/graph`) veya kılavuz/arka plan değiştiğinde tüm `static` katmanı şeffaf doldurulup yeniden inşa edilir (`static_rebuilds += 1`).
  - **`active` katmanı:** Devam eden çizginin `stable` kısmını artımlı olarak (`active_count`) çizer; `active.tail` kısmı her karede doğrudan `QPainter` ile üstüne çizilir.
  - **Özel durum (`highlighter`):** Yarı saydam (`alpha=96`) fosforlu kalemde üst üste bindirme lekesini önlemek için `active` katmanı kullanılmaz; `draw()` içinde her boyama karesinde `list(active.stable) + list(active.tail)` tek bir `QPainterPath` olarak yeniden çizilir.
- **Ölçekleme Notu:** `RasterCache.resize()` metodu tanımlı ve test edilmiş olmasına rağmen, `Board` pencere boyutu/DPI değiştiğinde bu metodu çağırmaz; raster önbellek çalışma zamanında sabit `1280×720` çözünürlükte kalır ve `QPainter.scale` ile pencereye ölçeklenir.

---

## 9. Threading, Multiprocessing ve Ana UI Döngüsü

### Multiprocessing (Doğrulanmış)
- Uygulama çekirdeğinde (`src/geoair/`) **`multiprocessing` kullanılmamaktadır**. (Yalnızca yardımcı araç `tools/check_native.py` ve `setup.bat` tanılama için `subprocess.run` çağırır.)

### İş Parçacıkları ve Zamanlayıcılar (Doğrulanmış)

| Bileşen | Tür | Yaşam Süresi | Görevi ve Senkronizasyonu |
| :--- | :--- | :--- | :--- |
| **Ana UI Thread** | Qt Event Loop | Uygulama boyu | `MainWindow`, `Board`, `GestureEngine`, `StrokeEngine`, `AirToolbar`, fare/tablet olayları, Lightboard/Chroma Key görüntü işleme, `QPainter` çizimi |
| **`display_timer`** | `QTimer` (`PreciseTimer`) | Kamera/tarama açıkken | `MainWindow._tick()` çağırır. Periyot: Lite `33 ms` (30 Hz), Balanced `22 ms` (45 Hz), Studio `17 ms` (60 Hz) |
| **`metrics_timer`** | `QTimer` | Geliştirici Paneli açıkken | `1000 ms` aralıkla `Telemetry.snapshot()` ve `ProcessMeter.sample()` okuyup metrik etiketlerini günceller |
| **`GeoAir-Camera`** | `threading.Thread` (daemon) | Kamera oturumu boyu | `CameraEngine.run()` içinde bloklayıcı `cap.read()` okur, `LatestFrame.publish()` (Condition lock) ile yayınlar |
| **`GeoAir-Tracking`** | `threading.Thread` (daemon) | Kamera oturumu boyu | `LatestFrame.claim()` bekler → `HandTrackingEngine.detect()` → `_tracked_frames.append()` (`Lock`) → `Observations.publish()` (`Lock`) |
| **`GeoAir-CameraScan`** | `threading.Thread` (daemon) | Başlangıç / Yenile sırasında | Windows'ta indeks `0..4 × (DSHOW, MSMF)` taraması yapar; sonucu `Queue(maxsize=1)` üzerinden `_tick()`'e iletir |
| **`OcrWorker`** | `QThread` | ROI OCR çağrısı sırasında | `recognize_equation_image()` fonksiyonunu UI dışında çalıştırır; sonucu `finished_ocr` Qt sinyaliyle döndürür |

### Kamera–İmleç Senkronizasyonu (`02ae35d` — Doğrulanmış)
`_tick()` önce `session.output.drain()` ile gözlemleri işler, ardından `session.tracked_frame(latest_obs.time_ns)` üzerinden o gözlemin üretildiği tam `Frame` nesnesini alıp `board.set_frame()` çağırır. Gözlem gelmeyen ara tick'lerde son gözlem üzerinden `SYNC_FALLBACK_NS = 150 ms` geçmediyse senkron kare korunur (canlı kameraya 1 kare öne atlanmaz); `150 ms` aşılırsa veya ilk açılışta `session.frames.peek()` canlı akışına dönülür. Canlıdan tekrar senkrona geçerken `matched.sequence >= board.frame.sequence` şartıyla geriye kare sıçraması engellenir.

---

## 10. CPU, GPU ve RAM Kullanımını Etkileyebilecek İşlemler

### CPU Maliyet Merkezleri (Doğrulanmış)
1. **MediaPipe `HandLandmarker` CPU Çıkarımı (`tracking.py`):** TFLite XNNPACK delegesi üzerinden çalışır; sistemin birincil CPU tüketicisidir. `tracking_width` (`320 / 480 / 640`) küçültme (`cv2.INTER_AREA`) ve `BGR→RGB` maliyetini etkiler.
2. **Ana UI Thread'inde Chroma Key (`board.py:apply_chroma_key`):** Yeşil/Mavi Perde modları seçildiğinde her görüntülenen karede **tam kamera çözünürlüğünde** (Studio'da `1920×1080`) `cv2.cvtColor(BGR→HSV)`, `int16` kanal aritmetiği, `cv2.GaussianBlur(5×5)` ve `float32` alfa karıştırması **ana Qt thread'inde** çalışır. *(Tahmin: Studio 1080p veya eski CPU'larda UI akıcılığını ciddi düşürebilir; gerçek donanımda ölçülmemiştir.)*
3. **Fosforlu Kalem (`highlighter`) Aktif Çizim Yeniden Çizimi (`raster.py`):** Uzun bir fosforlu çizgide her boyama karesinde tüm `stable + tail` noktaları sıfırdan `QPainterPath` ile çizilir (`O(N)` per paint).
4. **Statik Katman Yeniden İnşası (`RasterCache.update`):** Silgi, geri al, ileri al, temizle veya kılavuz değişiminde tahtadaki tüm çizgiler (`40,000` noktaya kadar) tek seferde yeniden rasterize edilir.
5. **Kamera Taraması (`list_cameras`):** 10 adet seri `cv2.VideoCapture` aç/kapa denemesi (arka planda çalışır ancak sürücüye bağlı olarak birkaç saniye sürebilir).

### GPU Kullanımı (Doğrulanmış)
- **Sıfır GPU hızlandırma:** MediaPipe açıkça `Delegate.CPU` kullanır; OpenCV CPU wheel'idir; Qt arayüzü `QWidget`/`QPainter` CPU raster kullanır (`QOpenGLWidget`, CUDA, DirectML veya Vulkan kullanımı yoktur).

### RAM Kullanımı ve Bellek Ayak İzi (Doğrulanmış Kaynaklar)
- **`RasterCache`:** 2 adet `1280×720×4 B` `QImage` ≈ **7.37 MiB** (sabit).
- **Kare Tamponları:**
  - `CameraPipeline._tracked_frames`: `deque(maxlen=8)`. Normal akışta eşleşen kareden eskiler silindiği için 1–2 kare tutar (~2.8–5.5 MiB @ 720p); yoğun gecikmede 8 kareye kadar çıkabilir (1080p BGR'de en kötü durum ~47.5 MiB; 720p'de ~21.1 MiB; 480p'de ~7.0 MiB).
  - `LatestFrame` (1 kare) + `Board._raw_pixels` & `_pixels` (1–2 kare; Chroma Key/Lightboard aktifken kopya üretilir) + Chroma Key `_backdrop_cache` (1 kare).
- **Vektör Geçmişi:** En fazla `40,000` aktif nokta + `40,000` undo/redo ağırlık noktası (Python `Sample` dataclass nesneleri).
- **OCR Önbelleği (`math_engine/ocr.py`):** Opsiyonel OCR bir kez çalıştırıldığında `_OCR_CACHE` modül düzeyinde `LaTeXOCR` (ONNX Runtime oturumları) örneğini süreç kapanana kadar bellekte tutar; manuel serbest bırakma mekanizması yoktur. Ayrıca `render_handwriting_roi_bw()` her çağrıda geçici bir `1280×720` `QImage` ve bellek içi PNG tamponu ayırır.
- **Runtime Tabanı (Tahmin / Doğrulanmamış):** PySide6 + MediaPipe + TFLite model (~7.5 MiB) + OpenCV süreç çalışma kümesi (RSS) gerçek kamera akışıyla bu ortamda henüz ölçülmemiştir.

---

## 11. Bilinen Hatalar, Teknik Borçlar ve Tamamlanmamış Özellikler

### Bilinen Hatalar ve Davranışsal Sınırlar (Doğrulanmış)
1. **Gerçek video kaydında kalan bölünmeler:** `ekraan0.mp4` tekrar oynatma testinde Adım A+B+C sonrası `2` hızlı yeniden başlama bölünmesi (`f=181→183`, `f=412→415`) ve `1` adet `<=2` noktalı mini çizgi hâlâ oluşmaktadır.
2. **Sürücü bloklanması:** `CameraEngine.capture()` içindeki `cap.read()` çağrısı Windows kamera sürücüsünde askıda kalırsa `shutdown()` / `join()` sürücü dönene kadar iş parçacığını zorla sonlandıramaz.
3. **Kare senkronizasyonu gecikme/akıcılık takası:** `ui.py` takip edilen kareyi gösterip gözlem yoksa `150 ms`'ye kadar önceki kareyi tuttuğu için, takip FPS'si düşük makinelerde kamera önizlemesi kamera FPS'sinden değil takip FPS'sinden akar (imleç–el kaymasını sıfırlamak karşılığında).
4. **Chroma Key UI thread yükü:** `apply_chroma_key` ana UI thread'inde çalışır (bkz. Bölüm 10).
5. **Çalışma zamanı `assert` kullanımı:** `drawing.py` ve `gestures.py` içinde iş mantığı kontrolü için `assert` kullanılmıştır (`python -O` ile devre dışı kalır).

### Teknik Borçlar (Doğrulanmış)
1. **Dokümantasyon ve sürüm kayması:**
   - `__version__ = "0.4.0"` (`__init__.py`), `v0.4.1` (`setup.bat`), `V0.4` (`README.md`) birbiriyle uyumsuzdur.
   - `docs/ARCHITECTURE.md` eski parametreleri listelemektedir (`pinch_start=0.26/0.36`, `palm_w*1.15`, `min_cutoff=1.35`, `beta=0.005`, `deadband=1.2`, `<=80 ms` kayıp köprüsü, `50 ms` kuyruk kırpma, anında yumruk kesimi, işaret ucu sabit referansı, letterbox kamera projeksiyonu). Gerçek kod artık farklıdır (`0.30/0.40`, `palm_w*1.25`, `1.85/0.015/1.0`, `95 ms`, `140 ms`, 3 kare/150 ms yumruk, 75/25 pinch karışımı, `Fit.cover`, DIP tutma uzaklığı, takip karesi senkronizasyonu).
   - `docs/BENCHMARK.md` hâlâ `17 geçti, 4 atlandı` eski sonucunu; `docs/COMPATIBILITY.md` ise bağımlılıkların geliştirme ortamına kurulamadığını bildirmektedir.
2. **Monolitik UI dosyaları:** `src/geoair/ui.py` (`1,685` satır) ve `src/geoair/toolbar.py` (`1,007` satır) yüksek sorumluluk yoğunluğuna sahiptir (stil, 3 düzen, kamera yaşam döngüsü, jest yönlendirme, OCR akışı, telemetri, kısayollar tek sınıfta).
3. **Ölü kod / küçük hijyen eksikleri:** `gestures.py` içinde `pinch_ratio` kullanılmadan import edilmektedir ve `self.open_since` alanı hiç değer atanmadan yalnızca `None`'a sıfırlanmaktadır.
4. **OCR ağırlıklarında SHA-256 doğrulaması eksik:** `tools/install_model.py` SHA-256 doğrulaması yaparken `tools/install_ocr_model.py` GitHub Releases'tan indirdiği 4 dosya için özet (checksum) kontrolü yapmaz.
5. **Doğrudan kullanılmayan sabitlenmiş bağımlılıklar:** `requirements.txt` MediaPipe'ın geçişli bağımlılıklarını (`matplotlib`, `sounddevice` vb.) üst düzeyde tutmaktadır.
6. **HiDPI / dinamik raster ölçekleme eksikliği:** `RasterCache.resize()` `Board` tarafından hiç çağrılmaz; yüksek çözünürlüklü ekranlarda `1280×720` raster büyütülerek çizilir.

### Tamamlanmamış / Eksik Özellikler (Doğrulanmış)
- Rehberli/otomatik el-çimdik kalibrasyon sihirbazı yok.
- `assets/models/latex_ocr/` ağırlıkları kurulu değil; gerçek el yazısı denklem OCR doğruluğu/hızı ölçülmemiş.
- Tahtayı dışa aktarma (PNG / SVG / PDF kaydetme) özelliği yok.
- Çok değişkenli veya kapalı denklemler (`x^2 + y^2 = 1`) desteklenmiyor; koordinat ekseni yakınlaştırma/kaydırma (`x_range` her zaman sabit `[-10, 10]`) yok.
- Fiziksel web kamerası ile 30 dakikalık kararlılık/bellek sızıntısı testi ve hedef eski donanım doğrulamaları yapılmamış.

---

## 12. Kurulum ve Çalıştırma Prosedürleri

*(Doğrulanmış — `setup.bat`, `run.bat`, `requirements*.txt`)*

### Kurulum (`setup.bat`)
1. Proje kök klasöründe `setup.bat` çalıştırılır:
   - Python `3.12` x64 arar (`py -3.12-64`, `py -3.12`, standart kurulum yolları veya `GEOAIR_PYTHON` ortam değişkeni). Bulamazsa etkileşimli modda `winget` ile kurulum önerir (`--no-pause` ile duraklama kapatılabilir).
   - `.venv` oluşturur ve `pip install --only-binary=:all: -r requirements.txt` çalıştırır (kaynaktan derleme yasaktır).
   - `pip check` çalıştırır; `rapid-latex-ocr` kaynaklı bilinen `opencv-python` eksikliği uyarısını kasıtlı olarak yoksayar (çünkü `opencv-contrib-python` zaten `cv2` sağlar).
   - `tools\install_model.py` ile `assets\models\hand_landmarker.task` dosyasını indirir ve SHA-256 doğrulaması yapar.
2. **Opsiyonel çevrimdışı OCR kurulumu:** `setup.bat --with-ocr` ek olarak:
   - `requirements-ocr.txt` paketlerini kurar,
   - `rapid-latex-ocr==0.0.9` paketini `--no-deps --only-binary=:all:` ile kurar,
   - `tools\install_ocr_model.py` ile 4 OCR ağırlık dosyasını `assets\models\latex_ocr\` altına indirir.

### Çalıştırma (`run.bat`)
- `PYTHONPATH=%CD%\src` ayarlayarak `.venv\Scripts\python.exe -m geoair.main` komutunu çalıştırır.

### Geliştirme ve Tanılama Komutları (PowerShell)
```powershell
# Tüm birim ve offscreen Qt/MediaPipe testleri
$env:PYTHONPATH = "$PWD\src"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

# Yerel uzantı, OpenCV CPU dispatch, Qt raster ve MediaPipe CPU duman testi
.\.venv\Scripts\python.exe -B tools\check_native.py

# AVX2'siz sistemde zorunlu doğrulama (yalnızca AVX2=False donanımda geçer)
.\.venv\Scripts\python.exe -B tools\check_native.py --require-no-avx2

# Sentetik veya video/kamera benchmark aracı
.\.venv\Scripts\python.exe -B tools\benchmark.py --source synthetic --mode realtime --seconds 8 --profile all
```

---

## 13. Mevcut Testler ve Gerçekten Ölçülmüş Performans Sonuçları

### A. Bu Denetimde Doğrudan Çalıştırılıp Doğrulanan Testler
**Ortam:** Windows 11 (`10.0.26200`) AMD64, Python `3.12.14`, AVX2: `True`, `QT_QPA_PLATFORM=offscreen`.

1. **Otomatik Test Paketi (`unittest discover -s tests`):**
   - **Sonuç:** **78 / 78 test GEÇTİ**, 0 hata, 0 atlama (`Ran 78 tests in 5.262s — OK`).
   - Dosya bazında dağılım:
     - `tests/test_core.py`: **28 test** (mailbox, pipeline, kare-gözlem eşleştirme, One Euro, çizim/undo/40k sınırı, kamera format normalizasyonu, toolbar dwell, sentetik benchmark).
     - `tests/test_gestures.py`: **27 test** (3B derinlik pinch, DIP tutma, avuç stabilizasyonu, doğal bükülü çimdik, yumruk koruması, sınırda bırakma, yanlış başlangıç/sıyırma engelleme, çok kareli kanca kırpma + `3`/`5` eğri koruma, tek parmak modu, imleç ve geliştirici hata ayıklama noktaları).
     - `tests/test_math_engine.py`: **9 test** (SymPy güvenli ayrıştırıcı, kod enjeksiyonu reddi, asimptot bölme, çoklu parabol etiket hizalama, `OcrWorker` QThread, çevrimdışı OCR ağ engelli testi, fare/kalem kilidi, MediaPipe bağımsızlık AST kontrolü).
     - `tests/test_native.py`: **6 test** (Qt `RasterCache` yeniden inşa & artımlı aktif katman, profil değişimi & kamera kapanışı, araç çubuğu/şekil render, UI takip karesi senkronizasyonu & stall fallback, yerel MediaPipe `hand_landmarker.task` CPU çıkarımı).
     - `tests/test_shapes.py`: **6 test** (16:9 & 4:3 izotropik şekil tanıma, eğik elipsler, `S`/`M`/`2` açık harf koruması, akıllı şekil 2 adımlı undo, tahta modları & temalar).
     - `tests/test_ui_layouts.py`: **2 test** (Studio/Ders/Odak düzenleri, alt kapsül araç çubuğu yerleşimi).
2. **Yerel Bileşen Duman Testi (`tools/check_native.py`):**
   - **Sonuç:** Çıkış kodu `0` (`Yerel kütüphaneler, Qt raster ve MediaPipe CPU çıkarımı çalıştı.`).
   - Raporlanan OpenCV CPU derleme bilgisi:
     - `OpenCV Baseline: SSE SSE2 SSE3`
     - `OpenCV Dispatched code generation: SSE4_1 SSE4_2 AVX FP16 AVX2`
   - MediaPipe çıktısı: `INFO: Created TensorFlow Lite XNNPACK delegate for CPU.`
3. **Kayıtlı Gerçek El Videosu Tekrar Oynatma Ölçümü (Doğrulanmış, repo dışı scratch aracıyla):**
   - Girdi: `ekraan0.mp4` (`1387` kare, `960×540`, `30 FPS`), MediaPipe ile bir kez `tracking_width=480` çözünürlükte önbelleklenen landmark gözlemleri `GestureEngine` + `StrokeEngine` üzerinden tekrar oynatılmıştır.
   - `f6ceb93` (temel durum): `strokes=32`, `quick_rebegin_splits=6`, `tiny_strokes(<=2pts)=3`, `total_points=386`.
   - `02ae35d` (güncel durum): `strokes=24`, `quick_rebegin_splits=2`, `tiny_strokes(<=2pts)=1`, `total_points=565`.
   - *Sınır notu:* Bu ölçüm yalnızca önbelleklenmiş landmark'lar üzerinde jest/çizgi bölünme kalitesini ölçer; canlı kamera FPS, model gecikmesi veya RAM ölçümü değildir.

### B. Repoda Kayıtlı Eski Ölçümler (`docs/BENCHMARK.md` — Bu Denetimde Yeniden Çalıştırılmadı)
- `docs/BENCHMARK.md`, önceki bir sürümde yalnızca **sentetik** el noktalarıyla (MediaPipe, OpenCV kamera ve Qt raster **hariç**) alınmış yüksek hacimli işlem hızı (~`133k–141k FPS` max mod, ~`0.045–0.067 ms` realtime mod, ~`21–25 MiB` RSS) verilerini içerir. Bu rakamlar gerçek kamera + MediaPipe + Qt uygulamasının performansını temsil **etmez**.

### C. Henüz Gerçekleştirilmemiş Ölçümler (Açıkça Doğrulanmamış)
- Fiziksel web kamerasıyla canlı takip FPS, MediaPipe model çıkarım ms (P50/P95/P99), uçtan uca gecikme ve gerçek uygulama RAM kullanımı ölçülmemiştir.
- `docs/BENCHMARK.md` içinde tanımlı 30 dakikalık yerel kamera kararlılık/bellek sızıntısı testi yapılmamıştır.
- Gerçek el yazısı görüntüleri üzerinde `rapid-latex-ocr` doğruluk/hız testi yapılmamıştır.
- Hedef eski/düşük donanımlı sistemlerde (ThinkPad X230 / i5-3230M / AVX2 yok, 10. nesil i3 / 8 GB) hiçbir performans veya kararlılık testi yapılmamıştır.

---

## 14. Önceki Sürümlerden Yapılan Önemli Değişiklikler

*(Doğrulanmış — `git log` geçmişinden kronolojik özet)*

1. **`5a28d23` (v0.3):** 3 temalı yüzer `AirToolbar`, sınıf tahtası / Lightboard / Chroma Key ortamları, statik önbellekli kılavuzlar ve akıllı geometrik şekil tanıma (`shapes.py`).
2. **`6d94fa6`:** Hızlı bırakma, sıçrama koruması, 3B derinlikli pinch, dolu/boş aktif imleç ve Tek Parmak (`index`) çizim modu.
3. **`ee1798c` & `34a75d8` & `abee647` (v0.4):** `Studio / Ders / Odak` arayüz düzenleri, saf monokrom koyu palet, vektörel ikonlar (`icons.py`), ayarlar çekmecesi ve `BENI_OKU.txt`.
4. **`09a3c8b`:** One Euro Filter + deadband, kuadratik Bézier çizim, dengeli kuyruk kırpma (`3`/`5` koruma), `Fit.cover` 4:3 tam erişim ve 600 ms hover dwell koruması.
5. **`23bebb8`:** Fare ve grafik kalemi (`tabletEvent`) desteği, 3 giriş modu (`hybrid` / `pointer_only` / `camera_only`), bağımsız `math_engine` (SymPy ayrıştırıcı, asimptot bölen örnekleyici, `EquationPanel`, `OcrWorker`).
6. **`e430dd6` & `9badaa2` (v0.4.1):** Yumruk koruması (`is_fist`), kalıcı `geoair_settings.json` ayarları, çevrimdışı `setup.bat --with-ocr` ve `install_ocr_model.py`, ROI el yazısı/grafik ayrımı, çakışmayan grafik etiket yerleşimi, `setup.bat` içinde `rapid-latex-ocr` `pip check` istisnası.
7. **`f6ceb93`:** `is_fist()` içindeki tek başına bükülü işaret parmağı (`OR`) hatasının kaldırılması (`AND` + avuç yakınlığı) ve Geliştirici Paneli ham/filtreli tanı imleçleri.
8. **`8d119da` → `aac095a` → `9c6efeb` → `e8b0df8` (video analizi 1–4. adımlar):** Sınırda bırakma onayı (`RELEASE_CLEAR_MARGIN=0.10`), süreli yumruk sonlandırma (`150 ms` / 3 kare), doğal çimdik eşikleri (`0.30/0.40`), `palm_w * 1.25`, `OneEuroFilter(1.85, 0.015, deadband=1.0)`, `75/25` çimdik karışımı, `95 ms` kayıp köprüsü, MediaPipe güven ayarı (`0.45/0.45/0.35`) ve gezinme halkasında `pinch_closeness` geri bildirimi.
9. **`2bc2b66` (Adım A):** `PinchMetrics` ile 3B DIP destekli tutma uzaklığı, aşağı sönümlü `_active_palm` ve kapanmaya dönüş/hareket sıyırması onay sayacı.
10. **`c5bbf1c` (Adım B):** Yumruk sonrası `armed=False`, `55 ms` sınırda başlangıç onayı, `75/42 px` başlangıç kayma koruması (`close_marginal`) ve `TAIL_NS=55 ms` korunarak `ActiveStroke.finalized()` üzerinde `140 ms` çok kareli kanca + açılma savrulması temizliği.
11. **`02ae35d` (Adım C):** `CameraPipeline.tracked_frame(time_ns)` ve `MainWindow._tick()` içinde kamera karesi ile el takibi gözleminin zaman damgalı senkronizasyonu (`150 ms` stall fallback ile).

---

## 15. Kritik Kaynak Dosyalarının Görevleri

*(Doğrulanmış)*

| Dosya | Satır | Temel Sorumluluk ve Ana Sınıflar / Fonksiyonlar |
| :--- | ---: | :--- |
| `src/geoair/main.py` | 12 | Giriş noktası (`main()`); bağımlılık yoksa Türkçe hata mesajı verir, aksi halde `ui.run()` çağırır. |
| `src/geoair/config.py` | 8 | `ROOT`, `MODEL_PATH`, `BOARD_SIZE = (1280, 720)`, `TRACKING_GAP_NS = 250 ms`, `Point` tipi. |
| `src/geoair/profiles.py` | 19 | `Lite`, `Balanced`, `Studio` donanım profilleri ve `CAMERA_SIZES`. |
| `src/geoair/camera.py` | 123 | `list_cameras()`, `CameraEngine` — OpenCV `VideoCapture`, MJPG seçimi, tek kare tampon isteği, GRAY/BGRA→BGR normalizasyonu, kopma algılama. |
| `src/geoair/mailbox.py` | 79 | `Frame`, `LatestFrame` (tek yuvalı `Condition` slotu), `Observations` (8 kapasiteli kilitli kuyruk). |
| `src/geoair/observations.py` | 15 | `HandObservation` değişmez veri sınıfı (`time_ns`, `frame_size`, `landmarks`, `depths`, `detected`). |
| `src/geoair/tracking.py` | 95 | `HandTrackingEngine`, `VideoTimestamps`, `require_model()` — MediaPipe Tasks CPU çıkarımı. |
| `src/geoair/pipeline.py` | 103 | `CameraPipeline` — `GeoAir-Camera` ve `GeoAir-Tracking` iş parçacıkları, `_tracked_frames` zaman damgalı kare tamponu. |
| `src/geoair/geometry.py` | 288 | `Fit` (`inside`/`cover`/`project`/`unproject`), `pinch_metrics()`, `pinch_ratio()`, `finger_posture()`, `is_fist()`, segment mesafeleri. |
| `src/geoair/filtering.py` | 53 | `OneEuroFilter` — gerçek `dt` ve `deadband` destekli 2B adaptif alçak geçiren filtre. |
| `src/geoair/gestures.py` | 373 | `GestureEngine`, `PenEvent` — Çimdik ve Tek Parmak durum makineleri, yanlış başlangıç/bölünme/yumruk korumaları. |
| `src/geoair/drawing.py` | 678 | `StrokeEngine`, `ActiveStroke`, `ActiveShape`, `Stroke`, `UndoAction` — vektör çizim, 2 geçişli bırakma kırpma, silgi, 40k/32 limitli undo/redo, ROI sınıflandırma. |
| `src/geoair/shapes.py` | 308 | `recognize_shape()`, `RecognizedShape` — izotropik RDP çokgen + PCA elips/çember + doğru tanıma (sıfır Qt/MediaPipe bağımlılığı). |
| `src/geoair/raster.py` | 645 | `RasterCache`, `draw_samples()`, `_build_smooth_path()`, `draw_shape()`, `draw_guides()`, `draw_cursor()`, `draw_debug_cursors()`, `layout_label_rects()`. |
| `src/geoair/board.py` | 446 | `Board(QWidget)`, `apply_lightboard()`, `apply_chroma_key()` — kamera + tahta + araç çubuğu + gösterge kompozisyonu, fare/tablet girişi. |
| `src/geoair/toolbar.py` | 1,007 | `AirToolbar`, `THEMES`, `draw_toolbar()` — 3 temalı saf `QPainter` yüzer araç çubuğu, popover menüler, 600 ms dwell seçimi. |
| `src/geoair/icons.py` | 151 | Saf `QPainter` vektörel UI ikon üreticisi (`tool_icon`, `app_logo_icon`). |
| `src/geoair/ui.py` | 1,685 | `MainWindow`, `run()` — 3 arayüz görünümü (`Studio/Ders/Odak`), QSS temaları, ayarlar çekmecesi, geliştirici paneli, `_tick()` senkronizasyonu, OCR/denklem orkestrasyonu. |
| `src/geoair/settings.py` | 25 | `load_settings()`, `save_settings()` — atomik `geoair_settings.json` okuyucu/yazıcı. |
| `src/geoair/telemetry.py` | 123 | `Telemetry`, `ProcessMeter`, `latency()`, `resident_bytes()` — 4 saniyelik kayan pencere FPS/P50/P95/P99/CPU/RAM ölçümü. |
| `src/geoair/math_engine/coords.py` | 45 | `MathCoordinateSystem` — tahta pikselleri ↔ matematiksel `(x, y)` dönüşümü. |
| `src/geoair/math_engine/parser.py` | 230 | `parse_equation()` — `eval()` içermeyen SymPy güvenli ayrıştırıcı ve LaTeX normalleştirici. |
| `src/geoair/math_engine/sampler.py` | 86 | `sample_equation()` — NumPy vektörel örnekleme ve düşey asimptot dal ayırma. |
| `src/geoair/math_engine/ocr.py` | 175 | `is_ocr_ready()`, `extract_roi_bw_image()`, `render_handwriting_roi_bw()`, `recognize_equation_image()` — çevrimdışı `rapid-latex-ocr` sarmalayıcı. |
| `src/geoair/math_engine/worker.py` | 25 | `OcrWorker(QThread)` — OCR çıkarımını UI thread dışına taşır. |
| `src/geoair/math_engine/panel.py` | 165 | `EquationPanel(QFrame)` — 3 temaya uyumlu yüzer denklem giriş/düzenleme paneli. |
| `tools/benchmark.py` | 320 | Sentetik, video veya kamera kaynağıyla CLI performans/etiket doğruluk benchmark aracı. |
| `tools/check_native.py` | 95 | Windows AVX2 bayrağı + izole alt süreçte yerel kütüphane, Qt raster ve MediaPipe CPU duman testi. |
| `tools/install_model.py` | 39 | Google `hand_landmarker.task` indiricisi ve SHA-256 doğrulayıcısı. |
| `tools/install_ocr_model.py` | 54 | Opsiyonel `RapidLaTeXOCR` 4 ağırlık dosyası indiricisi (SHA-256 kontrolü yok). |

---

## 16. Düşük Donanımlı ve AVX2 Desteklemeyen Bilgisayarlarla Uyumluluk Durumu

### Doğrulanmış Tasarım ve Bulgular
- **GPU/CUDA bağımlılığı yok:** Tüm iş akışı (MediaPipe CPU delegesi, OpenCV CPU wheel, Qt `QPainter` CPU raster) haricî ekran kartı olmadan çalışacak şekilde tasarlanmıştır.
- **Lite profili:** `640×480` kamera, `320 px` takip genişliği ve `30 Hz` önizleme zamanlayıcısı ile eski donanımlar için yük azaltma seçeneği sunar.
- **OpenCV CPU derleme profili (Doğrulanmış):** `opencv-contrib-python==4.11.0.86` tekerleği `Baseline: SSE SSE2 SSE3` ve çalışma zamanı seçmeli `Dispatched: SSE4_1 SSE4_2 AVX FP16 AVX2` bildirmektedir; yani OpenCV'nin kendisi yalnızca baseline SSE3 gerektirir ve AVX2'yi çalışma zamanında seçer.
- **Saf Python bileşenler:** `sympy==1.14.0` ve `mpmath==1.3.0` saf Python paketleridir; AVX2 riski taşımaz.
- **Doğrulama aracı mevcut:** `tools/check_native.py --require-no-avx2`, Windows 10 2004+ (`build >= 19041`) üzerinde `IsProcessorFeaturePresent(40)` ile AVX2 yokluğunu doğrulayıp izole alt süreçte tüm yerel modülleri ve MediaPipe çıkarımını test ederek `0xC000001D` (`STATUS_ILLEGAL_INSTRUCTION`) çökmesini yakalamak üzere yazılmıştır.

### Doğrulanmamış Riskler ve Tahminler (Açıkça Test Edilmemiş)
- **AVX2 desteklemeyen gerçek bir işlemcide (örn. ThinkPad X230 / Intel Core i5-3230M Ivy Bridge) HİÇ TEST EDİLMEMİŞTİR.** Mevcut geliştirme makinesi `AVX2: True` bildirmektedir.
- **Prebuilt wheel AVX2 riski (Tahmin / Doğrulanmamış):**
  - `mediapipe==0.10.32` (TFLite XNNPACK Windows x64 wheel),
  - `numpy==1.26.4` (OpenBLAS),
  - `PySide6-Essentials==6.8.3`,
  - opsiyonel `onnxruntime==1.20.1`,
  - geçişli native paketler (`matplotlib`, `contourpy`, `kiwisolver`, `Pillow`, `cffi`, `sounddevice`)
  platform etiketlerinde minimum SIMD komut setini belirtmez. Bunlardan herhangi biri AVX2'siz CPU'da çalışma zamanı dağıtımı olmadan AVX2 komutu yürütürse uygulama `0xC000001D` ile çöker.
- **Düşük donanımda gerçek FPS ve bellek performansı (Doğrulanmamış):**
  - 2 çekirdekli eski bir işlemcide MediaPipe CPU çıkarım hızının `Lite` profilinde 20–30 FPS hedefine ulaşıp ulaşmadığı ve toplam RSS'nin 200 MiB altında kalıp kalmadığı ölçülmemiştir.
  - Özellikle **Chroma Key (Yeşil/Mavi Perde)** modunun ana UI thread'inde çalışması ve `Studio` (`1080p / 60 Hz`) profili düşük donanımlı sistemlerde yüksek CPU kullanımı ve kare düşüşü riski taşır.
- **Windows N sürümleri:** `MSMF` kamera arka ucu için Media Feature Pack gerekebilir (`DSHOW` alternatif olarak sunulur).

---

## 17. Bağımsız Denetim İçin Paylaşılabilecek Dosyalar

### Güvenlik ve Gizlilik Tarama Özeti (Doğrulanmış)
Takip edilen tüm kaynak, test, araç, betik ve dokümantasyon dosyaları taranmıştır:
- API anahtarı, parola, gizli erişim belirteci (token), e-posta adresi veya kişisel sistem yolu **bulunmamıştır** (yalnızca `tokenizer.json` dosya adı ve `parser.py` içindeki güvenlik yasaklı-kelime listesi genel anahtar kelime taramasına takılmıştır).

### Paylaşım Kapsamına Alınabilecek Dosyalar (Temiz Denetim Paketi)
Aşağıdaki **50 metin/kod dosyası** (tüm izlenen repo dosyaları + bu belge) bağımsız teknik denetim için güvenle paylaşılabilir:

- **Kök dizin:**
  - `GEOAIR_AUDIT_CONTEXT.md`
  - `README.md`
  - `BENI_OKU.txt`
  - `requirements.txt`
  - `requirements-ocr.txt`
  - `setup.bat`
  - `run.bat`
  - `.gitignore`
- **Dokümantasyon (`docs/` ve model belgesi):**
  - `docs/ARCHITECTURE.md`
  - `docs/BENCHMARK.md`
  - `docs/COMPATIBILITY.md`
  - `assets/models/README.md`
- **Kaynak kod (`src/geoair/` — 28 dosya):**
  - `src/geoair/__init__.py`, `board.py`, `camera.py`, `config.py`, `drawing.py`, `filtering.py`, `geometry.py`, `gestures.py`, `icons.py`, `mailbox.py`, `main.py`, `observations.py`, `pipeline.py`, `profiles.py`, `raster.py`, `settings.py`, `shapes.py`, `telemetry.py`, `toolbar.py`, `tracking.py`, `ui.py`
  - `src/geoair/math_engine/__init__.py`, `coords.py`, `ocr.py`, `panel.py`, `parser.py`, `sampler.py`, `worker.py`
- **Testler (`tests/` — 6 dosya):**
  - `tests/test_core.py`, `test_gestures.py`, `test_math_engine.py`, `test_native.py`, `test_shapes.py`, `test_ui_layouts.py`
- **Yardımcı araçlar (`tools/` — 4 dosya):**
  - `tools/benchmark.py`, `check_native.py`, `install_model.py`, `install_ocr_model.py`

*(Not: `assets/models/hand_landmarker.task` herkese açık, Apache-2.0 lisanslı 7.46 MiB boyutunda bir Google model dosyasıdır ve gizli veri içermez; ancak yalnızca kod denetimi yapılacaksa paketi büyütmemek için hariç tutulup denetçi isterse `tools/install_model.py` ile indirilebilir.)*

### Paylaşım Kapsamı Dışında Bırakılması Gerekenler
- `.venv/` — Yerel Python sanal ortamı ve kurulu ikili paketler
- `.git/` — Yerel git meta verileri / yerel yapılandırma
- `__pycache__/` ve `*.pyc`, `*.pyo`, `*.pyd` — Derlenmiş Python önbellekleri
- `geoair_settings.json` — Yerel kullanıcı ayar dosyası (oluşmuşsa)
- `assets/models/latex_ocr/` ve `assets/models/*.tmp` — Büyük ikili ONNX ağırlıkları ve geçici indirme dosyaları
- Çalışma alanı dışındaki test video kayıtları, ekran görüntüleri, `*.pkl` önbellekleri ve `*.zip` dağıtım arşivleri
- Herhangi bir yerel ortam değişkeni, `.env` dosyası veya kişisel klasör yolu içeren günlük çıktıları
