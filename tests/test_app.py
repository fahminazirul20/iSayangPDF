"""Run with:  .venv\\Scripts\\python -m unittest discover tests -v

The Office tests use the installed Word, PowerPoint and Excel.
The UI tests drive the real window (it appears briefly).
"""
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pypdf import PdfReader, PdfWriter
from PySide6.QtWidgets import QApplication

from app.core import pdfops
from app.core.adjust import FULL, Adjust, rotate_crop
from app.core.files import output_path
from app.core.office import Office, OfficeError
from app.ui import report
from app.ui.main_window import MainWindow
from app.version import SUPPORT_EMAIL


def pages(path):
    return len(PdfReader(str(path)).pages)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def pdf(self, name="doc.pdf", count=5):
        writer = PdfWriter()
        for _ in range(count):
            writer.add_blank_page(width=595, height=842)
        path = self.dir / name
        with open(path, "wb") as handle:
            writer.write(handle)
        return path

    def image(self, name="photo.png", mode="RGBA"):
        path = self.dir / name
        Image.new(mode, (300, 200), "red").save(path)
        return path


class PdfTests(Base):
    def test_output_never_overwrites(self):
        source = self.pdf()
        self.assertEqual(output_path(source, ".pdf").name, "doc (2).pdf")

    def test_merge_pdf_and_images(self):
        out = pdfops.merge([self.pdf(count=2), self.image(), self.image("b.jpg", "RGB")],
                           self.dir / "all.pdf")
        self.assertEqual(pages(out), 4)

    def test_split_modes(self):
        source = self.pdf()
        self.assertEqual([pages(p) for p in pdfops.split(source)], [1] * 5)
        self.assertEqual([pages(p) for p in pdfops.split(source, mode="chunk", size=2)], [2, 2, 1])
        self.assertEqual([pages(p) for p in pdfops.split(source, mode="ranges", ranges="1-2, 4-")],
                         [2, 2])
        one = pdfops.split(source, mode="ranges", ranges="1,3", single_file=True)
        self.assertEqual([pages(p) for p in one], [2])

    def test_bad_ranges(self):
        for text in ("", "0", "6", "3-1", "a", "1-2-3"):
            with self.subTest(text), self.assertRaises(pdfops.PdfError):
                pdfops.parse_ranges(text, 5)

    def test_password_protected(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.encrypt("secret")
        path = self.dir / "locked.pdf"
        with open(path, "wb") as handle:
            writer.write(handle)
        with self.assertRaisesRegex(pdfops.PdfError, "password"):
            pdfops.split(path)

    def test_to_images(self):
        source = self.pdf(count=2)
        for fmt, suffix in pdfops.IMAGE_FORMATS.items():
            folder = pdfops.to_images(source, fmt=fmt, dpi=72)
            self.assertEqual(len(list(folder.glob(f"*{suffix}"))), 2, fmt)

    def test_to_pptx(self):
        out = pdfops.to_pptx(self.pdf(count=3), self.dir / "out.pptx")
        self.assertEqual(len(Presentation(str(out)).slides), 3)


class AdjustTests(Base):
    """A picture with four coloured corners shows exactly which part was kept."""

    COLOURS = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255), "black": (0, 0, 0)}
    TOP_LEFT = (0.0, 0.0, 0.5, 0.5)

    def quadrants(self):
        image = Image.new("RGB", (400, 600))
        for name, box in (("red", (0, 0, 200, 300)), ("green", (200, 0, 400, 300)),
                          ("blue", (0, 300, 200, 600)), ("black", (200, 300, 400, 600))):
            image.paste(self.COLOURS[name], box)
        path = self.dir / "quad.png"
        image.save(path)
        return path

    def assert_shows(self, pdf, colour, landscape):
        with pdfops.open_pdf(pdf) as doc:
            image = pdfops.render_page(doc, 0, 1)
        self.assertEqual(image.width > image.height, landscape)
        for x, y in ((0.1, 0.1), (0.9, 0.9)):
            pixel = image.getpixel((int(x * image.width), int(y * image.height)))
            for got, want in zip(pixel, self.COLOURS[colour]):
                self.assertAlmostEqual(got, want, delta=40, msg=f"{colour}: {pixel}")

    def test_top_left_after_every_rotation(self):
        picture = self.quadrants()
        plain = pdfops.image_to_pdf(picture, self.dir / "plain.pdf")
        turned = pdfops.adjust_pdf(plain, self.dir / "turned.pdf", {None: Adjust(90)})
        # Turning clockwise brings blue, black, green to the top left in turn.
        for rotation, colour in ((0, "red"), (90, "blue"), (180, "black"), (270, "green")):
            adjust = {None: Adjust(rotation, self.TOP_LEFT)}
            with self.subTest(rotation=rotation):
                landscape = rotation in (90, 270)
                self.assert_shows(pdfops.image_to_pdf(picture, self.dir / "i.pdf", adjust),
                                  colour, landscape)
                self.assert_shows(pdfops.adjust_pdf(plain, self.dir / "p.pdf", adjust),
                                  colour, landscape)
        # A PDF page that was already rotated.
        out = pdfops.adjust_pdf(turned, self.dir / "t.pdf", {None: Adjust(0, self.TOP_LEFT)})
        self.assert_shows(out, "blue", True)

    def test_merge_one_page_only_and_originals_untouched(self):
        source = self.pdf(count=3)
        before = source.read_bytes()
        out = pdfops.merge([str(source)], self.dir / "m.pdf", {str(source): {1: Adjust(90)}})
        self.assertEqual([p.rotation for p in PdfReader(str(out)).pages], [0, 90, 0])
        self.assertEqual(source.read_bytes(), before)

    def test_rotate_crop_round_trip(self):
        crop = (0.1, 0.2, 0.7, 0.9)
        result = crop
        for _ in range(4):
            result = rotate_crop(result, 90)
        for got, want in zip(result, crop):
            self.assertAlmostEqual(got, want)
        self.assertEqual(rotate_crop(FULL, 90), FULL)


class ReportTests(Base):
    def test_report_hides_file_names_and_home_folder(self):
        private = str(Path.home() / "Docs" / "Salary Ali 2022.docx")
        text = report.build_report(f"Office could not convert Salary Ali 2022.docx in {private}",
                                   [private])
        self.assertNotIn("Salary", text)
        self.assertNotIn(str(Path.home()), text)
        self.assertIn("<file>.docx", text)

    def test_long_report_is_shortened_for_email(self):
        url = report.mail_url("x" * 10000)
        self.assertTrue(url.startswith(f"mailto:{SUPPORT_EMAIL}?subject="))
        self.assertLess(len(url), 2100)

    def test_unexpected_error_is_logged(self):
        import os
        import sys
        from unittest import mock

        QApplication.instance() or QApplication([])
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.dir)}), \
                mock.patch.object(report.ReportDialog, "exec") as dialog, \
                mock.patch.object(sys, "excepthook"), \
                mock.patch.object(threading, "excepthook"):
            report.install(lambda: [])
            try:
                raise ValueError("boom")
            except ValueError:
                sys.excepthook(*sys.exc_info())
            report.shutdown()
            dialog.assert_called_once()
            self.assertIn("boom", (report.log_dir() / "errors.log").read_text())
            self.assertEqual(list(report.log_dir().glob("crash-*")), [])


class OfficeTests(Base):
    def test_documents_to_pdf_and_back_to_word(self):
        text = self.dir / "notes.txt"
        text.write_text("Hello from the file converter")
        sheet = self.dir / "table.csv"
        sheet.write_text("name,qty\napple,3\n")
        deck = Presentation()
        deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "Hello"
        slides = self.dir / "slides.pptx"
        deck.save(str(slides))

        with Office() as office:
            for source in (text, sheet, slides):
                with self.subTest(source.name):
                    out = office.to_pdf(source, self.dir / f"{source.stem}.pdf")
                    self.assertGreaterEqual(pages(out), 1)
            docx = office.pdf_to_docx(self.dir / "notes.pdf", self.dir / "back.docx")
            self.assertGreater(docx.stat().st_size, 0)
            broken = self.dir / "broken.docx"
            broken.write_bytes(b"PK\x03\x04 not really a document")
            with self.assertRaises(OfficeError):
                office.to_pdf(broken, self.dir / "broken.pdf")


class UiTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def run_page(self, window, index, files):
        window.show_page(index)
        page = window.pages[index]
        page.files.add([str(f) for f in files])
        errors = []
        page.action.click()
        self.assertIsNotNone(window.job, "job did not start")
        window.job.completed.connect(lambda _, e: errors.extend(e))
        deadline = time.time() + 90
        while window.job and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertIsNone(window.job, "job did not finish")
        self.assertEqual(errors, [])

    def test_every_tool_from_the_window(self):
        window = MainWindow()
        window.show()
        image = self.image()
        source = self.pdf(count=2)
        text = self.dir / "letter.txt"
        text.write_text("Dear reader")

        window.pages[0].combine.setChecked(True)
        window.pages[0].files.add([str(image)])
        window.preview.apply_adjust(Adjust(90), 0, True)
        self.assertIn("adjusted", window.pages[0].files.list.item(0).text())
        self.run_page(window, 0, [image, text])
        first = PdfReader(str(self.dir / "photo_combined.pdf")).pages[0].mediabox
        self.assertLess(first.width, first.height)  # 300x200 picture was turned
        self.assertEqual(pages(self.dir / "photo_combined.pdf"), 2)
        self.run_page(window, 1, [source, image])
        self.assertEqual(pages(self.dir / "merged.pdf"), 3)
        self.run_page(window, 2, [source])
        self.assertTrue((self.dir / "doc_split").is_dir())
        self.run_page(window, 3, [source])
        self.assertTrue((self.dir / "doc_images").is_dir())
        self.run_page(window, 4, [source])
        self.assertTrue((self.dir / "doc.docx").is_file())
        window.show_page(5)
        window.close()


if __name__ == "__main__":
    unittest.main()
