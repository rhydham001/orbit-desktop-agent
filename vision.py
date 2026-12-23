import base64
import re

from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapDecoder, BitmapPixelFormat
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream


def clean(s):
    return " ".join(re.findall(r"\w+", s.casefold()))


async def read(image):
    engine = OcrEngine.try_create_from_user_profile_languages()
    if not engine:
        raise RuntimeError("Install Windows English OCR in Language settings.")
    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(base64.b64decode(image["data"]))
    await writer.store_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async(
        BitmapPixelFormat.BGRA8, BitmapAlphaMode.IGNORE
    )
    result = await engine.recognize_async(bitmap)
    lines = []
    for line in result.lines:
        words = []
        for w in line.words:
            r = w.bounding_rect
            words.append(
                (
                    w.text,
                    (r.x + r.width / 2) / bitmap.pixel_width,
                    (r.y + r.height / 2) / bitmap.pixel_height,
                )
            )
        lines.append(words)
    return lines


def locate(lines, label):
    label = clean(label)
    hits = []
    if label:
        for words in lines:
            for i, (word, x, y) in enumerate(words):
                if not clean(word):
                    continue
                phrase = ""
                for token, _, _ in words[i:]:
                    phrase = clean(phrase + " " + token)
                    if phrase == label:
                        hits.append(dict(point=dict(x=x, y=y)))
                        break
                    if not label.startswith(phrase):
                        break
    if len(hits) != 1:
        raise ValueError(
            "Multiple matches. Use a longer label." if hits else "Label not found on this display."
        )
    return hits[0]
