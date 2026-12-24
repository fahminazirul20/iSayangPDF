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
        self.page.locator(".panel:visible .file", has_text="adjusted").wait_for()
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
        self.assertIn("Web version 1.1.1", text)
        self.page.click("text=Report a problem")
        report = self.page.input_value("dialog[open] textarea")
        self.assertIn("iSayangPDF (web) 1.1.1", report)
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

    # ----- Sign PDF -----
    def draw_signature(self):
        self.page.click("text=Add signature")
        canvas = self.page.locator("dialog[open] canvas")
        box = canvas.bounding_box()
        self.page.mouse.move(box["x"] + 40, box["y"] + 150)
        self.page.mouse.down()
        for step in range(1, 12):
            self.page.mouse.move(box["x"] + 40 + step * 30, box["y"] + 150 - (step % 3) * 40)
        self.page.mouse.up()
        self.page.click("text=Use signature")
        self.page.wait_for_selector(".sig-preview:visible")

    def click_page(self, fx, fy):
        """Click the visible preview page at fractions (fx, fy) of its width and height."""
        layer = self.page.locator(".stamp-layer")
        layer.wait_for(state="visible")
        self.page.wait_for_timeout(500)             # let the preview finish resizing before measuring
        box = layer.bounding_box()
        layer.click(position={"x": box["width"] * fx, "y": box["height"] * fy})
        self.page.wait_for_selector(".stamp:visible")

    def wide_pdf(self, name="s.pdf", count=2):
        """Landscape pages (300 or 360 wide, 200 tall) so the whole page fits in the preview."""
        return make_pdf(self.dir / name, [(300 + 60 * i, 200) for i in range(count)])

    def stamps(self, path):
        """For each page: [(x, y, width, height)] of the picture drawn on it, in PDF points (empty if none)."""
        found = []
        for page in PdfReader(str(path)).pages:
            seen = []
            def visit(op, args, cm, tm, _seen=seen):
                if op == b"cm":
                    _seen.append([float(v) for v in args])
            page.extract_text(visitor_operand_before=visit)
            if not page.images:
                found.append([])
                continue
            # pdf-lib writes: move (1 0 0 1 x y), turn (1 0 0 1 0 0 when upright), then scale (w 0 0 h 0 0)
            x = sum(m[4] for m in seen if m[0] == 1 and m[3] == 1)
            y = sum(m[5] for m in seen if m[0] == 1 and m[3] == 1)
            size = next(m for m in seen if m[0] != 1 or m[3] != 1)
            found.append([(x, y, size[0], size[3])])
        return found

    def test_sign_click_to_place(self):
        self.go("sign")
        self.add(self.wide_pdf())                   # pages 300x200 and 360x200
        button = self.page.locator(".panel:visible .actions .primary")
        self.assertTrue(button.is_disabled())
        self.draw_signature()
        self.assertTrue(button.is_disabled())       # signature is not enough: it needs a place
        self.assertIn("Click the page", self.page.locator(".panel:visible .actions").inner_text())
        self.click_page(0.5, 0.5)                   # page 1, middle
        self.assertFalse(button.is_disabled())
        out = self.stamps(self.run_tool())
        self.assertEqual([len(s) for s in out], [1, 0])
        x, y, w, h = out[0][0]
        self.assertAlmostEqual(x + w / 2, 150, delta=8)         # centred on the click (page is 300 wide)
        self.assertAlmostEqual(y + h / 2, 100, delta=8)         # and 200 tall
        self.assertAlmostEqual(w, 75, delta=3)                  # 25% of the page width by default

    def test_sign_move_resize_and_other_pages(self):
        self.go("sign")
        self.add(self.wide_pdf())
        self.draw_signature()
        self.click_page(0.3, 0.3)
        stamp = self.page.locator(".stamp")
        box = stamp.bounding_box()
        # move: drag from the middle of the picture to the bottom right
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        self.page.mouse.down()
        self.page.mouse.move(box["x"] + box["width"] / 2 + 80, box["y"] + box["height"] / 2 + 40, steps=6)
        self.page.mouse.up()
        moved = stamp.bounding_box()
        self.assertGreater(moved["x"], box["x"] + 40)
        self.assertGreater(moved["y"], box["y"] + 20)
        # resize: drag the corner
        handle = self.page.locator(".stamp-handle").bounding_box()
        self.page.mouse.move(handle["x"] + 8, handle["y"] + 8)
        self.page.mouse.down()
        self.page.mouse.move(handle["x"] + 8 + 30, handle["y"] + 8, steps=4)
        self.page.mouse.up()
        self.assertGreater(stamp.bounding_box()["width"], moved["width"] + 15)
        # it can never leave the page
        layer = self.page.locator(".stamp-layer").bounding_box()
        final = stamp.bounding_box()
        self.assertLessEqual(final["x"] + final["width"], layer["x"] + layer["width"] + 1)
        self.assertLessEqual(final["y"] + final["height"], layer["y"] + layer["height"] + 1)
        # the same spot on every page
        self.page.click("text=Same place on every page")
        out = self.stamps(self.run_tool())
        self.assertEqual([len(s) for s in out], [1, 1])
        self.assertAlmostEqual(out[0][0][0] / 300, out[1][0][0] / 360, delta=0.03)      # same fraction of the width
        # a stamp on page 2 only: remove page 1's
        self.page.click("#status-close")
        self.page.click(".stamp-remove")
        self.page.wait_for_selector(".stamp", state="detached")
        self.page.click('.preview button[title="Next page"]')
        out = self.stamps(self.run_tool())
        self.assertEqual([len(s) for s in out], [0, 1])

    def test_sign_in_large_view(self):
        self.go("sign")
        self.add(self.wide_pdf(count=1))
        self.page.click("text=Enlarge")
        small = self.page.locator(".preview-canvas").bounding_box()
        self.page.wait_for_selector(".preview.expanded")
        # no signature yet: it can be added from inside the large view
        self.page.click(".preview.expanded >> text=Add signature")
        canvas = self.page.locator("dialog[open] canvas").bounding_box()
        self.page.mouse.move(canvas["x"] + 40, canvas["y"] + 150)
        self.page.mouse.down()
        for step in range(1, 10):
            self.page.mouse.move(canvas["x"] + 40 + step * 30, canvas["y"] + 150 - (step % 3) * 40)
        self.page.mouse.up()
        self.page.click("text=Use signature")
        self.page.wait_for_selector(".stamp-layer:visible")
        self.page.wait_for_timeout(300)
        self.assertGreater(self.page.locator(".preview-canvas").bounding_box()["width"], 500)   # much bigger than before
        self.click_page(0.5, 0.5)
        self.page.keyboard.press("Escape")
        self.page.wait_for_selector(".preview.expanded", state="detached")
        self.assertFalse(self.page.locator(".panel:visible .actions .primary").is_disabled())   # the place was kept
        out = self.stamps(self.run_tool())
        self.assertEqual([len(s) for s in out], [1])

    def wait_until(self, check, seconds=10):
        for _ in range(int(seconds * 10)):
            if check():
                return
            self.page.wait_for_timeout(100)
        self.fail("timed out waiting for the page")

    def test_zoom_in_large_view(self):
        self.go("sign")
        self.add(self.wide_pdf(count=1))
        self.page.click("text=Enlarge")
        self.page.wait_for_selector(".preview.expanded")
        self.page.wait_for_selector(".preview-canvas:visible")
        self.page.wait_for_timeout(500)
        width = lambda: self.page.locator(".preview-canvas").bounding_box()["width"]
        level = self.page.locator(".zoom-level")
        fit = width()
        self.assertEqual(level.inner_text(), "100%")
        self.page.click('.preview button[title="Zoom in"]')
        self.page.click('.preview button[title="Zoom in"]')
        self.wait_until(lambda: level.inner_text() == "156%")
        self.page.wait_for_timeout(400)
        self.assertGreater(width(), fit * 1.4)
        # Ctrl + mouse wheel over the page zooms too
        wrap = self.page.locator(".preview .canvas-wrap").bounding_box()
        self.page.mouse.move(wrap["x"] + wrap["width"] / 2, wrap["y"] + wrap["height"] / 2)
        self.page.keyboard.down("Control")
        self.page.mouse.wheel(0, -200)
        self.page.keyboard.up("Control")
        self.wait_until(lambda: int(level.inner_text().rstrip("%")) > 156)
        # one click brings the whole page back
        level.click()
        self.wait_until(lambda: level.inner_text() == "100%")
        self.page.wait_for_timeout(400)
        self.assertAlmostEqual(width(), fit, delta=3)

    def test_sign_upload_picture(self):
        picture = Image.new("RGB", (400, 160), "white")
        from PIL import ImageDraw
        draw = ImageDraw.Draw(picture)
        draw.line([(20, 120), (120, 30), (200, 120), (300, 40), (380, 100)], fill=(10, 20, 120), width=9)
        picture.save(self.dir / "my-signature.jpg")
        (self.dir / "notes.txt").write_text("not a picture", encoding="utf-8")
        self.go("sign")
        self.add(self.wide_pdf(count=1))
        self.page.click("text=Add signature")
        self.page.click("text=Upload picture")
        chooser = 'dialog[open] input[aria-label="Signature picture"]'
        self.page.set_input_files(chooser, str(self.dir / "notes.txt"))
        self.page.wait_for_selector(".sig-problem:visible")
        self.assertTrue(self.page.locator("text=Use signature").is_disabled())
        self.page.set_input_files(chooser, str(self.dir / "my-signature.jpg"))
        self.page.wait_for_selector(".sig-upload-preview:visible")
        self.page.click("text=Use signature")
        self.page.wait_for_selector(".sig-preview:visible")
        self.click_page(0.5, 0.8)
        target = self.run_tool()
        page = PdfReader(str(target)).pages[0]
        xobjects = page["/Resources"]["/XObject"]
        image = next(iter(xobjects.values())).get_object()
        self.assertIn("/SMask", image)              # the white paper was made see-through
        mask = image["/SMask"].get_object()
        values = set(mask.get_data())
        self.assertIn(0, values)                    # some pixels fully transparent
        self.assertTrue(any(v > 200 for v in values))   # and the ink stays

    def test_sign_two_files_each_needs_a_place(self):
        self.go("sign")
        self.add(self.wide_pdf("one.pdf", 1), self.wide_pdf("two.pdf", 1))
        self.draw_signature()
        self.click_page(0.4, 0.4)
        button = self.page.locator(".panel:visible .actions .primary")
        self.assertTrue(button.is_disabled())
        self.assertIn("two.pdf", self.page.locator(".panel:visible .actions").inner_text())
        self.page.locator(".file", has_text="two.pdf").click()
        self.click_page(0.6, 0.6)
        self.assertFalse(button.is_disabled())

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
