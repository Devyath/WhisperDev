"""Tools the model can call. Docstrings + type hints become the tool schema,
so keep them short and accurate. Every function returns a plain string."""
import json
import shutil
import time
from pathlib import Path

import ollama

import config

# ---------- safety helpers ----------

def _safe(path: str) -> Path:
    """Resolve a path and make sure it is inside an allowed root."""
    p = Path(path).expanduser().resolve()
    for root in config.ALLOWED_ROOTS:
        if p == root.resolve() or root.resolve() in p.parents:
            return p
    raise PermissionError(f"{p} is outside allowed folders: "
                          f"{[str(r) for r in config.ALLOWED_ROOTS]}")


# Tools that change things on disk; the CLI asks the user before running these.
NEEDS_CONFIRM = {"sort_folder", "undo_last_sort"}

CATEGORIES = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".heic"},
    "PDFs": {".pdf"},
    "Documents": {".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Video": {".mp4", ".mkv", ".mov", ".avi", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
    "Installers": {".exe", ".msi", ".msix"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".ipynb", ".java", ".c", ".cpp"},
}
_PENDING: dict = {"folder": None, "moves": []}
_UNDO_LOG = config.DATA_DIR / "undo.json"


def _category(p: Path) -> str:
    ext = p.suffix.lower()
    for name, exts in CATEGORIES.items():
        if ext in exts:
            return name
    return "Other"


def _unique(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 1
    while True:
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


# ---------- file tools ----------

def list_folder(folder: str) -> str:
    """List files and subfolders directly inside a folder (names and sizes).

    Args:
        folder: Path of the folder, e.g. C:/Users/me/Downloads
    """
    d = _safe(folder)
    if not d.is_dir():
        return f"Not a folder: {d}"
    rows = []
    for p in sorted(d.iterdir())[:200]:
        rows.append(f"{'[DIR] ' if p.is_dir() else ''}{p.name}"
                    + ("" if p.is_dir() else f"  ({p.stat().st_size // 1024} KB)"))
    return "\n".join(rows) or "(empty)"


def find_files(folder: str, pattern: str) -> str:
    """Find files by name pattern (recursive, max 100 results).

    Args:
        folder: Folder to search in.
        pattern: Glob pattern such as *.pdf or *invoice*
    """
    d = _safe(folder)
    hits = [str(p) for p in d.rglob(pattern) if p.is_file()][:100]
    return "\n".join(hits) or "No matches."


def plan_sort_folder(folder: str, mode: str = "type") -> str:
    """Create a DRY-RUN plan to sort loose files in a folder. Moves nothing yet.

    Args:
        folder: Folder to organise (only top-level files are considered).
        mode: 'type' to group by file type, or 'date' to group by year-month.
    """
    d = _safe(folder)
    if not d.is_dir():
        return f"Not a folder: {d}"
    moves = []
    for p in d.iterdir():
        if not p.is_file():
            continue
        if mode == "date":
            sub = time.strftime("%Y-%m", time.localtime(p.stat().st_mtime))
        else:
            sub = _category(p)
        moves.append((str(p), str(d / sub / p.name)))
    _PENDING.update(folder=str(d), moves=moves)
    if not moves:
        return "No loose files to sort."
    counts: dict[str, int] = {}
    for _, dst in moves:
        key = Path(dst).parent.name
        counts[key] = counts.get(key, 0) + 1
    summary = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    return f"Plan ready for {d} ({len(moves)} files) -> {summary}. Nothing has been moved yet."


def sort_folder(folder: str, mode: str = "type") -> str:
    """Sort the loose files in a folder into subfolders. The user is shown a
    preview and must approve before anything moves; undo is available.

    Args:
        folder: Folder to organise, e.g. C:/Users/me/Downloads
        mode: 'type' to group by file type, or 'date' to group by year-month.
    """
    plan = plan_sort_folder(folder, mode)
    if not _PENDING["moves"]:
        return plan
    return apply_sort_plan()


def preview_for_confirm(name: str, args: dict) -> str:
    """Text shown to the user before a risky tool runs."""
    if name == "sort_folder":
        return plan_sort_folder(args.get("folder", ""), args.get("mode", "type"))
    return f"{name}({args})"


def apply_sort_plan() -> str:
    """(internal) Execute the pending sort plan."""
    moves = _PENDING["moves"]
    if not moves:
        return "No plan pending."
    done = []
    for src, dst in moves:
        s, d = Path(src), Path(dst)
        if not s.exists():
            continue
        d.parent.mkdir(exist_ok=True)
        final = _unique(d)
        shutil.move(str(s), str(final))
        done.append([str(final), str(s)])   # [now, original]
    _UNDO_LOG.write_text(json.dumps(done), encoding="utf-8")
    _PENDING.update(folder=None, moves=[])
    return f"Moved {len(done)} files. Undo is available with undo_last_sort."


def undo_last_sort() -> str:
    """Undo the most recent applied sort by moving files back."""
    if not _UNDO_LOG.exists():
        return "Nothing to undo."
    done = json.loads(_UNDO_LOG.read_text(encoding="utf-8"))
    n = 0
    for now, orig in done:
        if Path(now).exists() and not Path(orig).exists():
            shutil.move(now, orig)
            n += 1
    _UNDO_LOG.unlink()
    return f"Restored {n} files."


# ---------- PDF tools ----------

def _pdf_text(path: str, max_pages: int = 60) -> str:
    import pymupdf
    doc = pymupdf.open(_safe(path))
    return "\n".join(doc[i].get_text() for i in range(min(len(doc), max_pages)))


def _ask(prompt: str) -> str:
    r = ollama.chat(model=config.MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    think=config.THINK,
                    options={"num_ctx": config.NUM_CTX},
                    keep_alive=config.KEEP_ALIVE)
    return r["message"]["content"].strip()


def summarize_pdf(path: str) -> str:
    """Read a PDF and return a short summary (first 60 pages).

    Args:
        path: Full path to the PDF file.
    """
    text = _pdf_text(path)
    if len(text.strip()) < 50:
        return "No extractable text (probably a scanned PDF; OCR not set up yet)."
    chunk, size = [], 6000
    parts = [text[i:i + size] for i in range(0, len(text), size)]
    for part in parts:
        chunk.append(_ask(f"Summarise this excerpt in 3-5 bullet points:\n\n{part}"))
    if len(chunk) == 1:
        return chunk[0]
    return _ask("Combine these partial summaries into one clear summary "
                "(max 10 bullets):\n\n" + "\n\n".join(chunk))


def read_text_file(path: str) -> str:
    """Read a plain text/markdown/csv file (first 8000 characters).

    Args:
        path: Full path to the file.
    """
    return _safe(path).read_text(encoding="utf-8", errors="replace")[:8000]


TOOLS = [list_folder, find_files, sort_folder,
         undo_last_sort, summarize_pdf, read_text_file]
REGISTRY = {f.__name__: f for f in TOOLS}
