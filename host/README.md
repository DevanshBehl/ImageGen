# VEYRA host

Runs on the Mac. Stores conversations, images and the job queue, and drives the inference engine.

```sh
cp .env.example .env      # set the ComfyUI paths
(cd ../web && pnpm install && pnpm build)
uv run veyra serve        # keep this running; http://127.0.0.1:8471, this Mac only
uv run veyra open         # opens the app, already paired
uv run veyra pair         # one-time code for another browser
uv run pytest -n 6        # uses a fake engine; no models are loaded
```

Do not run it while the ComfyUI app is generating: 24 GB is not enough for both.

- Data: `~/Library/Application Support/VEYRA` (readable only by your user account).
- Each job names the exact image version it edits. Results are new versions; nothing is overwritten.
- Jobs run one at a time. After a restart, queued jobs continue and a running job is marked
  `interrupted`; it runs again only through Retry.
- If memory is low the queue waits. If the engine cannot start the queue pauses.
- All routes need a paired device except `/api/pair`. Revoking a device also closes its live connection.
- Profiles are in `veyra/profiles.py`; measurements are in `../inference/BENCHMARK.md`.
- To change the schema, edit `veyra/db.py` and add a migration in `veyra/migrations/versions`.
- Masks: white may change, black is kept. Pixels outside the mask are copied back from the source.
- Real-model check: `uv run python scripts/validate_real.py --help`.
- App tests: `cd ../web && pnpm build && pnpm e2e` (needs Google Chrome; uses the fake engine).
