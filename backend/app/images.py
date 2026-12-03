"""Validate encoded images and blur frontal faces on a normalized pixel array."""

from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .settings import MAX_PIXELS, MAX_SIDE, MAX_UPLOAD_BYTES, MIN_SIDE

IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


class InvalidImage(ValueError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def decode_image(data: bytes, content_type: str | None = None) -> tuple[Image.Image, str]:
    if len(data) > MAX_UPLOAD_BYTES:
        raise InvalidImage("The image exceeds 10 MiB.", 413)
    try:
        with Image.open(BytesIO(data), formats=list(IMAGE_TYPES)) as source:
            detected_type = IMAGE_TYPES.get(source.format)
            if detected_type is None:
                raise InvalidImage("Upload a supported still JPEG, PNG or WebP image.", 415)
            if content_type is not None and content_type != detected_type:
                raise InvalidImage("The upload type does not match the image bytes.", 415)
            if getattr(source, "is_animated", False):
                raise InvalidImage("Upload a still image.", 415)
            width, height = source.size
            if not (MIN_SIDE <= min(width, height) and max(width, height) <= MAX_SIDE
                    and width * height <= MAX_PIXELS):
                raise InvalidImage("Each side must be 32–4096 px, with at most 12 megapixels.")
            source.verify()
        with Image.open(BytesIO(data), formats=list(IMAGE_TYPES)) as source:
            oriented = ImageOps.exif_transpose(source)
            mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            return oriented.convert(mode), detected_type
    except InvalidImage:
        raise
    except Image.DecompressionBombError as exc:
        raise InvalidImage("The image exceeds the dimension limit.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise InvalidImage("Upload a readable JPEG, PNG or WebP image.", 415) from exc


class FaceBlur:
    def __init__(self):
        import cv2

        self.cv2 = cv2
        cv2.setNumThreads(1)
        model = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        self.detector = cv2.CascadeClassifier(str(model))
        if self.detector.empty():
            raise RuntimeError("Could not load the OpenCV frontal face detector.")

    def __call__(self, original: bytes) -> tuple[bytes, int]:
        cv2 = self.cv2
        image, _ = decode_image(original)
        pixels = np.array(image)
        gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
        scale = min(1.0, 1400 / max(gray.shape))
        reduced = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        faces = self.detector.detectMultiScale(
            cv2.equalizeHist(reduced), scaleFactor=1.1, minNeighbors=5, minSize=(24, 24)
        )
        height, width = gray.shape
        for x, y, face_width, face_height in faces:
            left = max(0, int((x - 0.18 * face_width) / scale))
            top = max(0, int((y - 0.22 * face_height) / scale))
            right = min(width, int((x + 1.18 * face_width) / scale))
            bottom = min(height, int((y + 1.22 * face_height) / scale))
            region = pixels[top:bottom, left:right]
            # Reduce detail before applying a soft blur to the expanded face region.
            detail = cv2.resize(region, (5, 5), interpolation=cv2.INTER_AREA)
            enlarged = cv2.resize(detail, (right - left, bottom - top), interpolation=cv2.INTER_LINEAR)
            pixels[top:bottom, left:right] = cv2.GaussianBlur(enlarged, (0, 0), sigmaX=4)
        output = BytesIO()
        Image.fromarray(pixels).save(output, format="PNG", compress_level=2)
        return output.getvalue(), len(faces)
