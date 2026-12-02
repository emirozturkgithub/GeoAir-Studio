# Benchmark ve testler

## Çalışan ölçümler

Ortam Windows 11 25H2 AMD64 ve Python 3.12.14. Aşağıdaki koşular deterministik el noktası üretti ve pinch, One Euro Filter, vektör çizim ve çizgi sonlandırma adımlarını çalıştırdı. Qt raster, kamera, OpenCV ve MediaPipe bu koşulara dahil değildi. Bu nedenle model çıkarım süresi veya fiziksel el takibi FPS’si raporlanmadı.

| Mod / profil | İşlenen / üretilen | İşlenen FPS | Atlanan | CPU % | Son RAM (MiB) | Ortalama / P50 / P95 / P99 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Maksimum / Lite | 9.000 / 9.000 | 141.684,98 | 0 | 98,38 | 22,86 | 0,0054 / 0,0052 / 0,0084 / 0,0144 |
| Maksimum / Balanced | 9.000 / 9.000 | 133.801,54 | 0 | 116,14 | 22,93 | 0,0057 / 0,0054 / 0,0098 / 0,0159 |
| Maksimum / Studio | 18.000 / 18.000 | 140.678,41 | 0 | 97,69 | 24,80 | 0,0054 / 0,0055 / 0,0066 / 0,0156 |
| Gerçek zamanlı / Lite | 240 / 240 | 30,12 | 0 | 0,98 | 20,88 | 0,0674 / 0,0540 / 0,1338 / 0,2721 |
| Gerçek zamanlı / Balanced | 240 / 240 | 30,12 | 0 | 0,78 | 20,91 | 0,0580 / 0,0434 / 0,1142 / 0,1791 |
| Gerçek zamanlı / Studio | 477 / 480 | 59,74 | 3 | 0,59 | 21,07 | 0,0453 / 0,0390 / 0,0836 / 0,1744 |

Maksimum modda 300 saniyelik giriş zaman çizelgesi beklemeden oynatıldı. Gerçek zamanlı modda 8 saniyelik giriş kaynak temposunda oynatıldı. Maksimum satırların kısa duvar saatinde CPU yüzdesi Windows süreç sayacının adımlarına duyarlı. CPU için bir mantıksal çekirdek %100, RAM için süreç çalışma kümesi (RSS) kullanıldı. RAM ölçümü koşu sonundan. Takip ve renderer içeren gerçek uygulamanın RAM hedefi fiziksel koşuda ölçülecek.

Otomatik test sonucu **17 geçti, 4 atlandı**. Atlanan üç Qt testi raster, profil geçişi ve kapanışı, dördüncü test yerel MediaPipe CPU çalıştırmasını kapsıyor. Sahte kamera ile kaynakların bırakılması, teslim edilmeyen kare sayısı ve kamera kopması geçti. Windows kurulum denemesi bağımlılık indirme adımında durdu. Fiziksel kamera ve kayıtlı videoyla model testi çalıştırılamadı. X230, 10. nesil i3, 20–30 FPS, 200 MiB Lite hedefi ve uçtan uca gecikme için sonuç yok.

## Tekrar komutları

Proje klasöründe PowerShell aç. Fiziksel kamera benchmark’ından önce GeoAir Studio’yu kapat, böylece aynı kamera iki süreç tarafından tutulmaz.

```powershell
.\.venv\Scripts\python.exe tools\benchmark.py --source synthetic --mode max --seconds 300 --profile all
.\.venv\Scripts\python.exe tools\benchmark.py --source synthetic --mode realtime --seconds 8 --profile all
.\.venv\Scripts\python.exe tools\benchmark.py --source camera --camera-index 0 --backend DSHOW --profile Lite --mode realtime --seconds 30
.\.venv\Scripts\python.exe tools\benchmark.py --source camera --camera-index 0 --backend MSMF --profile Lite --mode realtime --seconds 30
.\.venv\Scripts\python.exe tools\benchmark.py --source video --video .\el.mp4 --profile all --mode max --seconds 30
```

`--camera-size 640x480` kamera isteğini değiştirir. `--tracking-width 480` model girdisine verilen ön görüntünün üst genişlik sınırını değiştirir. `--raster` bağımsız koşuda QImage önbellek güncellemelerini de ölçer. Fiziksel kamerada maksimum mod mevcut kareyi işler bitirir, sonra sürücüden sıradaki kareyi ister. Dosya kaynağı maksimum modda her kodu çözülen kareyi işler. Gerçek zamanlı modda kaynak ve takip ayrıdır, bekleyen karenin üstüne yenisi yazılabilir.

Model çıkarım süresi, MediaPipe `detect_for_video` çağrısında ölçülür. Geliştirici panelindeki kare işleme, takip işçisinin resize, renk dönüşümü, çıkarım ve gözlem oluşturma süresini içerir. CLI işlem metriği bunlara gesture ve çizim olaylarını, `--raster` açıksa raster güncellemesini ekler. Kamera sensörü, sürücü sırası ve monitörden görüntüleme gecikmesi bu sürelerin dışındadır. Paneldeki render FPS, Qt paint çağrısı sayımından hesaplanır.

## Takip çözünürlüğü ve doğruluk

Aynı el videosunda tüm kareleri sırayla işlemek için `--mode max` kullan. Başlangıç için kadrajın yakınında ve uzağında el, açık avuç, açık ve kapalı pinch, ardından elin görüş alanı dışına çıktığı bölümler içeren bir klip seç. Gözle görülebilen örnek karelerde elin varlığını ve işaret parmağı ucunu işaretle. Aşağıdaki örnekte video kare numarası 1’den başlar ve koordinatlar aynalanmamış görüntüde 0–1 aralığındadır.

```csv
frame,detected,x,y
1,1,0.49,0.32
2,0,,
```

```powershell
foreach ($width in 320,480,640) {
    .\.venv\Scripts\python.exe tools\benchmark.py --source video --video .\el.mp4 --labels .\el.csv --tracking-width $width --seconds 30 --mode max
}
```

Karşılaştırmada algılama precision ve recall, işaret ucu hatası (görüntü diyagonaline oran), ortalama ve P95 model süresi ile işlenen FPS’yi birlikte kullan. Düşük genişlikte aynı sayıda el algılanması koordinat hatasının aynı kalacağını göstermez. İşlenen etiketli kare sayısının aynı olduğunu kontrol et.

## 30 dakika yerel kamera testi

Bu senaryo geliştirme ortamında gerçekleştirilmedi.

1. Lite ile kamerayı aç ve geliştirici panelini göster. İstenen/gerçek çözünürlük ile kamera ve takip FPS’sini kaydet. İlk iki dakikada açık el, pinch, hızlı ve yavaş yazı ile filtre tepkisini dene.
2. 0, 5, 10, 20 ve 30. dakikada ölçülen takip FPS’si, model ortalaması/P95, işlem P95/P99, CPU, RAM ve atlanan kareleri kaydet. Ekranı temizleyip yeni yazı yazarak benzer tahta yükünde RAM’i karşılaştır.
3. 5–15. dakikalar arasında yazı, silgi ve undo kullan. Birkaç kez parmaklar birleşikken elini kadraj dışına çıkar. Ardından önce kapalı, sonra açık pinch ile dön.
4. 15–25. dakikalar arasında kamera formatını ve profili değiştir, pencereyi küçültüp büyüt. Kamera yeniden açılırken çizginin güvenli şekilde kesildiğini ve çizimlerin korunduğunu kontrol et.
5. Son bölümde tekrar Lite’a dön. USB kamera varsa bağlantıyı kesip yeniden bağla. Uygulamayı kapattıktan sonra kameranın başka uygulamada tekrar açıldığını kontrol et.
6. Sonuçta RAM’in aynı yükte sürekli yükselip yükselmediğini, 20–30 FPS hedefini, tutarsız uç kıvrımlarını ve beklenmeyen bağlantı kayıplarını kaydet. Güçlü ve eski bilgisayarların raporlarını ayrı sakla.
