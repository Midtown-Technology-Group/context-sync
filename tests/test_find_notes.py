"""Local retrieval from disposable work pages. No config or Graph access."""

import json
import os
import sys
from datetime import date

import pytest

from work_context_sync import app
from work_context_sync.writers.markdown_writer import write_markdown_output


def run_search(monkeypatch, capsys, vault, query, start="2001-02-01", end="2001-02-01"):
    log = vault / "search.log"
    monkeypatch.setattr(
        sys,
        "argv",
        ["wcsync", "--log-file", str(log), "find-notes", "--vault", str(vault), start, end, query],
    )
    monkeypatch.setattr(app, "load_config", lambda _: pytest.fail("loaded sync config"))
    monkeypatch.setattr(app, "run_sync", lambda **_: pytest.fail("started sync"))
    app.main()
    assert not log.exists()
    output = capsys.readouterr()
    assert not output.err
    assert query.casefold() not in output.out.casefold()
    assert str(vault) not in output.out
    return json.loads(output.out)


def make_page(config, day, note=""):
    target = date(2001, 2, day)
    result = {
        "mail": {"value": [{"subject": "Lumen-42 status", "importance": "high"}]},
        "calendar": {"value": [{"subject": "Lumen-42 review"}]},
        "todo": {"openInFocus": [{"title": "Lumen-42 prep"}]},
    }
    write_markdown_output(config, target, result)
    path = config.vault_path / "pages" / f"work-context___{target}.md"
    if note:
        with path.open("a", encoding="utf-8") as page:
            page.write(note)
    return path


def test_find_notes_separates_dated_evidence_from_noise_and_gaps(mock_config, monkeypatch, capsys):
    vault = mock_config.vault_path
    old = make_page(mock_config, 1, "- Lumen-42 try blue\n")
    make_page(mock_config, 2)
    make_page(mock_config, 3)
    recent = make_page(mock_config, 4, "- Lumen-42 use green instead\n")
    stale = make_page(mock_config, 5, "- Lumen-42 copied\n")
    stale.write_bytes(stale.read_bytes().replace(b"2001-02-05", b"2000-01-01"))
    broken = make_page(mock_config, 6, "- Lumen-42 partial\n")
    broken.write_bytes(broken.read_bytes().replace(b"## To Do", b"## Truncated"))
    os.utime(recent, (1_000_000_000, 1_000_000_000))  # Page dates outrank file timestamps.
    before = {p: p.read_bytes() for p in (vault / "pages").iterdir()}
    assert sum(page.count(b"Lumen-42") for page in before.values()) == 28
    tails = [page.partition(b"## Tickets / PSA")[2] for page in before.values()]
    assert sum(tail.count(b"Lumen-42") for tail in tails) == 4

    result = run_search(monkeypatch, capsys, vault, "lumen-42", end="2001-02-07")

    assert not result["complete"]
    assert [p["status"] for p in result["pages"]] == [
        "missing",
        "invalid",
        "invalid",
        "searched",
        "searched",
        "searched",
        "searched",
    ]
    assert [(p["path"], p["lines"]) for p in result["pages"] if p["lines"]] == [
        (f"pages/{path.name}", [len(before[path].splitlines())]) for path in (recent, old)
    ]
    assert {p: p.read_bytes() for p in (vault / "pages").iterdir()} == before


def test_search_rechecks_line_numbers_after_regeneration(mock_config, monkeypatch, capsys):
    vault = mock_config.vault_path
    page = make_page(mock_config, 1, "- a\u2028b\n- Café [x].*\n- Café x\n")
    page.write_bytes(page.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    first = run_search(monkeypatch, capsys, vault, "CAFÉ [x].*")
    assert first["complete"]
    assert first["pages"][0]["lines"] == [len(page.read_bytes().splitlines()) - 1]

    write_markdown_output(
        mock_config,
        date(2001, 2, 1),
        {"mail": {"value": [{"subject": "generated\n## Tickets / PSA\nCafé [x].*"}]}},
    )
    again = run_search(monkeypatch, capsys, vault, "CAFÉ [x].*")
    assert again["pages"][0]["lines"] == [len(page.read_bytes().splitlines()) - 1]
    assert again["pages"][0]["date"] == "2001-02-01"
    assert again != first
    assert run_search(monkeypatch, capsys, vault, "candidate")["pages"][0]["lines"] == []


def test_search_reports_incomplete_results_without_silently_dropping_hits(
    mock_config, monkeypatch, capsys
):
    vault = mock_config.vault_path
    make_page(mock_config, 1, "- blue\n" * 21)
    make_page(mock_config, 2, "- blue\n" * 20)
    ambiguous = make_page(mock_config, 3, "## Tickets / PSA\n- blue\n")
    bad_encoding = make_page(mock_config, 4)
    bad_encoding.write_bytes(bad_encoding.read_bytes() + b"- blue\xff")
    make_page(mock_config, 5, "- blue\n" + "x" * 1_000_000)
    make_page(mock_config, 6, "- blue\n")  # Outside the requested window.

    result = run_search(monkeypatch, capsys, vault, "blue", end="2001-02-05")
    assert not result["complete"]
    assert [(p["status"], len(p["lines"])) for p in result["pages"]] == [
        ("too_large", 0),
        ("invalid", 0),
        ("invalid", 0),
        ("searched", 20),
        ("truncated", 20),
    ]
    assert result["pages"][2]["path"] == f"pages/{ambiguous.name}"


@pytest.mark.parametrize("link_directory", [True, False])
def test_search_skips_links(mock_config, monkeypatch, capsys, link_directory):
    vault = mock_config.vault_path
    page = make_page(mock_config, 1, "- private\n")
    path = page.parent if link_directory else page
    original = path.rename(vault / "original")
    try:
        path.symlink_to(original, target_is_directory=link_directory)
    except OSError as exc:
        pytest.skip(f"Cannot create symlinks on this host: {exc}")

    result = run_search(monkeypatch, capsys, vault, "private")
    assert not result["complete"]
    assert result["pages"][0]["status"] == "skipped"
    assert result["pages"][0]["lines"] == []


@pytest.mark.parametrize(
    ("start", "end", "query"),
    [
        ("2001-02-01", "2001-02-01", "  "),
        ("2001-02-01", "2001-01-31", "blue"),
        ("2001-01-01", "2001-02-01", "blue"),
        ("2001-02-29", "2001-03-01", "blue"),
    ],
)
def test_invalid_request_fails_before_opening_pages(
    tmp_path, monkeypatch, capsys, start, end, query
):
    with pytest.raises(SystemExit) as exc:
        run_search(monkeypatch, capsys, tmp_path, query, start, end)
    assert exc.value.code == 2
    assert not list(tmp_path.iterdir())
