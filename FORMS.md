# Desktop forms

This document describes the controls in Job Signal Watcher. For a guided walkthrough, see [HOWTO.md](HOWTO.md).

## Your search

| Control | Purpose |
|---|---|
| All job titles | Search without title inclusion or exclusion filters; disables the keyword field. |
| Job title keywords | Enter words or phrases separated by commas when searching specific titles. |
| Remote jobs only | Limit results to listings identified as remote. |
| United States only (strict) | Require an unambiguous U.S. location; listings with missing or mixed-country locations are excluded. |
| State | Choose a state or **All states**. Available when U.S.-only is selected and remote-only is cleared. |
| City and County | Optional dropdowns enabled after choosing a state. Choose **Any city** or **Any county** to leave that filter unrestricted. Changing states resets both. |
| Job sources | Select the boards to search. At least one source is required. |

City choices use the fixed July 2025 Census estimates and include qualifying places with populations **greater than 10,000**. County choices include county equivalents. City and county must match the same listed location; the app does not infer a county from a city, and many listings omit counties.

## Results and actions

- **Preview new jobs** saves the search and checks for unseen matches without sending alerts or marking jobs as seen.
- **Search and send alerts** saves the search, checks for new matches, writes a local report, attempts a Windows notification, and sends email if configured.
- **Save search** saves the current preferences locally.
- **Open selected job** opens the selected listing in a browser; double-clicking a result also opens it.
- **Show saved jobs** displays previous matches using the current U.S. and locality filters.
- **Email setup**, **Send test email**, and **Schedule daily** open or run the actions described below.

## Email setup

The Windows Gmail setup form accepts a **Gmail address** and a Google **app password**. Use **Create a Google app password** to open Google's setup page, then **Save Gmail settings**. Email is off by default in a new copy until settings are saved. Google account requirements and troubleshooting are covered in [HOWTO.md](HOWTO.md#4-set-up-gmail-alerts).

The password is stored as readable Windows user environment data; other processes running under the same Windows account may be able to read it. Do not put credentials in project files or share them. **Send test email** sends a sample listing, not actual matches.

## Daily schedule

On Windows, **Schedule daily** accepts a time in 24-hour `HH:MM` format, such as `07:00`. **Save daily schedule** saves the current search and creates the `JobSignalWatcherUI` scheduled task. The app asks before replacing an existing task of that name; it does not remove other watcher schedules.
