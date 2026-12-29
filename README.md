# Job Signal Watcher

A small scheduled watcher that polls public job boards and alerts you only when a **new** posting matches your filters. The Python watcher uses only the standard library.

## What it shows

- **Several sources, one shape:** Greenhouse, Lever, Ashby, Rippling, Workday and RSS/Atom are normalized into one record.
- **No duplicate alerts:** postings already reported are remembered in `seen.json`.
- **No silently lost alerts:** state is saved only after notification succeeds.
- **Failure isolation:** one broken board does not stop the others; failures are logged and surfaced.
- **Tested** on Windows and Linux in CI.

## Open the desktop app

On Windows, install Python 3.10 or later from [python.org](https://www.python.org/downloads/windows/) and select **Add Python to PATH** during installation. Double-click **Start Job Watcher.bat**.

1. Choose job title keywords, remote and U.S. filters, and the sources to check.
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
.\register_task.ps1 -At 7:00am               # optional: run daily on Windows
```

The first real run reports every current match; later runs report only new ones.

On Linux or macOS, schedule with cron: `0 7 * * * python3 /path/to/watcher.py`

## Configuration

| Key | Meaning |
|---|---|
| `title_pattern` | Case-insensitive regex a title must match |
| `exclude_title_pattern` | Optional regex that rejects a title |
| `remote_only` | Optional, default `false`. Keep only postings whose location or title says `remote`, `work from home` or `home office`, or that come from an `all_remote` board |
| `us_only` | Optional, default `false`. Require explicit, unambiguous U.S.-only country-level location labels. Also recheck listings immediately before email; board overrides cannot disable it |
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

Every board also needs a `name`. A board can override any filter above for its own postings.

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

## Limitations

- Location filtering is text matching and does not confirm a role is open to a particular country.
- With `us_only`, mixed-country, worldwide, missing, city- and state-level locations are excluded, even when a role might be open to U.S. applicants. Source data can still be inaccurate.
- Pay is not filtered; most of these feeds do not provide it consistently.
- Workday results are limited to `max_pages` (20 postings each) per search term.
- The Rippling and Workday endpoints are the ones their public career pages use and may change without notice.

## Tests

```powershell
python -m unittest discover -s tests -t .
```
