# Yerel el takip modeli

Dosya adı `hand_landmarker.task`. `setup.bat` resmî Google modelini indirir, SHA-256 değerini kontrol eder ve bu dizine yerleştirir. Elle kurulum için aşağıdaki sürüm sabitlenmiş bağlantıyı kullan.

- [Google MediaPipe Hand Landmarker float16, sürüm 1](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task)
- [Görev ve model açıklaması](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker)
- [Google model kartı](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20Hand%20Tracking%20%28Lite_Full%29%20with%20Fairness%20Oct%202021.pdf)
- [Apache-2.0 lisans bilgisi ve sağlama toplamı](https://huggingface.co/ipsilondev/mediapipe-hand-landmarker)
- [Sürüm 1 için ikinci sağlama toplamı kaydı](https://github.com/vercel-labs/vgpu/blob/canary/apps/docs/public/models/mediapipe-hands/provenance.md)

Beklenen SHA-256

```
fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1
```

Windows'ta elle kontrol

```powershell
Get-FileHash assets/models/hand_landmarker.task -Algorithm SHA256
```
