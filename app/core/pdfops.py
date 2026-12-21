"""PDF and image operations (no Microsoft Office needed)."""
import io
import threading
from contextlib import contextmanager
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageOps, ImageSequence
from pypdf import PdfReader, PdfWriter

from .adjust import adjust_image, adjust_reader, for_page
from .files import kind_of, unique_dir, unique_path

# PDFium is not thread safe, so every call into it goes through this lock.
PDFIUM_LOCK = threading.RLock()

IMAGE_FORMATS = {"PNG": ".png", "JPG": ".jpg", "WEBP": ".webp", "TIFF": ".tiff"}


class PdfError(Exception):
    pass


def _reader(path) -> PdfReader:
    reader = PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(""):
        raise PdfError(f"{Path(path).name} is password protected")
    return reader


def _write(writer: PdfWriter, out: Path) -> Path:
    with open(out, "wb") as handle:
        writer.write(handle)
    return out


def page_count(path) -> int:
    with open_pdf(path) as doc:
        return len(doc)


@contextmanager
def open_pdf(path):
    with PDFIUM_LOCK:
        doc = pdfium.PdfDocument(str(path))
    try:
        yield doc
    finally:
        with PDFIUM_LOCK:
            doc.close()


def render_page(doc, index: int, scale: float) -> Image.Image:
    with PDFIUM_LOCK:
        page = doc[index]
        try:
            return page.render(scale=scale).to_pil().convert("RGB")
        finally:
            page.close()


# ---------- images ----------

def _flatten(image: Image.Image) -> Image.Image:
    """Apply camera rotation and put transparent areas on white."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def load_image(path) -> Image.Image:
    """First page of an image file, upright and without transparency."""
    with Image.open(path) as image:
        return _flatten(image)


def image_to_pdf_bytes(path, adjustments=None) -> bytes:
    with Image.open(path) as image:
        # Only TIFF frames are real pages; GIF/WEBP frames are animation.
        if Path(path).suffix.lower() in (".tif", ".tiff"):
            pages = [_flatten(frame.copy()) for frame in ImageSequence.Iterator(image)]
        else:
            pages = [_flatten(image)]
    pages = [adjust_image(page, for_page(adjustments, i)) for i, page in enumerate(pages)]
    buffer = io.BytesIO()
    pages[0].save(buffer, "PDF", save_all=True, append_images=pages[1:],
                  resolution=150, quality=95)
    return buffer.getvalue()


def image_to_pdf(path, out, adjustments=None) -> Path:
    out = Path(out)
    out.write_bytes(image_to_pdf_bytes(path, adjustments))
    return out


def adjust_pdf(path, out, adjustments) -> Path:
    """Write a rotated / cropped copy of a PDF."""
    return _write(adjust_reader(_reader(path), adjustments), Path(out))


# ---------- merge / split ----------

def merge(paths, out, adjustments=None) -> Path:
    """Combine PDF files and images, in the given order, into one PDF."""
    if not paths:
        raise PdfError("Nothing to merge")
    writer = PdfWriter()
    adjustments = adjustments or {}
    for path in paths:
        own = adjustments.get(path)
        if kind_of(path) == "image":
            writer.append(PdfReader(io.BytesIO(image_to_pdf_bytes(path, own))))
        elif own:
            buffer = io.BytesIO()
            adjust_reader(_reader(path), own).write(buffer)
            writer.append(PdfReader(buffer))
        else:
            writer.append(_reader(path))
    return _write(writer, unique_path(out))


def parse_ranges(text: str, total: int) -> list[list[int]]:
    """'1-3, 5, 8-' -> [[0, 1, 2], [4], [7, ... total-1]]"""
    groups = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        start, dash, end = part.partition("-")
        try:
            first = int(start) if start else 1
            last = int(end) if end else (total if dash else first)
        except ValueError:
            raise PdfError(f"'{part}' is not a valid page range") from None
        if not 1 <= first <= last <= total:
            raise PdfError(f"'{part}' is outside pages 1-{total}")
        groups.append(list(range(first - 1, last)))
    if not groups:
        raise PdfError("Enter at least one page or range, for example 1-3, 5")
    return groups


def split(path, out_parent=None, *, mode="every", ranges="", size=1, single_file=False) -> list[Path]:
    """mode: 'every' (one file per page), 'chunk' (every N pages) or 'ranges'."""
    path = Path(path)
    reader = _reader(path)
    total = len(reader.pages)
    if mode == "every":
        groups = [[i] for i in range(total)]
    elif mode == "chunk":
        if size < 1:
            raise PdfError("Pages per file must be 1 or more")
        groups = [list(range(i, min(i + size, total))) for i in range(0, total, size)]
    elif mode == "ranges":
        groups = parse_ranges(ranges, total)
        if single_file:
            groups = [[i for group in groups for i in group]]
    else:
        raise PdfError(f"Unknown split mode: {mode}")

    parent = Path(out_parent) if out_parent else path.parent
    folder = unique_dir(parent / f"{path.stem}_split")
    outputs = []
    for number, group in enumerate(groups, 1):
        writer = PdfWriter()
        for index in group:
            writer.add_page(reader.pages[index])
        first, last = group[0] + 1, group[-1] + 1
        if single_file and mode == "ranges":
            label = "selected_pages"
        else:
            label = f"p{first}" if len(group) == 1 else f"p{first}-{last}"
        outputs.append(_write(writer, unique_path(folder / f"{number:03d}_{path.stem}_{label}.pdf")))
    return outputs


# ---------- PDF -> images ----------

def to_images(path, out_parent=None, *, fmt="PNG", dpi=150, cancelled=lambda: False) -> Path:
    """Save every page as an image in a new folder and return the folder."""
    path = Path(path)
    _reader(path)  # gives a clear message for password protected files
    parent = Path(out_parent) if out_parent else path.parent
    with open_pdf(path) as doc:
        folder = unique_dir(parent / f"{path.stem}_images")
        width = max(3, len(str(len(doc))))
        for index in range(len(doc)):
            if cancelled():
                break
            image = render_page(doc, index, dpi / 72)
            options = {"dpi": (dpi, dpi)}
            if fmt in ("JPG", "WEBP"):
                options["quality"] = 92
            if fmt == "TIFF":
                options["compression"] = "tiff_lzw"
            name = f"{path.stem}_page_{index + 1:0{width}d}{IMAGE_FORMATS[fmt]}"
            image.save(folder / name, **options)
    return folder


# ---------- PDF -> PowerPoint ----------

def to_pptx(path, out, *, dpi=150, cancelled=lambda: False) -> Path | None:
    """One picture slide per page. Looks like the PDF; text is not editable."""
    from pptx import Presentation
    from pptx.util import Emu

    _reader(path)
    deck = Presentation()
    emu_per_point = 12700
    with open_pdf(path) as doc:
        with PDFIUM_LOCK:
            first_w, first_h = doc[0].get_size()
        # PowerPoint only allows slide sides between 1 and 56 inches.
        fit = min(1.0, 56 * 72 / max(first_w, first_h))
        fit = max(fit, 72 / min(first_w, first_h))
        deck.slide_width = Emu(min(int(first_w * fit * emu_per_point), 51206400))
        deck.slide_height = Emu(min(int(first_h * fit * emu_per_point), 51206400))
        for index in range(len(doc)):
            if cancelled():
                return None
            image = render_page(doc, index, dpi / 72)
            buffer = io.BytesIO()
            image.save(buffer, "PNG")
            buffer.seek(0)
            scale = min(deck.slide_width / image.width, deck.slide_height / image.height)
            width, height = int(image.width * scale), int(image.height * scale)
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            slide.shapes.add_picture(buffer, (deck.slide_width - width) // 2,
                                     (deck.slide_height - height) // 2, width, height)
    deck.save(str(out))
    return Path(out)
