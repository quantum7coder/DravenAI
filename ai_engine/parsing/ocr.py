import logging
import shutil
from pathlib import Path
from typing import List, Optional, Tuple
from PIL import Image, ImageOps
import numpy as np

logger = logging.getLogger(__name__)

# Lazy singletons
_tesseract_available: Optional[bool] = None
_rapidocr_reader = None


def _check_tesseract() -> bool:
    global _tesseract_available
    if _tesseract_available is None:
        tess_path = shutil.which("tesseract")
        if not tess_path:
            default_win = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
            if default_win.exists():
                tess_path = str(default_win)

        if tess_path:
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = tess_path
            _tesseract_available = True
            logger.info(f"Tesseract OCR initialized at {tess_path}")
        else:
            _tesseract_available = False
    return _tesseract_available


def get_rapidocr_reader():
    global _rapidocr_reader
    if _rapidocr_reader is None:
        from rapidocr_onnxruntime import RapidOCR
        logger.info("Initializing RapidOCR (ONNX PaddleOCR) on CPU...")
        _rapidocr_reader = RapidOCR()
    return _rapidocr_reader


def preprocess_image_for_ocr(image: Image.Image) -> Image.Image:
    """
    Pre-processes any real-world photo or scanned page for optimal OCR:
    1. Fixes EXIF orientation (so rotated phone photos are upright).
    2. Scales image to an optimal OCR resolution (longest side ~1600-2200px).
    3. Applies CLAHE (Contrast Limited Adaptive Histogram Equalization) on the L-channel
       to handle uneven lighting, shadows, and paper creases in phone photos.
    """
    import cv2

    # 1. Fix EXIF orientation
    img = ImageOps.exif_transpose(image)
    if img.mode != "RGB":
        img = img.convert("RGB")

    # 2. Smart resolution scaling
    w, h = img.size
    max_dim = max(w, h)
    if max_dim > 2200:
        scale = 2000.0 / max_dim
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    elif max_dim < 1000 and max_dim > 0:
        scale = 1400.0 / max_dim
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

    # 3. CLAHE local contrast enhancement on L-channel
    img_np = np.array(img)
    lab = cv2.cvtColor(img_np, cv2.COLOR_RGB2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_chan)
    lab_eq = cv2.merge((l_eq, a_chan, b_chan))
    rgb_eq = cv2.cvtColor(lab_eq, cv2.COLOR_LAB2RGB)

    return Image.fromarray(rgb_eq)


def _group_boxes_into_lines(results: list) -> List[str]:
    """
    Groups OCR bounding boxes into horizontal reading lines (top-to-bottom, left-to-right)
    so multi-column bills keep labels and values aligned on the same row.
    """
    items = []
    heights = []
    for item in results:
        if len(item) >= 3:
            box, text, conf = item[0], str(item[1]).strip(), float(item[2])
            if not text:
                continue
            ys = [pt[1] for pt in box]
            xs = [pt[0] for pt in box]
            y_center = (min(ys) + max(ys)) / 2.0
            x_min = min(xs)
            h = max(ys) - min(ys)
            heights.append(h)
            items.append((y_center, x_min, text, conf))

    if not items:
        return []

    median_h = float(np.median(heights)) if heights else 20.0
    y_tol = max(8.0, median_h * 0.55)

    items.sort(key=lambda t: t[0])

    lines: List[List[Tuple[float, float, str, float]]] = []
    for it in items:
        if not lines:
            lines.append([it])
            continue
        line_y = sum(x[0] for x in lines[-1]) / len(lines[-1])
        if abs(it[0] - line_y) <= y_tol:
            lines[-1].append(it)
        else:
            lines.append([it])

    formatted_lines = []
    for line in lines:
        line.sort(key=lambda t: t[1])
        formatted_lines.append("  ".join(t[2] for t in line))

    return formatted_lines


def ocr_image(image: Image.Image) -> Tuple[str, Optional[float]]:
    """
    Performs OCR on a PIL Image using:
    1. Tesseract OCR (if tesseract.exe is installed on Windows).
    2. RapidOCR (PaddleOCR ONNX) as high-accuracy, fast CPU fallback.
    Frees image resources immediately.
    """
    processed_img = preprocess_image_for_ocr(image)

    # 1. Try Tesseract if installed
    if _check_tesseract():
        try:
            import pytesseract
            custom_config = r"--oem 3 --psm 6"
            data = pytesseract.image_to_data(
                processed_img,
                config=custom_config,
                output_type=pytesseract.Output.DICT,
            )
            lines_map = {}
            confidences = []
            for i in range(len(data["text"])):
                word = data["text"][i].strip()
                conf = float(data["conf"][i])
                if word and conf > 0:
                    line_key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                    lines_map.setdefault(line_key, []).append(word)
                    confidences.append(conf / 100.0)

            text_lines = [" ".join(words) for words in lines_map.values()]
            full_text = "\n".join(text_lines)
            avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
            del processed_img
            return full_text, round(avg_conf, 4)
        except Exception as e:
            logger.warning(f"Tesseract OCR failed: {e}. Falling back to RapidOCR.")

    # 2. RapidOCR (PaddleOCR ONNX)
    img_np = np.array(processed_img)
    del processed_img

    try:
        reader = get_rapidocr_reader()
        results, _ = reader(img_np)
    finally:
        del img_np

    if not results:
        return "", 0.0

    text_lines = _group_boxes_into_lines(results)
    confidences = [float(item[2]) for item in results if len(item) >= 3 and str(item[1]).strip()]

    full_text = "\n".join(text_lines)
    avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
    return full_text, round(avg_conf, 4)
