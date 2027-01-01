# Context Sync

## Find retained notes offline

Use a project name or ticket number to find earlier decisions in an authorized local LogSeq graph.

```sh
wcsync find-notes --vault /path/to/graph 2001-02-01 2001-02-07 "Lumen-42"
```

To keep a decision across syncs, record its reason and ticket number in the editable
section starting at `## Tickets / PSA` in `pages/work-context___YYYY-MM-DD.md`.
The command searches that section, skipping template rows and generated records.
Matching is literal, case-insensitive and confined to one line. No config, sign-in, sync,
log file or persistent index is needed. Choose a non-sensitive query because your shell
may keep command history.

JSON lists each requested date newest first, with a vault-relative `path`, `status` and
one-based matching `lines`. It omits note text. Check `complete` before interpreting an
empty result. Only `searched` means the entire editable section was searched. Missing,
unreadable, wrongly dated or unrecognized pages leave gaps. The command skips linked pages
and pages over 1,000,000 characters. Request up to 31 days inclusive. If a page has more
than 20 matches, the command returns the first 20 matching lines as numbers, marks the
page `truncated` and sets `complete` to false.

Recheck references after edits or regeneration. The date identifies the page. It cannot
establish whether a decision still applies or whether a sync covered every source.

## Windows MSI

Tagged releases build a per-machine Windows MSI that installs `work-context-sync.exe` under `Program Files` and adds that install directory to the system PATH. Installing or uninstalling the MSI requires an elevated prompt.
