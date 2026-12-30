# Job Signal Watcher

A small scheduled watcher that polls public job boards and alerts you only when a **new** posting matches your filters. The Python watcher uses only the standard library.

For installation, see [INSTALL.md](reference/INSTALL.md). For step-by-step search, Gmail, and notification instructions, see [HOWTO.md](reference/HOWTO.md).
For desktop controls, see [FORMS.md](reference/FORMS.md); for project files and commands, see [REFEREENCE.md](reference/REFEREENCE.md).

## What it shows

- **Several sources, one shape:** Greenhouse, Lever, Ashby, Rippling, Workday and RSS/Atom are normalized into one record.
- **Repeat alerts reduced:** successfully recorded postings are remembered in `seen.json`.
- **Retry on email failure:** state is saved after notification processing, so an email failure can be retried.
- **Failure isolation:** one broken board does not stop the others; failures are logged and surfaced.
- **Tested** on Windows and Linux in CI.

## Open the desktop app

On Windows, install Python 3.10 or later from [python.org](https://www.python.org/downloads/windows/) and select **Add Python to PATH** during installation. Double-click **Start Job Watcher.bat**.

The app shows a short startup splash and uses its own window icon. Keep the `assets` folder alongside `app.py`.
On first launch, a welcome message points you to search and optional email setup. Saved settings are loaded when you reopen the app.

1. Select **All job titles** or enter keywords, then choose remote and U.S. filters and the sources to check. When U.S.-only is on and remote-only is off, choose a state to enable the optional city and county dropdowns.
2. Select **Preview new jobs** to see results without alerts or marking jobs as seen.
3. Select **Email setup** to configure Gmail and **Send test email** to verify it.
4. Select **Search and send alerts** to report and remember new matches. Select a result and choose **Open selected job** to visit it. **Show saved jobs** displays previous matches.
5. To run daily on Windows, choose **Schedule daily**. It creates a separate `JobSignalWatcherUI` task; an existing watcher task is not removed and could send duplicate alerts.

Searches can take several minutes. Search preferences are saved to `config.json` on this computer; your previous watcher checkout's settings and history are not copied. The first alerting search reports all current matches.

The Gmail setup saves an app password as readable Windows user environment data; other processes running as your user may be able to read it. Use a Google app password, not your main password. Email settings are shared with other programs using the same SMTP user environment variables. The app can read freshly saved user settings even when its launcher has an older environment.

## Command-line quick start

Requires Python 3.10+.

```powershell
Copy-Item config.example.json config.json   # then edit; config.json is git-ignored
python watcher.py --dry-run                  # preview, saves no state
python watcher.py                            # alert and remember
.\scripts\register_task.ps1 -At 7:00am       # optional: run daily on Windows
```

The first real run reports every current match; later runs report only new ones.

On Linux or macOS, schedule with cron: `0 7 * * * python3 /path/to/watcher.py`

## Configuration

| Key | Meaning |
|---|---|
| `title_pattern` | Case-insensitive regex a title must match |
| `exclude_title_pattern` | Optional regex that rejects a title |
| `all_titles` | When true, search all job titles and ignore title inclusion and exclusion patterns. Workday uses an unrestricted search |
| `email_enabled` | Set to `true` to allow email alerts; the example configuration defaults to `false`. Existing configurations without this key retain their previous behavior. |
| `remote_only` | Optional, default `false`. Keep only postings whose location or title says `remote`, `work from home` or `home office`, or that come from an `all_remote` board |
| `us_only` | Optional, default `false`. Require an unambiguous U.S. location. Also recheck listings immediately before email; board overrides cannot disable it |
| `us_state` | Optional two-letter U.S. state code. Applied only when `us_only` is true and `remote_only` is false; an empty value searches all states |
| `us_city`, `us_county` | Optional exact city and county names. Applied alongside the state under the same conditions; blank values do not filter |
| `location_pattern` | Optional regex for location; postings with no listed location pass it |
| `exclude_location_pattern` | Optional regex that rejects a location. In a `;`-separated list, each place is judged alone |
| `boards` | Sources to poll |

| Board `type` | Fields | Where to find them |
|---|---|---|
| `greenhouse` | `token` | `boards.greenhouse.io/<token>` |
| `lever` | `token` | `jobs.lever.co/<token>` |
| `ashby` | `token` | `jobs.ashbyhq.com/<token>` |
| `rippling` | `token` | `ats.rippling.com/<token>/jobs` |
| `workday` | `tenant`, `host`, `site`, `searches`, `max_pages` | `<tenant>.<host>.myworkdayjobs.com/<site>` |
| `rss` | `url` | Any RSS 2.0, RSS 1.0 or Atom feed |

Every board also needs a `name`. Boards can override title and location patterns, but global all-title, U.S., state, city, and county settings take precedence.

### RSS and Atom feeds

Title, link and ID are read from each item. Location comes from `location`, `region` or `locationRestriction` elements in any namespace, and company from `company` or `companyName`.

Remote-only job boards often give just a country, so mark them `"all_remote": true` and override `location_pattern` to choose the countries you accept (see `config.example.json`). Check each feed's terms and poll it sparingly.

## Alerts

Each batch of matches is appended to `matches.md`. On Windows you also get a desktop notification. For [LoudToast](https://github.com/dooblpls/LoudToast) notifications that can break through Do Not Disturb, install the module for the same Windows user that runs the watcher, using Windows PowerShell 5.1:

```powershell
Install-Module LoudToast -Scope CurrentUser
```

LoudToast's `Auto` breakthrough can temporarily turn off Windows Do Not Disturb for all apps and attempts to restore the previous user-selected mode afterward. An active automatic rule may remain off until it triggers again; a Focus session cannot be ended. LoudToast uses undocumented Windows 11 interfaces that may change. If the module is not installed, the watcher logs a warning and uses the original notification, which respects Do Not Disturb. Other notification failures are logged in `watcher.log`; the report and email are still attempted.

To add an **Open Gmail** button to LoudToast notifications, set `"gmail_account"` in the local, git-ignored `config.json` to your Gmail address. The browser must already be signed in to that account, or Google will ask you to sign in. The standard fallback notification does not have this button.

For email, set these environment variables (use an app password, never your main one):

`SMTP_HOST`, `SMTP_PORT` (default 587, STARTTLS), `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_TO` (defaults to `SMTP_USER`)

For a new configuration, also set `"email_enabled": true` in the local `config.json` when configuring SMTP manually. The Windows Gmail form does this when settings are saved. This prevents a fresh copy from sending mail using unrelated inherited SMTP settings.

## Distribution

To create a clean ZIP for another user, run:

```powershell
python scripts\build_distribution.py
```

The archive is created at `dist\Job-Signal-Watcher.zip` and will not overwrite an existing file. The builder includes only an explicit list of application files and neutral example settings, not local configuration, job history, logs, environment files, or Windows email settings. Extract the ZIP to a writable folder before running the launcher; each recipient sets up their own preferences and optional Gmail alerts. Python 3.10 or later must be installed separately.

Do not share an already configured app folder: it may contain personal data. After extracting and configuring the app, the recipient's own local folder and Windows user environment will contain their settings.

## Limitations

- Location filtering is text matching and does not confirm a role is open to a particular country.
- With `us_only`, mixed-country, worldwide, and missing locations are excluded. Remote-only searches require country-level labels. For non-remote searches, recognizable state locations are also accepted, but ambiguous codes such as `CA` and the name `Georgia` require an explicit U.S. country label. A selected state must appear in the location. Source data can still be inaccurate.
- The desktop city dropdown includes places with more than 10,000 residents in the [July 1, 2025 Census estimates](https://www.census.gov/data/datasets/time-series/demo/popest/2020s-total-cities-and-towns.html); this is a fixed snapshot of incorporated places and Urban Honolulu, not surrounding metro areas or most unincorporated communities. The offline county list comes from the [2025 Census Gazetteer](https://www.census.gov/geographies/reference-files/2025/geo/gazetter-file.html) and includes county equivalents.
- City and county filters must match the same listed location. County matching generally requires a labeled county or equivalent, such as `Travis County` or `Orleans Parish` (D.C. also matches `DC`). Many job boards omit counties, so enabling that filter may return few or no results; the app does not infer a county from a city.
- The new Sweetgreen, DoorDash, Airbnb, Duolingo, Gusto, and Instacart sources are individual employer job boards, not comprehensive job aggregators. They include roles in multiple fields but cannot cover every job.
- Pay is not filtered; most of these feeds do not provide it consistently.
- Workday results are limited to `max_pages` (20 postings each) per search term.
- The Rippling and Workday endpoints are the ones their public career pages use and may change without notice.

## Offline location data

The dropdown lists are bundled in `data\us_locations.json`; they do not update automatically. To rebuild the 2025 snapshot, download the Census Bureau's [national city estimates CSV](https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/cities/totals/sub-est2025.csv) and [national county gazetteer ZIP](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_counties_national.zip), then run:

```powershell
python scripts\build_location_data.py C:\path\sub-est2025.csv C:\path\2025_Gaz_counties_national.zip
```

## Tests

```powershell
python -m unittest discover -s tests -t .
```
