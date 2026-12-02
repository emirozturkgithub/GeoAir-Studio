def main():
    try:
        from .ui import run
    except ImportError as error:
        print(f"GeoAir Studio bağımlılıkları yüklenemedi: {error}")
        print("Python 3.12 ile setup.bat dosyasını çalıştır.")
        return 1
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
