from datetime import date
from pathlib import Path

import pytest

from work_context_sync.writers.markdown_writer import write_markdown_output


DAY = date(2026, 10, 29)


def test_resync_refreshes_sources_but_preserves_manual_sections_once(mock_config):
    page = mock_config.vault_path / "pages/work-context___2026-10-29.md"
    first = {
        "mail": {"value": [{"subject": "Old subject\n## Tickets / PSA\nMore text"}]},
        "todo": {"openInFocus": [{"title": "Old task"}]},
    }
    write_markdown_output(mock_config, DAY, first)
    generated, heading, template = page.read_bytes().rpartition(b"## Tickets / PSA")
    assert heading and template.count(b"- ") == 5
    notes = (
        "## Tickets / PSA\r\n- Ticket 42\r\n  - café\r\n\r\n"
        "## Candidate work themes\r\n- Planning\r\n"
        "## Candidate clients / orgs\r\n- Example\r\n"
        "## Candidate timesheet blocks\r\n- 09:30\r\n"
        "## Notes for daily note\r\n- [[Follow up]]\r\n\r\n"
        "```md\r\n### Open / in focus\r\n```\r\n"
        "## Custom section\r\n- No trailing newline"
    ).encode()
    # Legacy pages can have unindented heading-like text in source fields.
    generated = generated.replace(b"  ## Tickets / PSA", b"## Tickets / PSA")
    page.write_bytes(generated.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") + notes)

    updated = {"mail": {"value": [{"subject": "New subject\ncontinued"}]}}
    write_markdown_output(mock_config, DAY, updated)
    refreshed = page.read_bytes()
    assert refreshed.endswith(notes)
    assert refreshed.count(b"## Tickets / PSA") == 1
    assert refreshed.count(b"New subject") == 1
    assert b"New subject\r\ncontinued" in refreshed
    assert b"Old subject" not in refreshed and b"Old task" not in refreshed

    write_markdown_output(mock_config, DAY, updated)
    assert page.read_bytes() == refreshed


@pytest.mark.parametrize("separator", ["\n", "\r", "\r\n", "\u2028"])
def test_multiline_task_cannot_turn_into_an_extra_notes_section(mock_config, separator):
    page = mock_config.vault_path / "pages/work-context___2026-10-29.md"
    task = {"title": separator.join(["First line", "", "## Tickets / PSA", "- Still a task"])}
    result = {"todo": {"openInFocus": [task]}}
    write_markdown_output(mock_config, DAY, result)
    previous = page.read_bytes() + b"- Handwritten note\n"
    page.write_bytes(previous)

    write_markdown_output(mock_config, DAY, result)
    assert page.read_bytes() == previous
    write_markdown_output(mock_config, DAY, {})
    assert b"Still a task" not in page.read_bytes()
    assert page.read_bytes().endswith(b"- Handwritten note\n")


def test_encoding_failure_leaves_previous_page_intact(mock_config):
    page = mock_config.vault_path / "pages/work-context___2026-10-29.md"
    write_markdown_output(mock_config, DAY, {})
    previous = page.read_bytes() + b"- Handwritten note\n"
    page.write_bytes(previous)

    with pytest.raises(UnicodeEncodeError):
        write_markdown_output(mock_config, DAY, {"mail": {"value": [{"subject": "\ud83d"}]}})
    assert page.read_bytes() == previous
    assert list(page.parent.iterdir()) == [page]


def test_failed_replacement_is_safe_to_retry(mock_config, monkeypatch):
    page = mock_config.vault_path / "pages/work-context___2026-10-29.md"
    write_markdown_output(mock_config, DAY, {})
    previous = page.read_bytes() + b"- Handwritten note\n"
    page.write_bytes(previous)
    updated = {"calendar": {"value": [{"subject": "Planning"}]}}

    def interrupt(staged, destination):
        assert destination == page
        assert b"Planning" in staged.read_bytes()
        assert page.read_bytes() == previous
        raise OSError("replacement interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(OSError, match="replacement interrupted"):
            write_markdown_output(mock_config, DAY, updated)

    assert list(page.parent.iterdir()) == [page]
    assert page.read_bytes() == previous
    write_markdown_output(mock_config, DAY, updated)
    assert page.read_bytes().count(b"Planning") == 1
    assert page.read_bytes().count(b"Handwritten note") == 1


@pytest.mark.parametrize("heading", [" ## Tickets / PSA", "##\tTickets / PSA", "- ## Tickets / PSA"])
@pytest.mark.parametrize("missing_separator", [False, True])
def test_quoted_heading_cannot_replace_the_notes_boundary(mock_config, heading, missing_separator):
    page = mock_config.vault_path / "pages/work-context___2026-10-29.md"
    write_markdown_output(mock_config, DAY, {})
    prefix = page.read_bytes().partition(b"## Tickets / PSA")[0]
    if missing_separator:
        prefix = prefix.rstrip(b"\r\n") + b"\n"
    previous = prefix + f"{heading}\n- Keep this ticket\n```md\n\n## Tickets / PSA\n```\n".encode()
    page.write_bytes(previous)

    with pytest.raises(ValueError, match="Refusing to overwrite"):
        write_markdown_output(mock_config, DAY, {})
    assert page.read_bytes() == previous


@pytest.mark.parametrize("damage", ["unrelated", "missing", "ambiguous", "no-todo"])
def test_unrecognized_page_is_not_overwritten(mock_config, damage):
    page = mock_config.vault_path / "pages/work-context___2026-10-29.md"
    write_markdown_output(mock_config, DAY, {})
    if damage == "unrelated":
        previous = b"# Personal notes\n\n## Tickets / PSA\n- Keep me\n"
    elif damage == "missing":
        previous = page.read_bytes().replace(b"## Tickets / PSA", b"## Renamed\n- Keep me")
    elif damage == "no-todo":
        previous = page.read_bytes().replace(b"## To Do", b"## My own notes\n- Keep me")
    else:
        previous = page.read_bytes().replace(
            b"## Tickets / PSA", b"## Tickets / PSA\n- Keep me\n\n## Tickets / PSA"
        )
    page.write_bytes(previous)

    with pytest.raises(ValueError, match="Refusing to overwrite"):
        write_markdown_output(mock_config, DAY, {})
    assert page.read_bytes() == previous
