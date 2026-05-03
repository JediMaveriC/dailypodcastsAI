#!/usr/bin/env python3
"""
NotebookLM driver for the daily podcast routine.

Creates a notebook, adds YouTube sources, triggers Audio Overview generation.
The notebook is kept in NotebookLM for the user to listen to in the app.
Old notebooks (matching the cleanup prefix) older than --cleanup-days are deleted first.

Exit codes:
  0  success (notebook created, audio ready or in-flight)
  1  auth / config error
  2  audio generation failed
  3  rate limited (transient — retry tomorrow)
"""
import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Push YouTube URLs to a new NotebookLM notebook and generate Audio Overview.")
    p.add_argument("--urls", help="Comma-separated YouTube URLs to add as sources")
    p.add_argument("--title", help="Notebook title (e.g. 'Daily Podcast 2026-05-03')")
    p.add_argument("--dry-run", action="store_true", help="Print what would happen without making any API calls")
    p.add_argument("--no-wait", action="store_true", help="Trigger audio generation and exit immediately without polling")
    p.add_argument("--cleanup-only", action="store_true", help="Only run cleanup, do not create a new notebook")
    p.add_argument("--cleanup-prefix", default="Daily Podcast ", help="Delete notebooks whose titles start with this prefix (default: 'Daily Podcast ')")
    p.add_argument("--cleanup-days", type=int, default=30, help="Delete notebooks older than this many days (default: 30)")
    args = p.parse_args()

    if not args.cleanup_only and not args.dry_run:
        if not args.urls:
            p.error("--urls is required unless --cleanup-only or --dry-run is set")
        if not args.title:
            p.error("--title is required unless --cleanup-only or --dry-run is set")

    return args


async def cleanup_old_notebooks(client, prefix: str, days: int) -> int:
    """Delete notebooks matching prefix that are older than days. Returns count deleted."""
    if not prefix:
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    deleted = 0

    notebooks = await client.notebooks.list()
    for nb in notebooks:
        if not nb.title.startswith(prefix):
            continue
        if nb.created_at >= cutoff:
            continue
        try:
            await client.notebooks.delete(nb.id)
            print(f"CLEANUP: deleted '{nb.title}' (created {nb.created_at.date()})")
            deleted += 1
        except Exception as e:
            print(f"WARN: could not delete '{nb.title}': {e}", file=sys.stderr)

    return deleted


async def run(args: argparse.Namespace) -> None:
    load_dotenv()

    auth_json_raw = os.environ.get("NOTEBOOKLM_AUTH_JSON", "~/.notebooklm/storage_state.json")
    auth_json = os.path.expanduser(auth_json_raw)

    if args.dry_run:
        urls = [u.strip() for u in (args.urls or "").split(",") if u.strip()]
        print(f"[DRY RUN] Cleanup: prefix='{args.cleanup_prefix}' older than {args.cleanup_days}d")
        if not args.cleanup_only:
            print(f"[DRY RUN] Would create notebook '{args.title}' with {len(urls)} source(s):")
            for u in urls:
                print(f"  - {u}")
        return

    # Import here so missing package gives a clear error at runtime, not import time
    try:
        from notebooklm import NotebookLMClient, AudioFormat, AudioLength
        from notebooklm.exceptions import (
            AuthError,
            RateLimitError,
            SourceProcessingError,
            SourceTimeoutError,
        )
    except ImportError as e:
        print(f"ERROR: notebooklm-py not installed. Run: pip install notebooklm-py\n{e}", file=sys.stderr)
        sys.exit(1)

    try:
        async with await NotebookLMClient.from_storage(path=auth_json) as client:

            # Step 1: cleanup old notebooks
            if args.cleanup_prefix:
                n = await cleanup_old_notebooks(client, args.cleanup_prefix, args.cleanup_days)
                print(f"CLEANUP: {n} notebook(s) removed")

            if args.cleanup_only:
                return

            # Step 2: create notebook and add sources
            urls = [u.strip() for u in args.urls.split(",") if u.strip()]
            if not urls:
                print("ERROR: no valid URLs provided", file=sys.stderr)
                sys.exit(1)

            notebook = await client.notebooks.create(args.title)
            print(f"Notebook created: '{args.title}' (id={notebook.id})")

            added = 0
            for url in urls:
                try:
                    await client.sources.add_url(notebook.id, url, wait=True, wait_timeout=180.0)
                    print(f"  + source added: {url}")
                    added += 1
                except (SourceProcessingError, SourceTimeoutError) as e:
                    print(f"  WARN: skipping {url}: {e}", file=sys.stderr)

            if added == 0:
                print("ERROR: all sources failed to add", file=sys.stderr)
                sys.exit(2)

            # Step 3: trigger Audio Overview
            print("Generating Audio Overview...")
            gen = await client.artifacts.generate_audio(
                notebook.id,
                audio_format=AudioFormat.DEEP_DIVE,
                audio_length=AudioLength.DEFAULT,
            )

            if args.no_wait:
                print(f"OK: notebook_id={notebook.id} task_id={gen.task_id} (generation in flight — open NotebookLM app in a few minutes)")
                return

            # Step 4: poll until done
            print("Waiting for generation (up to 10 min)...")
            final = await client.artifacts.wait_for_completion(notebook.id, gen.task_id, timeout=600.0)

            if final.is_complete:
                print(f"OK: notebook_id={notebook.id} — Audio Overview ready. Open NotebookLM app to listen.")
                return

            if final.is_rate_limited:
                print(f"RATE_LIMITED: retry_after={final.retry_after}s — will retry tomorrow", file=sys.stderr)
                sys.exit(3)

            print(f"ERROR: generation failed: {final.error}", file=sys.stderr)
            sys.exit(2)

    except AuthError as e:
        print(f"AUTH ERROR: {e}\nRun `notebooklm login` to refresh cookies.", file=sys.stderr)
        sys.exit(1)
    except RateLimitError as e:
        print(f"RATE_LIMITED: {e}", file=sys.stderr)
        sys.exit(3)
    except Exception as e:
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    args = parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
