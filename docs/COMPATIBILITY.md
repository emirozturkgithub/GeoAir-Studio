# Uyumluluk ve yerel bileşenler

## Hedef sistemler

| Sistem | Durum |
| --- | --- |
| Windows 11 25H2 x64, CPython 3.12.14 | Geliştirme ortamı. CPU, hareket ve sahte kamera testleri burada çalıştı. |
| Windows 10 1809+ x64 | Qt 6.8’in desteklediği sistem. Tam GeoAir yığını ile cihaz testi açık. |
| ThinkPad X230 / i5-3230M / Intel HD 4000 / AVX2 yok | Lite hedefi. Fiziksel donanım, CPU çıkarımı ve kamera doğrulaması bekliyor. |
| 10. nesil Core i3 / 8 GB / dahili GPU | Balanced hedefi. Donanım üzerinde FPS ve RAM ölçümü bekliyor. |
| Windows N | Özellikle MSMF için Media Feature Pack kurulumu gerekebilir. |

Qt arayüzü QWidget/QPainter ile CPU raster kullanır. MediaPipe CPU delegesi açıktır. OpenCV’nin hazır Python paketleri CPU tabanlıdır. Bu seçimler NVIDIA ve CUDA gereksinimini kaldırır. Belirli fiziksel kamera ve eski OS/sürücü kombinasyonları yerel deneme gerektirir. [Qt platform matrisi](https://doc.qt.io/qt-6.8/supported-platforms.html), [OpenCV PyPI](https://pypi.org/project/opencv-contrib-python/4.11.0.86/)

## AVX2 incelemesi

| Yerel bileşen | Kontrol |
| --- | --- |
| CPython 3.12 x64 | 3.12.14 AMD64 ortamı ve standart kütüphane çalıştı. Test işlemcisi AVX2 bildiriyor. |
| MediaPipe 0.10.32 | Windows x64 wheel var. Wheel platform etiketi asgari CPU komut setini bildirmiyor. CPU delegesi ile model çalıştırma ve AVX2’siz fiziksel test bekliyor. |
| OpenCV contrib 4.11.0.86 | CPU wheel seçildi. Çalışan wheel’in baseline/dispatch bilgisi `tools/check_native.py` ile alınabilir. Çıktıda `Baseline` ve varsa sonradan seçilen `Dispatched` özellikleri ayrı değerlendirilir. |
| NumPy 1.26.4 | Python 3.12 x64 için NumPy 1.x tekerleği hedefleniyor. Native test küçük bir `dot` işlemi çalıştırır. |
| Qt 6.8.3 ve Shiboken 6.8.3 | Yalnızca Essentials kurulur. Qt offscreen testi QWidget, QImage ve QPainter kullanır. Hazır wheel’in X230 testi bekliyor. |
| SymPy 1.14.0 ve mpmath 1.3.0 | Saf Python paketleri (AVX2 gereksinimi yok). Güvenli denklem ayrıştırma için zorunlu çekirdeğe eklendi. |
| Opsiyonel OCR (`requirements-ocr.txt`) | `rapid-latex-ocr==0.0.9` + `onnxruntime` isteğe bağlıdır (`setup.bat --with-ocr`, ağırlıklar `assets/models/latex_ocr/` altına kurulur). Kurulu olmasa da uygulama ve manuel denklem çizimi çalışır; çalışma zamanında indirme yapılmaz. |
| psutil, CFFI, sounddevice, contourpy, matplotlib, kiwisolver, Pillow | Pinned wheel’ler kullanılır. Native test yerel uzantıları yükler. Sürüme bağlı donanım çalışma koşulları AVX2’siz sistemde henüz doğrulanmadı. |

`setup.bat` yalnız hazır wheel kurar. Python sürümü 3.12 x64, paketlerin sürümleri [requirements.txt](../requirements.txt) içindedir. `pip check` dağıtım uyuşmazlıklarını gösterir. MediaPipe’ın Windows x64 paket etiketi uygulamanın X230’da çalışacağını tek başına göstermez. [MediaPipe wheel listesi](https://pypi.org/project/mediapipe/0.10.32/), [PySide6-Essentials wheel listesi](https://pypi.org/project/PySide6-Essentials/6.8.3/)

Kurulumdan sonra

```powershell
.\.venv\Scripts\python.exe tools\check_native.py
.\.venv\Scripts\python.exe tools\check_native.py --require-no-avx2
```

İkinci komut Windows’un AVX2’yi desteklemediğini bildirmesini şart koşar. Ardından ayrı alt süreçte paketleri, Qt raster başlatmayı ve yerel model çıkarımını dener. Çıkış kodu `0xC000001D` desteklenmeyen komut olasılığını gösterir. Sonraki teşhis için çıktının son satırını ve Windows yapı numarasını kaydet.

## Kamera ve bilinen sınırlar

- Kamera seçicisinde Windows için DirectShow ve MSMF ayrı girişlerdir. Aynı cihaz iki arka uçla görünebilir. İlk beş kamera indeksi taranır. Benchmark daha yüksek bir indeksi doğrudan alabilir.
- Kamera sürücüsü çözünürlük veya FPS isteğini reddedebilir ve kendi tamponuna kare koyabilir. Gerçek kare boyutu piksellerden okunur. Sürücü FPS bildirimi ve ölçülen geliş hızı ayrı tutulur.
- Normal kapanışta kamera ve çıkarım işçisi kaynaklarını bırakır. OpenCV’nin Windows sürücüsünde uzun süre bloklanan yerel okuma için kapanış sürücünün geri dönmesini bekler.
- Geliştirme ortamında PyPI ve Google model sunucusu terminalden çözümlenemedi. `setup.bat` bağımlılık kurulumunu tamamlayamadı. PySide6, OpenCV ve MediaPipe kurulamadığı için gerçek arayüz, kamera, model ve bağımlılık çarklarının birlikte kurulumu burada doğrulanmadı. Model dosyası arşivde yer almıyor. [Model kurulumu ve SHA-256](../assets/models/README.md)
