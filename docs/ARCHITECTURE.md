# Mimari

## Teknoloji seçimi

Python 3.12, MediaPipe Tasks `HandLandmarker`, OpenCV ve PySide6-Essentials kullanılıyor. MediaPipe tek el ve CPU delegesiyle `VIDEO` modunda çalışır. Tasks ile uygulama 21 noktayı ve video karelerine ait zaman damgalarını kendi veri akışına bağlayabilir. Eski Solutions API’si bu sürüm için ikinci takip motoruna ihtiyaç doğururdu. ONNX ile palm algılama, ROI dönüşümü, takip ve model lisansı ayrıca ele alınmalı. Bu karşılaştırma mevcut Tasks yığınına geçişi destekledi. [MediaPipe Hand Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker)

MediaPipe 0.10.32’nin bağımlılık bildirimi `opencv-contrib-python` ister. `headless` paketini aynı ortama eklemek `cv2` modülünü çakıştırır. Kurulumda tek OpenCV dağıtımı var. OpenCV kareleri yakalar ve takip girdisini hazırlar. Qt Widgets ve QPainter, kullanıcı arayüzünü CPU raster katmanlarında oluşturur. [OpenCV paket seçimi](https://pypi.org/project/opencv-contrib-python/4.11.0.86/)

## Kare ve olay akışı

- `CameraEngine` görüntüyü kendi iş parçacığında alır. `LatestFrame` koşul değişkeniyle yeni kareyi bekleyen takip işçisini uyandırır. İşçi yetişemezse slotun güncel karesini alır. Arayüz aynı slotu okur ve kamera pikselleri gereksiz yere kopyalanmaz. Sürücüye tek kare tamponu istenir. Özellik sürücüye göre uygulanabilir.
- `HandTrackingEngine` kamera görüntüsünü, oranını koruyarak profilin takip genişliğine küçültür. Küçültme görüntü dönüşümünün maliyetini ve küçük/uzaktaki ellerin kalitesini etkiler. Modelin kendi tensör boyutu ayrıca sabittir.
- Kare alınırken kaydedilen saat `perf_counter_ns()`. Windows CPython 3.12’de ölçüm ve gesture zamanlaması için yüksek çözünürlüklü QPC kullanılır. MediaPipe’a ilk kareye göre tamsayı milisaniye gönderilir. Aynı milisaniyeye düşen iki kare için ikinci damga önceki damgadan en az 1 ms büyüktür. Yeni kamera oturumu yeni landmarker ve saat başlangıcı oluşturur.
- Takip katmanı normalize noktaları ve oturum zamanını `HandObservation` ile verir. Son sekiz gözlem sınırlı bir kuyruktan arayüze geçer. Arayüz geride kalırsa tekrar çizmek için açık el beklenir. Gözlemde elin algılanma durumu vardır. Handedness skoru takip güveni olarak kullanılmaz.
- Qt güncellemeleri ana iş parçacığında. Kamera ve model kaynakları kendi sahip oldukları iş parçacığında kapatılır. Kullanıcı kamerayı kapatırsa yeni kare işleme durur ve bekleyen takip işi uyandırılır.

## Pinch, filtre ve kuyruk

Pinch oranının payı başparmak ucu (4) ile işaret ucu (8) arası, paydası bilek (0) ile orta parmak kökü (9) arasındaki 3B uzaklık ile avuç genişliği (`5–17 × 1.15`) maksimumudur; `z` derinlik ağırlığı `0.38` olarak ayarlıdır. Başlangıçta 24 ms’lik kısa onay süresi korunur; 1–2 kare / `<= 80 ms` anlık el kayıpları köprülenir ve uzakta yeniden belirme çizgi çekmeden sıfırlanır.

Varsayılan kapanma eşiği 0,26, açılma eşiği 0,36 (Geliştirici Paneli’nden ayrı ayrı ayarlanabilir ve yerel `geoair_settings.json` dosyasına kaydedilir; anlık `pinch_ratio` canlı gösterilir). İşaret parmağı avuca kıvrıkken veya tüm parmaklar yumruk hâlindeyken **Yumruk Koruması (Fist Guard)** yeni çizimi engeller ve aktif çizgiyi anında bitirir. Eşik altı ani açılma için 2 ardışık açılma karesi aranır; sert eşik `>= 0,36` 1 karede keser. Bırakma anında son 50 ms içindeki yalnız savrulma/geri dönüş uçları kırpılır (`3`, `5` son kıvrımları korunur). One Euro Filter `1280×720` uzayına göre `min_cutoff=1.35`, `beta=0.005` ve `deadband=1.2 px` kullanır; serbest ve fosforlu kalem yolları kuadratik Bézier (`quadTo`) ile çizilir.

Fare ve grafik kalemi (`tabletEvent`) girişleri 1-Euro filtresini atlayarak sıfır gecikmeyle doğrudan `StrokeEngine`’e bağlanır ve aktif el takibiyle karşılıklı kilitleme kullanır. `640×480` (4:3) kameralar `Fit.cover` projeksiyonuyla `1280×720` tahtanın tamamına erişir.

## Bağımsız matematik motoru (`src/geoair/math_engine/`)

`mediapipe` bağımlılığı olmayan `math_engine` alt paketi Denklem → Grafik ve opsiyonel yerel OCR akışını sağlar:
- `coords.py`: `x ∈ [-10, 10]` varsayılan izotropik tahta ↔ matematiksel koordinat dönüşümü (`64 px/birim`, `Koordinat Ekseni (X-Y)` kılavuzundaki birim çentik ve sayılarla 1:1 hizalı).
- `parser.py`: `eval()` kullanmadan yalnızca `SymPy` (`parse_expr` + `SAFE_LOCALS`, örtük çarpma, üs, LaTeX `\frac`/`\sqrt`, trigonometrik/logaritmik ifadeler ve kod enjeksiyonu reddi).
- `sampler.py`: NumPy vektörel örnekleme ve `1/x`, `tan(x)` gibi düşey asimptot sıçramalarında dal bölme; grafikler tek adımda geri alınabilir statik `Stroke` olarak eklenir.
- `ocr.py` & `worker.py` & `panel.py`: `R` ile seçilen alandan siyah-beyaz kırpma, `QThread` üzerinden internet bağlantısı gerektirmeyen yerel OCR çağrısı (kurulu değilse Türkçe bilgi verip manuel girişi açık bırakır) ve 3 temaya uyumlu `EquationPanel`.

## Akıllı şekil tanıma (`shapes.py`)

`shapes.py`, `aspect_ratio` ile izotropik uzayda doğru (`±5°` hizalı), üçgen, kare, dikdörtgen ve **PCA tabanlı dönme-değişmez eğik elips / çember** tanıma yapar. Akıllı Şekil (`S`) otomatik dönüştürdüğünde ilk `Ctrl+Z` ham el yazısına, ikinci `Ctrl+Z` boş hâle döner. 40.000 nokta sınırında `Temizle → Geri Al` son geri alma kaydını korur.

İkinci çizim modu olarak **Tek Parmak (İşaret)** modu bilekten parmak ucu/PIP eklemi oranlarıyla elin eğimine dayanıklı çalışır: yalnızca işaret parmağı açıkken çizer, diğer herhangi bir parmak açıldığında veya işaret parmağı kapandığında anında bırakır. İmleç gezinirken içi boş halka, çizim aktifken kalem rengiyle dolu parlak nokta olarak çizilir.

Kalem ucu olarak işaret parmağı seçildi. Pinch’in orta noktası kısa hareketlerde titreşimi azaltabilir. Başparmağın açılma hareketi o noktayı da kaydıracağından, işaret ucu hem havada gezinirken hem yazarken aynı referansı sağlıyor. Kamera ile fiziksel kalibrasyon henüz yapılmadı.

One Euro Filter, her örneğin gerçek `dt` değeriyle hız tahmini yapar. Yavaş harekette kesim frekansı düşük kalır ve titreşim azalır. Hız arttıkça filtre daha çok yeni koordinata ağırlık verir. Bu sürüm x ve y eksenindeki hıza ayrı tepki verir.

Son çizim kuyruğu en çok altı nokta tutar. 55 ms’yi aşan noktalar yeni örnek alındığında kalıcı aktif katmana geçer. Kuyruk ekranda hemen görünür. Pinch açılırken önceki yönün tersine giden, kısa ve açılma oranıyla desteklenen uç noktaları kaldırılabilir. Kalıcı katmana geçmiş noktalar ve kapalı pinch sırasındaki kıvrımlar korunur.

## Tahta, ortam modları ve statik önbellek

Tahta 1280×720 mantıksal koordinat kullanır. Kamera kendi oranıyla tahta içine, tahta kendi oranıyla pencereye sığar. Kamera ve imleç aynı aynalama ve letterbox geometrisini kullanır. Qt pencere çiziminde ekran DPI’ını yönetir.

`Board` katmanı düşük CPU yüküyle 6 ortam modu sunar:
- **Canlı Kamera:** Orijinal şeffaf kamera önizlemesi.
- **Lightboard:** Modül başlangıcında önceden hesaplanan 256 girişli `uint8` LUT (`cv2.LUT`) ile kamera parlaklığını düşürüp kontrastı artırır (`< 1 ms`), neon/parlak çizimlerin cam tahta gibi öne çıkmasını sağlar.
- **Sınıf Tahtası Katmanı (Yeşil / Koyu):** Kamera görüntüsü üzerine ayarlanabilir opaklıkta (`%65–%85`) mat kara tahta yeşili (`#162B22`) veya koyu antrasit (`#181C22`) katmanı bindirir.
- **Fiziksel Yeşil / Mavi Perde (Chroma Key):** Yalnızca etkinleştirildiğinde çalışır; HSV + kanal baskınlığı kontrolüyle perdeyi önbellekli mat tahta dokusuna dönüştürür ve 21 el noktasının kapsadığı bölgede eşiği sıkılaştırarak parmak uçlarını korur.

Tahta kılavuz çizgileri (`Yok`, `Kareli Defter`, `Çizgili Tahta`, `Koordinat Ekseni (X-Y)`) her karede yeniden çizilmez; `RasterCache` revizyonu veya kılavuz türü değiştiğinde statik `QImage` önbelleğine tek seferde işlenir.

Tamamlanmış `Stroke` nesnesi kimlik, koordinat, zaman, renk, kalınlık, kalem tipi, şekil türü ve sınır kutusunu taşır. Statik `QImage` yeni çizgileri artımlı alır. Undo, Redo, silgi, temizleme, kılavuz değişimi veya raster boyut değişikliği önbelleği yeniden kurar.

Silgi önce sınır kutularını karşılaştırır. Sonra imlecin süpürdüğü doğru parçasıyla çizgi veya şekil kenar parçaları arasındaki uzaklığa bakar. Tek pinch’te çıkarılan çizgiler aynı undo kaydındadır. Tahta en çok 40 bin örnek, tek çizgi 4.096 örnek tutar. Undo en fazla 32 işlem ve silinmiş 40 bin örnek saklar. Ölçüm paneli dört saniyelik sınırlı örnek penceresi kullanır.

## Yüzer stüdyo araç çubuğu ve 3 tema (`toolbar.py`)

`AirToolbar`, bulanıklaştırma shader’ı veya `QGraphicsDropShadowEffect` kullanmadan saf `QPainter` vektör ilkelleriyle (`1.8px` yuvarlatılmış çizgiler ve düz yarı saydam kartlar) çizilir. Açılır alt menüler ana çubuğun yanında `8px` temiz boşlukla açılır ve 3 yerleşik tema (`Obsidian Studio`, `Emerald Chalkboard`, `Nordic Frosted`) `T` kısayolu veya arayüzden seçilebilir.

## Bağımsız akıllı şekil tanıma (`shapes.py`)

`src/geoair/shapes.py`, `PySide6` ve `mediapipe` bağımlılığı olmadan saf matematiksel geometrik şekil tanıma sağlar:
- Tüm noktalar `aspect_ratio` ile izotropik metrik uzaya dönüştürülür (`16:9` ve `4:3` oranlarında kare/çember bozulması önlenir).
- Doğru parçaları (`±5°` yatay/dikey hizalama), Ramer-Douglas-Peucker çokgen sadeleştirme (Üçgen, Kare, Dikdörtgen) ve izoperimetrik dairesellik ($C = 4\pi A / P^2$) ile Çember/Elips tanınır.
- Açık el yazısı karakterleri (`S`, `M`, `2` gibi) kapanma ve alan eşikleriyle elenip serbest çizgi olarak bırakılır.
- Akıllı Şekil Modu (`S`) açıkken tamamlanan çizimler otomatik şekle dönüştürülür; serbest modda `G` tuşu yalnızca son tamamlanan çizimi dönüştürür ve tek adımda `Ctrl+Z` ile geri alınabilir.
