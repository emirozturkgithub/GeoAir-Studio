from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlopen

MODEL = Path(__file__).resolve().parents[1] / "assets" / "models" / "hand_landmarker.task"
URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def main():
    if MODEL.is_file() and digest(MODEL) == SHA256:
        print("Yerel el takip modeli doğrulandı.")
        return 0
    temporary = MODEL.with_suffix(".tmp")
    try:
        MODEL.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(URL, timeout=20) as source, temporary.open("wb") as target:
            copyfileobj(source, target)
        if digest(temporary) != SHA256:
            raise ValueError("SHA-256 beklenen değerle uyuşmuyor.")
        temporary.replace(MODEL)
    except (OSError, ValueError) as error:
        print(f"Model kurulamadı: {error}")
        print(f"Resmî adres: {URL}\nHedef: {MODEL}\nBeklenen SHA-256: {SHA256}")
        return 1
    finally:
        temporary.unlink(missing_ok=True)
    print("El takip modeli kuruldu ve SHA-256 doğrulandı.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
