---
name: job-signal-watcher
description: Work on or troubleshoot the Job Signal Watcher desktop app, including job sources, location filters, email alerts, Windows notifications, and scheduling.
---

# Job Signal Watcher

Use this skill when modifying or helping someone use this repository's job-search application. Read `README.md` for configuration and limitations and `reference/HOWTO.md` for user-facing steps.

## Find the relevant code

- `app.py` implements the Tkinter interface, preferences, Gmail setup, scheduling, and startup splash. `Start Job Watcher.bat` launches it on Windows.
- `watcher.py` fetches and normalizes job sources, filters listings, tracks seen jobs, and sends alerts. `config.example.json` contains public example settings.
- `us_states.py`, `data/us_locations.json`, and `scripts/build_location_data.py` supply the offline U.S. location choices. `assets/` contains the window icons; `scripts/generate-icons.ps1` regenerates them.
- `tests/test_app.py` and `tests/test_watcher.py` cover the interface and watcher. Use their existing mocked network and email patterns.

## Preserve search behavior

1. Keep the global U.S. filter authoritative over board overrides and recheck applicable U.S. and locality filters before email. Location strings are not proof that a job is U.S.-eligible; retain the documented conservative handling.
2. With U.S.-only selected and remote-only off, show state choices and enable the city and county dropdowns only for a selected state. Changing state resets those selections. Do not silently discard unavailable legacy selections when loading saved settings.
3. Keep the offline city list aligned with the documented Census vintage and population cutoff. Rebuild and verify the derived data against the cited Census sources when changing either; do not require a network request just to open the app.
4. Require the selected city and county to match the same listed location. County matching normally requires an explicit county or county-equivalent label; do not infer a county from a city.
5. Preserve source failure isolation and the seen-job behavior. Alerting writes the report before email and records seen IDs after notification processing, so a failed email can cause a report entry to be repeated on retry.

## Handle alerts and personal data safely

- Never put actual email addresses, app passwords, private search preferences, or job history in public files, tests, logs, or tool output. `config.json`, `matches.md`, `seen.json`, and `watcher.log` are local and git-ignored; preserve them.
- Do not send real email, trigger desktop alerts, modify Windows notification settings, create scheduled tasks, or change the user's saved search merely to validate code. Use mocks and temporary directories. Do so only when explicitly requested.
- A `watcher.py --dry-run` contacts configured boards, reads the app's seen IDs, and writes `watcher.log`; it does not send alerts or mark jobs as seen. `--config` alone does not redirect those paths. For isolated tests, call `watcher.run` with a temporary directory, `dry_run=True`, and a mocked fetcher.
- Gmail app passwords are stored as readable Windows user environment data. Never print or copy them. LoudToast may affect Do Not Disturb; see `README.md` before changing notification behavior.

## Validate

Run `python -m unittest discover -s tests -t .` from the repository root. Add focused regression cases for changed filtering, persistence, alert handling, or UI state. Tkinter smoke tests may skip if a display is unavailable; report that limitation rather than claiming visual verification.
