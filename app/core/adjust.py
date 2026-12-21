"""Crop and rotate settings chosen by the user before converting.

A file's settings are a dict {page index: Adjust}; the key None means "every page".
The originals are never modified.
"""
from dataclasses import dataclass

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject

FULL = (0.0, 0.0, 1.0, 1.0)


@dataclass(frozen=True)
class Adjust:
    rotation: int = 0       # clockwise degrees: 0, 90, 180 or 270
    crop: tuple = FULL      # left, top, right, bottom as fractions of the rotated page

    @property
    def is_identity(self) -> bool:
        return self.rotation % 360 == 0 and self.crop == FULL


def for_page(adjustments, index) -> Adjust:
    adjustments = adjustments or {}
    return adjustments.get(index, adjustments.get(None, Adjust()))


def rotate_crop(crop, degrees):
    """Where a crop box ends up after turning the page clockwise."""
    for _ in range((degrees // 90) % 4):
        left, top, right, bottom = crop
        crop = (1 - bottom, left, 1 - top, right)
    return crop


def adjust_image(image: Image.Image, adjust: Adjust) -> Image.Image:
    if adjust.rotation % 360:
        image = image.rotate(-adjust.rotation, expand=True)
    if adjust.crop != FULL:
        left, top, right, bottom = adjust.crop
        x, y = round(left * image.width), round(top * image.height)
        image = image.crop((x, y, max(x + 1, round(right * image.width)),
                            max(y + 1, round(bottom * image.height))))
    return image


def _crop_page(page, crop):
    """Set the page's visible area. Fractions refer to the page as it is displayed."""
    box = page.cropbox
    x0, y0, x1, y1 = float(box.left), float(box.bottom), float(box.right), float(box.top)
    width, height = x1 - x0, y1 - y0
    turn = page.rotation % 360

    def point(u, v):        # displayed position (from top left) -> PDF coordinates
        if turn == 90:
            return x0 + v * width, y0 + u * height
        if turn == 180:
            return x1 - u * width, y0 + v * height
        if turn == 270:
            return x1 - v * width, y1 - u * height
        return x0 + u * width, y1 - v * height

    ax, ay = point(crop[0], crop[1])
    bx, by = point(crop[2], crop[3])
    page.cropbox = RectangleObject((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))


def adjust_reader(reader: PdfReader, adjustments) -> PdfWriter:
    writer = PdfWriter()
    writer.append(reader)
    for index, page in enumerate(writer.pages):
        adjust = for_page(adjustments, index)
        if adjust.rotation % 360:
            page.rotate(adjust.rotation)
        if adjust.crop != FULL:
            _crop_page(page, adjust.crop)
    return writer
