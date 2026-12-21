"""File type detection and safe output naming."""
from pathlib import Path

WORD_EXT = {".doc", ".docx", ".rtf", ".odt", ".txt"}
SLIDE_EXT = {".ppt", ".pptx", ".odp"}
SHEET_EXT = {".xls", ".xlsx", ".csv", ".ods"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
PDF_EXT = {".pdf"}
OFFICE_EXT = WORD_EXT | SLIDE_EXT | SHEET_EXT


def kind_of(path) -> str:
    ext = Path(path).suffix.lower()
    for kind, group in (("word", WORD_EXT), ("slides", SLIDE_EXT), ("sheet", SHEET_EXT),
                        ("image", IMAGE_EXT), ("pdf", PDF_EXT)):
        if ext in group:
            return kind
    return "other"


def unique_path(path) -> Path:
    """Return path, or "name (2).ext" etc. so that nothing is ever overwritten."""
    path = Path(path)
    candidate, n = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def unique_dir(path) -> Path:
    """Create and return a new folder, never reusing an existing one."""
    path = Path(path)
    candidate, n = path, 2
    while True:
        try:
            candidate.mkdir(parents=True)
            return candidate
        except FileExistsError:
            candidate = path.with_name(f"{path.name} ({n})")
            n += 1


def output_path(source, suffix: str, out_dir=None) -> Path:
    source = Path(source)
    folder = Path(out_dir) if out_dir else source.parent
    folder.mkdir(parents=True, exist_ok=True)
    return unique_path(folder / (source.stem + suffix))
