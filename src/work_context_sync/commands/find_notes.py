"""Find references in retained work notes without accessing Graph or building an index."""

from __future__ import annotations

import argparse
import json
import stat
from datetime import date, timedelta
from pathlib import Path

from ..writers.markdown_writer import iter_note_lines, work_page_path

MAX_DAYS = 31
MAX_PAGE_CHARS = 1_000_000
MAX_HITS_PER_PAGE = 20


def register_find_notes_command(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "find-notes",
        help="Find dated line references in local work notes (offline)",
        description="Search editable work notes and print JSON references without note text.",
    )
    parser.add_argument("--vault", required=True, type=Path, help="Local LogSeq graph root")
    parser.add_argument("start_date", type=date.fromisoformat, help="First day (YYYY-MM-DD)")
    parser.add_argument(
        "end_date", type=date.fromisoformat, help="Last day, inclusive (YYYY-MM-DD)"
    )
    parser.add_argument("query", help="Case-insensitive literal text")


def _search_page(path: Path, day: date, query: str) -> tuple[str, list[int]]:
    try:
        # The vault is resolved once. Skip redirected pages directories and non-files.
        if path.parent.resolve(strict=True) != path.parent or not stat.S_ISREG(
            path.lstat().st_mode
        ):
            return "skipped", []
        with path.open(encoding="utf-8") as page:
            text = page.read(MAX_PAGE_CHARS + 1)
        if len(text) > MAX_PAGE_CHARS:
            return "too_large", []

        lines: list[int] = []
        for number, line in iter_note_lines(path, day, text):
            if query in line.casefold():
                if len(lines) == MAX_HITS_PER_PAGE:
                    return "truncated", lines
                lines.append(number)
        return "searched", lines
    except FileNotFoundError:
        return "missing", []
    except (OSError, RuntimeError):
        return "unreadable", []
    except ValueError:
        # Invalid UTF-8 or a page whose date or editable boundary cannot be verified.
        return "invalid", []


def run_find_notes_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    days = (args.end_date - args.start_date).days + 1
    if not 1 <= days <= MAX_DAYS:
        parser.error(f"find-notes requires an inclusive range of 1 to {MAX_DAYS} days")
    if not args.query.strip():
        parser.error("find-notes requires a non-blank query")
    try:
        vault = args.vault.expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        parser.error("find-notes requires an accessible vault directory")
    if not vault.is_dir():
        parser.error("find-notes requires a vault directory")

    query = args.query.casefold()
    pages = []
    for offset in range(days):
        day = args.end_date - timedelta(days=offset)
        path = work_page_path(vault, day)
        status, lines = _search_page(path, day, query)
        pages.append(
            {
                "date": day.isoformat(),
                "path": path.relative_to(vault).as_posix(),
                "status": status,
                "lines": lines,
            }
        )
    complete = all(page["status"] == "searched" for page in pages)
    print(json.dumps({"complete": complete, "pages": pages}))
