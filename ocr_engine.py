import warnings

import cv2
import easyocr
import numpy as np

from keyword_engine import extract_keywords

warnings.filterwarnings("ignore")

SIDE = 1600
PAD = 30
CONFIRM_SHRINK = 0.7
MIN_CONF = 0.3
IOU_DUP = 0.4

print("Đang tải EasyOCR (lần đầu có thể mất vài phút) ...", flush=True)
reader = easyocr.Reader(["vi", "en"], gpu=False)
print("EasyOCR sẵn sàng.", flush=True)


def prepare(img):
    scale = SIDE / max(img.shape[:2])
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.copyMakeBorder(
        img, PAD, PAD, PAD, PAD,
        cv2.BORDER_CONSTANT, value=(255, 255, 255)
    )


def brightness(img):
    # Measure the original image, not the white padding around it.
    return float(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).mean())


def enhance(img):
    """Brighten dark images, improve local contrast and reduce noise."""
    out = img
    mean_brightness = brightness(out)
    if mean_brightness < 100:
        gamma = float(np.log(128 / 255) / np.log(max(mean_brightness, 1.0) / 255))
        gamma = min(1.0, max(0.4, gamma))
        lut = np.array([255 * (i / 255) ** gamma for i in range(256)]).astype("uint8")
        out = cv2.LUT(out, lut)
    lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
    lightness, a, b = cv2.split(lab)
    lightness = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(lightness)
    out = cv2.cvtColor(cv2.merge((lightness, a, b)), cv2.COLOR_LAB2BGR)
    return cv2.bilateralFilter(out, 7, 40, 40)


def run_ocr(img, shrink=1.0):
    """Return (x1, y1, x2, y2, text, confidence), in img coordinates."""
    result = None
    used_factor = shrink
    for factor in (shrink, shrink * 0.7):
        resized = img if factor == 1.0 else cv2.resize(
            img, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA
        )
        try:
            result = reader.readtext(resized)
            used_factor = factor
            break
        except cv2.error:
            result = None
    if result is None:
        return []

    detections = []
    for box, text, confidence in result:
        if not text.strip():
            continue
        xs = [point[0] / used_factor for point in box]
        ys = [point[1] / used_factor for point in box]
        detections.append((
            min(xs), min(ys), max(xs), max(ys),
            text.strip(), float(confidence)
        ))
    return detections


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    intersection = ix * iy
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0.0


def merge(*detection_lists):
    """Keep the highest-confidence reading for substantially overlapping boxes."""
    all_detections = sorted(
        (d for detections in detection_lists for d in detections),
        key=lambda item: -item[5],
    )
    kept = []
    for detection in all_detections:
        if all(iou(detection, existing) < IOU_DUP for existing in kept):
            kept.append(detection)
    return kept


def is_weak(detections, original_brightness):
    good = [d for d in detections if d[5] >= MIN_CONF and len(d[4].strip()) >= 2]
    if len(good) < 3:
        return True
    if float(np.mean([d[5] for d in good])) < 0.55:
        return True
    return original_brightness < 90


def reading_order(detections):
    return sorted(detections, key=lambda d: (round(d[1] / 40), d[0]))


def extract(data: bytes):
    """Decode an image, run OCR, then extract balanced book-identification keywords."""
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Không đọc được file ảnh (cần JPG, PNG, WebP...)")

    original_height, original_width = image.shape[:2]
    original_brightness = brightness(image)
    prepared = prepare(image)

    pass_a = run_ocr(prepared)
    pass_b = run_ocr(prepared, shrink=CONFIRM_SHRINK)
    passes = [pass_a, pass_b]
    enhanced_used = False

    if is_weak(pass_a, original_brightness):
        passes.append(run_ocr(enhance(prepared)))
        enhanced_used = True

    detections = merge(*passes)
    # Detections use coordinates in the padded/resized image. Keyword geometry
    # is normalized against that same image coordinate system.
    keyword_result = extract_keywords(
        detections,
        image_width=prepared.shape[1],
        image_height=prepared.shape[0],
    )

    return {
        "query": keyword_result["query"],
        "title": keyword_result["title"],
        "extra": keyword_result["extra"],
        "authors": keyword_result["authors"],
        "subtitle": keyword_result["subtitle"],
        "keywords": keyword_result["keywords"],
        "all_text": [d[4] for d in reading_order(detections) if d[5] >= MIN_CONF],
        "groups": keyword_result["groups"],
        "enhanced": enhanced_used,
        "image_size": {"width": original_width, "height": original_height},
    }
