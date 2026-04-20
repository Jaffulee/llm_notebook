# docs_core/docs_store.py
from pathlib import Path
from typing import List

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"


def list_docs() -> List[str]:
    """Return a list of document filenames in the shared docs folder."""
    files: List[str] = []
    if DOCS_DIR.exists() and DOCS_DIR.is_dir():
        for entry in DOCS_DIR.iterdir():
            if entry.is_file():
                files.append(entry.name)
    return files


def read_doc(path: str) -> str:
    """Return the content of a document given its filename."""
    file_path = DOCS_DIR / path
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(f"No such file in docs directory: {path}")
    return file_path.read_text(encoding="utf-8")
