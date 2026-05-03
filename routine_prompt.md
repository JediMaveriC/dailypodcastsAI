# Daily Podcast Routine

You are running the daily podcast creator. Compute today's date yourself.

## Environment Setup

First, install required packages:
```
pip install notebooklm-py python-dotenv yt-dlp pyyaml --quiet
```

Set up NotebookLM authentication by writing the auth JSON to a temp file and exporting the path:
```
Write the NOTEBOOKLM_AUTH contents (provided below) to /tmp/notebooklm_auth.json
Then: export NOTEBOOKLM_AUTH_JSON=/tmp/notebooklm_auth.json
```

**NOTEBOOKLM_AUTH contents:**
```
PASTE_AUTH_JSON_HERE
```

## Steps

1. Read `channels.yaml` from the repo root.
   Extract: `channels` (list of objects with `name` and `url` keys), `topics` (list), `max_sources` (int), `days_back` (int).

2. If today is Monday and `days_back` is 1, use `days_back=3` to cover the weekend.

3. For each channel in `channels`, run via Bash (use the `.url` field):
   ```
   python3 -m yt_dlp --flat-playlist --playlist-end 10 --dump-json --no-warnings --quiet "<channel.url>/videos"
   ```
   Each output line is a JSON object. Key fields: `id`, `title`, `upload_date` (YYYYMMDD format),
   `url`, `duration` (seconds, may be null), `view_count` (may be null).

   If yt-dlp exits non-zero or times out for a channel, log a warning and continue to the next channel.

4. Combine results from all channels. Deduplicate by `id`.
   Drop any video where `upload_date < (today - days_back days)` in YYYYMMDD comparison.

5. If 0 videos remain after filtering: log "No new videos today — skipping." and stop.
   Do NOT create an empty notebook.

6. Pick up to `max_sources` videos. Selection criteria (apply in order):
   - Skip videos with `duration < 90` seconds (Shorts).
   - Prefer videos whose titles relate to `topics`.
   - Among those, prefer longer/more substantive content over clickbait.
   - Use your own judgment — you are the filter.

7. Run the following command from the repo root, substituting today's date in YYYY-MM-DD format
   and the comma-separated list of selected video URLs:
   ```
   NOTEBOOKLM_AUTH_JSON=/tmp/notebooklm_auth.json python3 notebooklm_push.py \
     --urls "<url1>,<url2>,..." \
     --title "Daily Podcast YYYY-MM-DD" \
     --cleanup-prefix "Daily Podcast " \
     --cleanup-days 30
   ```

8. Check the exit code:
   - **0**: Log "Done — notebook 'Daily Podcast YYYY-MM-DD' is ready in the NotebookLM app."
   - **2** (generation failed) or **3** (rate limited): Log the error from stderr.
   - **1** (auth error): Log "NotebookLM auth expired — cookies need to be refreshed in the routine prompt."

## Constraints

- Do not call any external LLM API. You are the LLM — use your own reasoning for step 6.
- Do not modify channels.yaml.
- The working directory is the cloned repo root.
