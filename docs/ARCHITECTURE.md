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

Pinch oranının payı başparmak ucu (4) ile işaret ucu (8) arası, paydası bilek (0) ile orta parmak kökü (9) arasıdır. Her iki uzaklıkta da normalize x farkı görüntü en-boy oranıyla çarpılır ve MediaPipe’ın sağladığı `z` derinlik farkı ağırlıklandırılmış (`0.75`) olarak 3B Öklid mesafesine katılır; böylece parmaklar kameraya doğru açıldığında 2B örtüşmeden dolayı çizgi takılı kalmaz. El boyutuna bölmek kameraya uzaklığın etkisini azaltır. Aşırı küçük veya geçersiz avuç ölçümü takip kaybı olarak ele alınır.

Varsayılan kapanma eşiği 0,28, açılma eşiği 0,43. Aradaki bölge aktif çizgiyi devam ettirir. Başlangıçta 24 ms’lik kısa onay süresi korunur; bırakmada ise eşik aşıldığında veya açılma hızı yükseldiğinde bekleme olmadan anında kesilir. Bırakma anında son 50 ms içindeki kuyruk noktaları kırpılır ve ardışık iki kare arasında mantıksal tahtanın %12’sini aşan ani sıçrama ile birlikte bırakma eğilimi varsa sıçrama noktası eklenmeden çizgi sonlandırılır. El kaybı, geçersiz ölçüm veya 250 ms takip boşluğu aktif çizgiyi bitirir ve filtreyi sıfırlar.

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
