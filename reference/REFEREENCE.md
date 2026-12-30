# Job Signal Watcher reference

For setup and everyday use, see [HOWTO.md](HOWTO.md). For desktop controls, see [FORMS.md](FORMS.md). The full configuration and location-filter limitations are in [README.md](../README.md).

## Project files

| Path | Purpose |
|---|---|
| `app.py` | Tkinter desktop interface, search preferences, email setup, scheduling, and splash screen. |
| `watcher.py` | Fetches, filters, and reports jobs; tracks seen listings and sends alerts. |
| `config.example.json` | Public example settings and job sources. |
| `us_states.py` | U.S. state names and codes used by location filters. |
| `data\us_locations.json` | Bundled offline city and county choices. |
| `scripts\build_location_data.py` | Rebuilds the location data from Census source files. |
| `scripts\build_distribution.py` | Builds a clean ZIP from an explicit list of application files. |
| `assets\` | Application icons. |
| `scripts\generate-icons.ps1` | Generates the application icons. |
| `scripts\register_task.ps1` | Registers a Windows scheduled task. |
| `reference\` | Installation, user, forms, and project reference guides. |
| `tests\` | Automated desktop and watcher tests. |

## Commands

Run these from the project folder:

```powershell
python app.py
python watcher.py --dry-run
python watcher.py
python -m unittest discover -s tests -t .
python scripts\build_distribution.py
```

The preview command contacts configured boards, reads seen IDs, and writes `watcher.log`; it does not send alerts or mark jobs as seen. A normal watcher run can send alerts and update local history. Use `python watcher.py --config C:\path\settings.json` to select a configuration file; history and logs still use the project folder.

The desktop app can also be started with **Start Job Watcher.bat**. Scheduling, Census data regeneration, source-specific fields, and optional notification setup are documented in [README.md](../README.md).

## Configuration and data

- `config.json` stores local preferences; if it is absent, the watcher uses `config.example.json`.
- `matches.md` stores reported matches, `seen.json` stores seen listing IDs, and `watcher.log` records run information.
- These local files are Git-ignored and may contain personal information. Review them before sharing; do not commit them.
- Email uses `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, and `ALERT_TO` environment settings. Email is disabled by default in a new copy; the Gmail form enables it and saves these as readable Windows user environment data. Never include real credentials in documentation or project files.

## Sources and filtering

The watcher supports Greenhouse, Lever, Ashby, Rippling, Workday, and RSS/Atom sources. The U.S. filter is reapplied before email; state, city, and county filters apply when U.S.-only is selected and remote-only is off. Location matching relies on source text and does not guarantee job eligibility. See [README.md](../README.md#limitations) for the full limitations and data sources.
