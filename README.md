# iSayangPDF

Free Windows app to preview, convert, merge and split documents. Works offline: your files never leave your computer.

![iSayangPDF](docs/screenshot.png)

## Use it online (no download)

Open the website: **https://fahminazirul20.github.io/iSayangPDF/**

It runs entirely in your browser and your files are never uploaded. Tools: merge, split, remove / extract / rotate
pages, compress, images to PDF, PDF to images, PDF to PowerPoint, PDF to text, convert images, crop, page numbers,
watermark and sign. It can be installed like an app and works offline after the first visit.
For Word, PowerPoint and Excel to PDF, and PDF to Word, use the Windows app below.

## Download and run the Windows app

**[⬇ Download iSayangPDF.exe](https://github.com/fahminazirul20/iSayangPDF/releases/latest/download/iSayangPDF.exe)** (about 56 MB) · [all downloads and release notes](../../releases/latest)

1. Click the download link above.
2. Double-click **iSayangPDF.exe**. No installation needed. The first start can take a few seconds.

**If Windows shows "Windows protected your PC":** the app is not code-signed. Click **More info**, then **Run anyway**. Only do this for a copy downloaded from this page.

Prefer a faster start? Download the **zip** instead, choose **Extract All**, and run `iSayangPDF.exe` inside the extracted folder (keep the other files beside it).

## Requirements

- Windows 10 (version 1809 or later) or Windows 11, 64-bit
- Microsoft Word, PowerPoint and Excel for Office conversions and PDF to Word.
  Everything else works without Office.

## Features

| Tool | What it does |
|---|---|
| Convert to PDF | Word, PowerPoint, Excel, text and image files, one by one or combined |
| Adjust / Crop | Rotate and crop before converting or merging |
| Merge | Join PDF files and images in the order you choose |
| Split PDF | Every page, every N pages, or ranges such as `1-3, 5, 8-` |
| PDF to Images | PNG, JPG, WEBP or TIFF |
| PDF to Office | Word (editable text) or PowerPoint (each page as a picture) |

## Good to know

- Cropping a PDF or Office document only **hides** the cropped area; it can be recovered. Do not use it to remove sensitive information.
- PDF to Word works best with simple layouts. Scanned pages stay as pictures.

## Problems?

Use **About → Report a problem** in the app, or open an issue on this repository.
Do not attach private documents to a public issue.

## Build from source

Needs Python 3.12.

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt pyinstaller
    .venv\Scripts\python main.py

- Tests: `.venv\Scripts\python -m unittest discover tests -v`
- Folder build: `.\build.bat`
- Single file: `.\build.bat --onefile --distpath release`

To release a new version, edit `app/version.py`.

## The website

The website is the `web` folder: plain HTML and JavaScript with no build step.
To try it on your PC, run `python -m http.server -d web 8000` and open http://localhost:8000.
It is published by `.github/workflows/pages.yml` (repository Settings, Pages, Source: GitHub Actions).
Browser tests: `pip install playwright pypdf pillow pypdfium2`, then `python -m unittest tests.test_web -v`
(they use Microsoft Edge).

Libraries are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Developer

FNZ

## Licence

[MIT](LICENSE). Libraries used keep their own licences, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
