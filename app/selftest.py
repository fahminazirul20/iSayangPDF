"""`iSayangPDF.exe --selftest result.txt` checks that a built app can really convert."""
import tempfile
import traceback
from pathlib import Path


def run(result_file) -> int:
    from PIL import Image

    from .core import pdfops
    from .core.office import Office

    lines, failed = [], False
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        picture, text = folder / "picture.png", folder / "note.txt"
        Image.new("RGB", (300, 200), "red").save(picture)
        text.write_text("Self test")

        def office(method, source, target):
            with Office() as apps:
                getattr(apps, method)(source, folder / target)

        steps = [
            ("image to PDF", lambda: pdfops.image_to_pdf(picture, folder / "a.pdf")),
            ("merge", lambda: pdfops.merge([folder / "a.pdf", picture], folder / "m.pdf")),
            ("split", lambda: pdfops.split(folder / "m.pdf")),
            ("PDF to images", lambda: pdfops.to_images(folder / "m.pdf")),
            ("PDF to PowerPoint", lambda: pdfops.to_pptx(folder / "m.pdf", folder / "m.pptx")),
            ("Office to PDF", lambda: office("to_pdf", text, "note.pdf")),
            ("PDF to Word", lambda: office("pdf_to_docx", folder / "note.pdf", "back.docx")),
        ]
        for name, step in steps:
            try:
                step()
                lines.append(f"OK    {name}")
            except Exception:
                failed = True
                lines.append(f"FAIL  {name}\n{traceback.format_exc()}")
    Path(result_file).write_text("\n".join(lines), encoding="utf-8")
    return int(failed)
