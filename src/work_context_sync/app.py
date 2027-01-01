from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import date, datetime, timedelta

from .commands.find_notes import register_find_notes_command, run_find_notes_command
from .config import load_config
from .pipeline import run_sync
from .utils.logging_config import setup_logging

# Async support is available but optional
try:
    from .async_pipeline import run_async_sync
    ASYNC_AVAILABLE = True
except ImportError:
    ASYNC_AVAILABLE = False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync work context into the vault")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable DEBUG logging")
    parser.add_argument("--quiet", "-q", action="store_true", help="Enable WARNING-only logging")
    parser.add_argument("--log-file", help="Write logs to file path")
    
    subparsers = parser.add_subparsers(dest="command", required=True)
    register_find_notes_command(subparsers)

    sync_parser = subparsers.add_parser("sync", help="Sync a single day of work context")
    sync_parser.add_argument("target_date", nargs="?", default="today", help="Date in YYYY-MM-DD format or 'today'")
    sync_parser.add_argument("--config", default="config.json", help="Path to config file")
    sync_parser.add_argument("--sources", nargs="*", choices=["calendar", "mail", "todo", "teams_meetings", "teams_chats"], help="Optional subset of sources")
    sync_parser.add_argument("--async", dest="use_async", action="store_true", help="Use async mode for concurrent fetching (faster)")

    range_parser = subparsers.add_parser("sync-range", help="Sync a date range of work context")
    range_parser.add_argument("start_date", help="Start date in YYYY-MM-DD format")
    range_parser.add_argument("end_date", help="End date in YYYY-MM-DD format")
    range_parser.add_argument("--config", default="config.json", help="Path to config file")
    range_parser.add_argument("--sources", nargs="*", choices=["calendar", "mail", "todo", "teams_meetings", "teams_chats"], help="Optional subset of sources")

    # TimeBlock command
    from .commands.timeblock import register_timeblock_command
    register_timeblock_command(subparsers)

    return parser


def parse_target_date(value: str) -> date:
    if value == "today":
        return date.today()
    return datetime.strptime(value, "%Y-%m-%d").date()


def iter_date_range(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "find-notes":
        run_find_notes_command(args, parser)
        return
    
    # Determine log level from flags
    log_level = logging.INFO
    if args.verbose:
        log_level = logging.DEBUG
    elif args.quiet:
        log_level = logging.WARNING
    
    # Setup logging
    log_file = None
    if args.log_file:
        from pathlib import Path
        log_file = Path(args.log_file)
    
    setup_logging(level=log_level, log_file=log_file)
    
    config = load_config(args.config)

    if args.command == "sync":
        target = parse_target_date(args.target_date)
        
        # Use async mode if requested and available
        if getattr(args, 'use_async', False) and ASYNC_AVAILABLE:
            logging.getLogger("work_context_sync").info("Using async mode for concurrent fetching")
            asyncio.run(run_async_sync(config=config, target_date=target, selected_sources=args.sources))
        else:
            run_sync(config=config, target_date=target, selected_sources=args.sources)
        return

    if args.command == "sync-range":
        start = parse_target_date(args.start_date)
        end = parse_target_date(args.end_date)
        if end < start:
            raise ValueError("end_date must be on or after start_date")
        for target in iter_date_range(start, end):
            run_sync(config=config, target_date=target, selected_sources=args.sources)
        return

    if args.command == "timeblock":
        from .commands.timeblock import run_timeblock_command
        exit_code = run_timeblock_command(args)
        import sys
        sys.exit(exit_code)


if __name__ == "__main__":
    main()
