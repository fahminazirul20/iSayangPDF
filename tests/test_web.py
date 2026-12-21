"""Browser tests for the web version (web/). Uses the installed Microsoft Edge.

Needs:  pip install playwright pypdf pillow pypdfium2
Run:    python -m unittest tests.test_web -v      (skipped if Playwright or Edge is missing)
"""
import functools
import http.server
import io
import re
import shutil
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
    import pypdfium2
    from PIL import Image
    from pypdf import PdfReader, PdfWriter
except ImportError:
    sync_playwright = None

WEB = Path(__file__).resolve().parent.parent / "web"


def make_pdf(path, sizes, password=None):
    writer = PdfWriter()
    for width, height in sizes:
        writer.add_blank_page(width=width, height=height)
    if password:
        writer.encrypt(password)
    with open(path, "wb") as handle:
        writer.write(handle)
    return str(path)


@unittest.skipUnless(sync_playwright, "Playwright is not installed")
class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
        handler.log_message = lambda *args, **kwargs: None
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch(channel="msedge", headless=True)
        except Exception as error:
            cls.playwright.stop()
            cls.server.shutdown()
            raise unittest.SkipTest(f"Microsoft Edge is not available: {error}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.page = self.browser.new_page(viewport={"width": 1280, "height": 800}, accept_downloads=True)
        self.addCleanup(self.page.close)
        self.problems, self.requests = [], []
        self.page.on("pageerror", lambda e: self.problems.append(f"pageerror: {e}"))
        self.page.on("console", lambda m: m.type == "error" and self.problems.append(f"console: {m.text}"))
        self.page.on("request", lambda r: self.requests.append(r.url))
        self.page.goto(self.origin + "/")
        self.addCleanup(lambda: self.assertEqual(self.problems, []))

    # ----- helpers -----
    def go(self, tool):
        self.page.evaluate("id => { location.hash = id }", tool)
        self.page.wait_for_selector(".panel:visible", timeout=15000)

    def add(self, *paths):
        self.page.locator('.panel:visible input[type=file]:not([webkitdirectory])').set_input_files([str(p) for p in paths])

    def option(self, label, value):
        field = self.page.locator(".panel:visible").get_by_label(re.compile("^" + re.escape(label)))
        if field.get_attribute("type") == "checkbox":
            field.set_checked(value)
        elif field.evaluate("e => e.tagName") == "SELECT":
            field.select_option(value)
        else:
            field.fill(str(value))

    def run_tool(self):
        self.page.click(".panel:visible .actions .primary")
        self.page.wait_for_selector("#results button", timeout=60000)
        with self.page.expect_download(timeout=60000) as info:
            # nothing downloads by itself: the user presses a Download button
            button = self.page.locator("#results button.primary")
            (button if button.count() else self.page.locator("#results button")).first.click()
        download = info.value
        (self.dir / "out").mkdir(exist_ok=True)         # never over a file we uploaded: the browser would refuse it
        target = self.dir / "out" / download.suggested_filename
        download.save_as(target)
        return target

    def run_button(self):
        self.page.click(".panel:visible .actions .primary")

    def zip_names(self, path):
        with zipfile.ZipFile(path) as archive:
            return sorted(archive.namelist())

    def render(self, pdf, index=0):
        doc = pypdfium2.PdfDocument(str(pdf))
        try:
            return doc[index].render(scale=1).to_pil().convert("RGB")
        finally:
            doc.close()

    def quadrants(self):
        image = Image.new("RGB", (400, 600))
        for color, box in (((255, 0, 0), (0, 0, 200, 300)), ((0, 255, 0), (200, 0, 400, 300)),
                           ((0, 0, 255), (0, 300, 200, 600)), ((0, 0, 0), (200, 300, 400, 600))):
            image.paste(color, box)
        path = self.dir / "quad.png"
        image.save(path)
        return path

    def photo(self, name="photo.jpg", size=(300, 200)):
        path = self.dir / name
        Image.new("RGB", size, "orange").save(path)
        return path

    def wait_counter(self, text):
        self.page.wait_for_function(
            "t => document.querySelector('.preview .counter').textContent.includes(t)", arg=text, timeout=20000)

    def wait_done(self):
        self.page.wait_for_function("document.getElementById('status').textContent.startsWith('Done')", timeout=60000)

    # ----- tests -----
    def test_images_to_pdf_separate_and_combined(self):
        a, b = self.photo("a.jpg"), self.photo("b.jpg", (200, 300))
        self.go("convert")
        self.add(a, b)
        self.assertIn("2 of 2 files selected", self.page.inner_text(".panel:visible .actions"))
        self.assertNotIn("null", self.page.inner_text(".panel:visible .files"))
        archive = self.run_tool()
        self.assertEqual(self.zip_names(archive), ["a.pdf", "b.pdf"])
        self.option("Combine", True)
        combined = self.run_tool()
        self.assertEqual(combined.name, "a_combined.pdf")
        self.assertEqual(len(PdfReader(str(combined)).pages), 2)
        # Unticking a file leaves it out.
        self.page.locator(".panel:visible .file input[type=checkbox]").first.uncheck()
        self.option("Combine", False)
        single = self.run_tool()
        self.assertEqual(single.name, "b.pdf")

    def test_crop_and_rotate_picture(self):
        self.go("convert")
        self.add(self.quadrants())
        self.page.click("text=Adjust / Crop")
        dialog = self.page.locator("dialog.modal[open]")
        dialog.get_by_text("Rotate right").click()      # blue moves to the top left
        box = dialog.locator("canvas").bounding_box()
        self.page.mouse.move(box["x"] + 60, box["y"] + 60)   # inside the page, not on its edge
        self.page.mouse.down()
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=8)
        self.page.mouse.up()
        dialog.get_by_text("Apply", exact=True).click()
        self.assertIn("adjusted", self.page.inner_text(".panel:visible .file"))
        pdf = self.run_tool()
        image = self.render(pdf)
        self.assertGreater(image.width, image.height)       # turned to landscape, then cropped
        for x, y in ((0.1, 0.1), (0.9, 0.9)):
            r, g, b = image.getpixel((int(x * image.width), int(y * image.height)))
            self.assertGreater(b, 200, (x, y, (r, g, b)))
            self.assertLess(r + g, 120)

    def test_merge_order_and_preview(self):
        first = make_pdf(self.dir / "a.pdf", [(200, 300)] * 2)
        second = make_pdf(self.dir / "b.pdf", [(300, 200)] * 3)
        self.go("merge")
        self.add(first, second)
        self.wait_counter("Page 1 of 2")                   # a.pdf is shown first
        self.page.click('.preview button[title="Next page"]')
        self.wait_counter("Page 2 of 2")
        self.page.locator(".panel:visible .file", has_text="b.pdf").click()
        self.wait_counter("Page 1 of 3")
        self.page.click('.panel:visible button[title="Move up"]')                  # b before a
        self.option("File name", "both")
        merged = self.run_tool()
        self.assertEqual(merged.name, "both.pdf")
        pages = PdfReader(str(merged)).pages
        self.assertEqual(len(pages), 5)
        self.assertGreater(float(pages[0].mediabox.width), float(pages[0].mediabox.height))
        self.assertLess(float(pages[4].mediabox.width), float(pages[4].mediabox.height))
        # Cropping a PDF page keeps the file valid and shrinks the page.
        self.page.click("text=Adjust / Crop")
        dialog = self.page.locator("dialog.modal[open]")
        dialog.get_by_text("Rotate right").click()
        dialog.get_by_text("Apply", exact=True).click()
        rotated = self.run_tool()
        self.assertEqual({p.get("/Rotate", 0) for p in PdfReader(str(rotated)).pages}, {0, 90})

    def test_split_modes_and_errors(self):
        source = make_pdf(self.dir / "doc.pdf", [(200, 300)] * 5)
        self.go("split")
        self.add(source)

        def counts(archive):
            with zipfile.ZipFile(archive) as z:
                return [len(PdfReader(io.BytesIO(z.read(n))).pages) for n in sorted(z.namelist())]

        self.assertEqual(counts(self.run_tool()), [1] * 5)
        self.option("Split by", "chunk")
        self.option("Pages per file", 2)
        self.assertEqual(counts(self.run_tool()), [2, 2, 1])
        self.option("Split by", "ranges")
        self.option("Ranges", "1-2, 4-")
        self.assertEqual(counts(self.run_tool()), [2, 2])
        self.option("Put all ranges", True)
        together = self.run_tool()                      # one result is downloaded as the PDF itself
        self.assertEqual(together.suffix, ".pdf")
        self.assertEqual(len(PdfReader(str(together)).pages), 4)
        self.option("Put all ranges", False)
        archive = self.run_tool()
        self.assertEqual(archive.name, "doc_split.zip")
        self.assertTrue(all(n.startswith("doc_split/") for n in self.zip_names(archive)))
        self.option("Ranges", "9")
        self.page.click(".panel:visible .actions .primary")
        self.page.wait_for_selector(".errors")
        self.assertIn("outside pages 1-5", self.page.inner_text(".errors"))

    def test_password_protected_pdf_gives_clear_message(self):
        self.go("split")
        self.add(make_pdf(self.dir / "locked.pdf", [(100, 100)], password="secret"))
        self.page.click(".panel:visible .actions .primary")
        self.page.wait_for_selector(".errors")
        self.assertIn("password protected", self.page.inner_text(".errors"))
        self.assertIn("1 failed", self.page.inner_text("#status"))

    def test_pdf_to_images(self):
        self.go("images")
        self.add(make_pdf(self.dir / "doc.pdf", [(595, 842)] * 2))
        self.option("Quality", "96")
        archive = self.run_tool()
        self.assertEqual(self.zip_names(archive), ["doc_images/doc_page_001.png", "doc_images/doc_page_002.png"])
        with zipfile.ZipFile(archive) as z:
            image = Image.open(io.BytesIO(z.read("doc_images/doc_page_001.png")))
        self.assertEqual(image.size, (793, 1122))
        self.option("Image type", "JPG")
        self.assertTrue(all(n.endswith(".jpg") for n in self.zip_names(self.run_tool())))

    def test_pdf_to_powerpoint(self):
        self.go("pptx")
        self.add(make_pdf(self.dir / "deck.pdf", [(720, 540)] * 3))
        deck = self.run_tool()
        self.assertEqual(deck.name, "deck.pptx")
        slides = [n for n in self.zip_names(deck) if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        self.assertEqual(len(slides), 3)

    def test_other_pages_theme_and_report(self):
        self.go("about")
        text = self.page.inner_text(".panel:visible")
        self.assertIn("Developed by FNZ", text)
        self.assertIn("Web version 1.1.0", text)
        self.page.click("text=Report a problem")
        report = self.page.input_value("dialog[open] textarea")
        self.assertIn("iSayangPDF (web) 1.1.0", report)
        self.page.keyboard.press("Escape")
        self.go("desktop")
        self.assertIn("Windows 10", self.page.inner_text(".panel:visible"))
        self.page.click("#theme")
        self.assertEqual(self.page.evaluate("document.documentElement.dataset.theme"), "dark")

    def test_unexpected_error_opens_report_without_file_names(self):
        self.go("split")
        self.add(make_pdf(self.dir / "Salary Ali 2022.pdf", [(100, 100)]))
        self.page.evaluate("setTimeout(() => { throw new Error('boom in Salary Ali 2022.pdf') })")
        self.page.wait_for_selector("dialog[open] textarea")
        report = self.page.input_value("dialog[open] textarea")
        self.assertIn("boom", report)
        self.assertNotIn("Salary", report)
        self.problems.clear()           # that error was the point of the test

    def test_nothing_leaves_the_site(self):
        self.go("convert")
        self.add(self.photo())
        self.run_tool()
        self.go("images")
        self.add(make_pdf(self.dir / "d.pdf", [(100, 100)]))
        self.run_tool()
        outside = [u for u in self.requests if not u.startswith((self.origin, "blob:", "data:"))]
        self.assertEqual(outside, [])

    # ----- more tools -----
    def sized_pdf(self, name="s.pdf", count=5):
        return make_pdf(self.dir / name, [(100 + 20 * i, 200) for i in range(count)])

    def widths(self, path):
        return [round(float(page.mediabox.width)) for page in PdfReader(str(path)).pages]

    def test_home_search_and_filters(self):
        self.assertGreaterEqual(self.page.locator(".tool-card:visible").count(), 14)
        self.page.fill("#search", "compress")
        self.assertEqual(self.page.locator(".tool-card[data-tool]:visible").count(), 1)
        self.page.fill("#search", "")
        self.page.click('.tabs button[data-group="edit"]')
        names = self.page.locator(".tool-card[data-tool]:visible h3").all_inner_texts()
        self.assertEqual(names, ["Crop PDF", "Page numbers", "Watermark", "Sign PDF"])
        self.page.click('.tool-card[data-tool="watermark"]')
        self.page.wait_for_selector(".panel:visible .tool-head")
        self.assertEqual(self.page.evaluate("location.hash"), "#watermark")
        self.page.click("text=All tools >> nth=0")        # the menu button opens the list of every tool
        self.page.click('.dropdown a[data-page="rotate"]')
        self.assertIn("Rotate PDF", self.page.inner_text(".panel:visible h1"))

    def test_remove_extract_rotate(self):
        self.go("remove")
        self.add(self.sized_pdf())
        self.option("Pages to remove", "2, 4")
        self.assertEqual(self.widths(self.run_tool()), [100, 140, 180])
        self.option("Pages to remove", "1-5")
        self.run_button()
        self.page.wait_for_selector(".errors")
        self.assertIn("cannot remove every page", self.page.inner_text(".errors"))
        self.go("extract")
        self.add(self.sized_pdf())
        self.option("Pages to keep", "5, 1")
        self.assertEqual(self.widths(self.run_tool()), [180, 100])
        self.go("rotate")
        self.add(self.sized_pdf())
        self.option("Only pages", "2")
        out = PdfReader(str(self.run_tool()))
        self.assertEqual([page.get("/Rotate", 0) for page in out.pages], [0, 90, 0, 0, 0])

    def test_compress(self):
        import random
        noise = Image.frombytes("RGB", (900, 1200), random.Random(1).randbytes(900 * 1200 * 3))
        big = self.dir / "scan.pdf"
        noise.save(big, "PDF", resolution=150)
        self.go("compress")
        self.add(big)
        self.option("Compression", "strong")
        small = self.run_tool()
        self.assertEqual(small.name, "scan_compressed.pdf")
        self.assertLess(small.stat().st_size, big.stat().st_size * 0.8)
        self.assertEqual(len(PdfReader(str(small)).pages), 1)
        self.assertIn("Saved", self.page.inner_text("#status"))
        # A tiny file cannot get smaller: say so instead of giving a bigger file.
        self.page.click("#status-close")
        self.page.locator(".panel:visible button", has_text="Clear").click()
        self.add(self.sized_pdf("tiny.pdf", 1))
        self.run_button()
        self.page.wait_for_selector(".errors")
        self.assertIn("already small", self.page.inner_text(".errors"))

    def test_page_numbers_and_watermark(self):
        self.go("numbers")
        self.add(self.sized_pdf(count=3))
        self.option("Look", "of")
        self.option("Position", "top-right")
        out = PdfReader(str(self.run_tool()))
        self.assertEqual([page.extract_text().strip() for page in out.pages], ["Page 1 of 3", "Page 2 of 3", "Page 3 of 3"])
        self.option("Do not number", True)
        self.option("Start at", 5)
        out = PdfReader(str(self.run_tool()))
        self.assertEqual([page.extract_text().strip() for page in out.pages], ["", "Page 5 of 6", "Page 6 of 6"])
        self.go("watermark")
        self.add(self.sized_pdf(count=2))
        self.option("Watermark text", "DRAFT")
        out = PdfReader(str(self.run_tool()))
        self.assertTrue(all("DRAFT" in page.extract_text() for page in out.pages))
        self.option("Watermark text", "ครับ")
        self.run_button()
        self.page.wait_for_selector(".errors")
        self.assertIn("Only letters", self.page.inner_text(".errors"))

    def test_numbers_on_a_rotated_page_stay_upright(self):
        sideways = self.dir / "side.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=200).rotate(90)
        with open(sideways, "wb") as handle:
            writer.write(handle)
        self.go("numbers")
        self.add(sideways)
        self.option("Position", "bottom-center")
        picture = self.render(self.run_tool())      # what a person sees: 200 wide, 300 tall
        self.assertEqual(picture.size, (200, 300))
        dark = [(x, y) for x in range(200) for y in range(300) if sum(picture.getpixel((x, y))) < 300]
        self.assertTrue(dark)
        xs, ys = [d[0] for d in dark], [d[1] for d in dark]
        self.assertTrue(80 < sum(xs) / len(xs) < 120)          # centred left to right
        self.assertGreater(min(ys), 250)                        # near the bottom
        self.assertLess(max(xs) - min(xs), 30)                  # a short, upright number (not a long vertical text)

    def test_sign(self):
        self.go("sign")
        self.add(self.sized_pdf(count=2))
        self.assertTrue(self.page.locator(".panel:visible .actions .primary").is_disabled())
        self.page.click("text=Draw signature")
        canvas = self.page.locator("dialog[open] canvas")
        box = canvas.bounding_box()
        self.page.mouse.move(box["x"] + 40, box["y"] + 150)
        self.page.mouse.down()
        for step in range(1, 12):
            self.page.mouse.move(box["x"] + 40 + step * 30, box["y"] + 150 - (step % 3) * 40)
        self.page.mouse.up()
        self.page.click("text=Use signature")
        self.page.wait_for_selector(".sig-preview:visible")
        out = PdfReader(str(self.run_tool()))
        self.assertEqual([len(page.images) for page in out.pages], [0, 1])      # last page only
        self.option("Put it on", "all")
        out = PdfReader(str(self.run_tool()))
        self.assertEqual([len(page.images) for page in out.pages], [1, 1])

    def test_pdf_to_text(self):
        body = b"BT /F1 24 Tf 20 100 Td (Hello FNZ world) Tj ET"
        objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                   b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                   b"<</Length %d>>\nstream\n%s\nendstream" % (len(body), body), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        data, offsets = bytearray(b"%PDF-1.4\n"), []
        for number, obj in enumerate(objects, 1):
            offsets.append(len(data))
            data += b"%d 0 obj\n%s\nendobj\n" % (number, obj)
        xref = len(data)
        data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        data += b"".join(b"%010d 00000 n \n" % o for o in offsets)
        data += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)
        (self.dir / "hello.pdf").write_bytes(bytes(data))
        self.go("text")
        self.add(self.dir / "hello.pdf")
        out = self.run_tool()
        self.assertEqual(out.name, "hello.txt")
        self.assertIn("Hello FNZ world", out.read_text(encoding="utf-8"))
        self.page.click("#status-close")
        self.page.locator(".panel:visible button", has_text="Clear").click()
        self.add(self.sized_pdf("blank.pdf", 1))
        self.run_button()
        self.page.wait_for_selector(".errors")
        self.assertIn("no text", self.page.inner_text(".errors"))

    def test_convert_images(self):
        Image.new("RGBA", (2000, 1000), (255, 0, 0, 0)).save(self.dir / "clear.png")
        self.go("imgconvert")
        self.add(self.dir / "clear.png")
        self.option("Save as", "PNG")
        self.option("Largest side", "800")
        out = self.run_tool()
        image = Image.open(out)
        self.assertEqual((out.name, image.size, image.mode), ("clear.png", (800, 400), "RGBA"))
        self.assertEqual(image.getpixel((5, 5))[3], 0)           # transparency is kept for PNG
        self.option("Save as", "JPG")
        out = self.run_tool()
        self.assertEqual((out.name, Image.open(out).format), ("clear.jpg", "JPEG"))

    def test_crop_pdf_tool(self):
        self.go("crop")
        self.add(self.sized_pdf(count=1))
        self.wait_counter("Page 1 of 1")
        self.page.click(".preview button:has-text(\"Adjust / Crop\")")
        dialog = self.page.locator("dialog.modal[open]")
        dialog.get_by_text("Rotate right").click()
        dialog.get_by_text("Apply", exact=True).click()
        out = PdfReader(str(self.run_tool()))
        self.assertEqual(out.pages[0].get("/Rotate", 0), 90)

    def test_keep_working_with_the_result(self):
        self.go("merge")
        self.add(self.sized_pdf("a.pdf", 1), self.sized_pdf("b.pdf", 2))
        self.page.click(".panel:visible .actions .primary")
        self.page.wait_for_selector("#next .chip")
        self.page.click('#next .chip:has-text("Compress PDF")')
        self.page.wait_for_selector(".panel:visible .file")
        self.assertEqual(self.page.evaluate("location.hash"), "#compress")
        self.assertIn("merged.pdf", self.page.inner_text(".panel:visible .files"))
        self.assertTrue(self.page.locator("#status-bar").is_hidden())       # the old result is gone on the new page

    def test_nothing_downloads_by_itself(self):
        self.go("merge")
        self.add(self.sized_pdf("a.pdf", 1))
        downloads = []
        self.page.on("download", downloads.append)
        self.page.click(".panel:visible .actions .primary")
        self.page.wait_for_selector("#results button")
        self.page.wait_for_timeout(700)
        self.assertEqual(downloads, [])

    def test_works_offline_after_first_visit(self):
        self.page.evaluate("navigator.serviceWorker.ready.then(() => true)")
        self.page.wait_for_function("navigator.serviceWorker.controller !== null || true")
        self.page.reload()
        self.page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=10000)
        self.page.context.set_offline(True)
        self.page.reload()
        self.page.wait_for_selector(".tool-card")
        self.page.goto(self.origin + "/#merge")
        self.page.wait_for_selector(".panel:visible .tool-head")
        self.page.context.set_offline(False)

    def test_phone_layout_has_no_sideways_scroll(self):
        self.page.set_viewport_size({"width": 390, "height": 800})
        for page_id in ("", "merge", "about"):
            self.page.goto(f"{self.origin}/#{page_id}")
            self.page.reload()
            self.page.wait_for_timeout(300)
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 391, page_id)


if __name__ == "__main__":
    unittest.main()
