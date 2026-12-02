from pathlib import Path
from urllib.request import urlopen

MODEL_DIR = Path(__file__).resolve().parents[1] / "assets" / "models" / "latex_ocr"
BASE_URL = "https://github.com/RapidAI/RapidLaTeXOCR/releases/download/v0.0.0"
FILES = (
    "image_resizer.onnx",
    "encoder.onnx",
    "decoder.onnx",
    "tokenizer.json",
)


def main():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = MODEL_DIR / name
        if dest.is_file() and dest.stat().st_size > 0:
            print(f"Yerel OCR dosyası hazır: {name}", flush=True)
            continue
        url = f"{BASE_URL}/{name}"
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        try:
            print(f"İndiriliyor: {name} ...", flush=True)
            with urlopen(url, timeout=30) as src, tmp.open("wb") as dst:
                total = int(src.headers.get("Content-Length") or 0)
                downloaded = 0
                next_report = 10
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    dst.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        pct = int(downloaded * 100 / total)
                        if pct >= next_report:
                            print(f"  {name}: %{pct}", flush=True)
                            next_report = pct + 10
            if not tmp.is_file() or tmp.stat().st_size <= 0:
                raise ValueError(f"{name} boş indirildi.")
            tmp.replace(dest)
            print(f"Kuruldu: {name} ({dest.stat().st_size / (1024 * 1024):.2f} MiB)", flush=True)
        except Exception as error:
            print(f"OCR modeli kurulamadı ({name}): {error}", flush=True)
            print(f"Adres: {url}\nHedef: {dest}", flush=True)
            tmp.unlink(missing_ok=True)
            return 1
    print(f"Tüm yerel LaTeX OCR ağırlıkları hazır: {MODEL_DIR}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
