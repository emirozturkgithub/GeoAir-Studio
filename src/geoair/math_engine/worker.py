from PySide6.QtCore import QThread, Signal

from .ocr import OcrResult, recognize_equation_image


class OcrWorker(QThread):
    """Background worker that runs local offline equation OCR off the UI thread."""

    finished_ocr = Signal(object)

    def __init__(self, bw_image, recognizer=recognize_equation_image, parent=None):
        super().__init__(parent)
        self._bw_image = bw_image
        self._recognizer = recognizer

    def run(self):
        try:
            result = self._recognizer(self._bw_image)
        except Exception as error:
            result = OcrResult(
                text="",
                ok=False,
                message=f"OCR hatası ({error}); denklemi elle yazabilirsiniz.",
            )
        self.finished_ocr.emit(result)
