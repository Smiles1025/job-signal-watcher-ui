# Job Signal Watcher: How to use it

## 1. Start the app

For complete ZIP installation instructions, see [INSTALL.md](INSTALL.md).

1. Install Python 3.10 or later from [python.org](https://www.python.org/downloads/windows/). During installation, select **Add Python to PATH**.
2. Open the Job Signal Watcher project folder in Windows File Explorer.
3. Double-click **Start Job Watcher.bat**. Keep the app open while a search is running.

The app and its job watcher use Python's standard library; no separate Python packages are needed.
If you received a ZIP, extract it to a writable folder first. On first launch, the welcome message explains how to save your own search and optionally set up email. Your saved settings are loaded when you reopen the app.

## 2. Choose a search

1. Select **All job titles** to search without title restrictions. To search specific titles instead, clear it and enter words or phrases separated by commas.
2. Select **Remote jobs only** if you only want remote jobs.
3. Select **United States only (strict)** to exclude listings without an unambiguous U.S. location. The same U.S. check is applied again before email is sent.
4. For a state, city, or county search, keep **United States only (strict)** selected and clear **Remote jobs only**. Choose a state to enable the city and county dropdowns. Select **Any city** or **Any county** to leave that filter unrestricted, or choose **All states** to search without either filter.
5. Select at least one source under **Job sources**. Choose **Save search** to save these preferences; previewing or starting a search also saves them.

The city list uses the Census Bureau's July 2025 population estimates and only includes places with more than 10,000 residents. It covers incorporated places and Urban Honolulu, not most unincorporated communities or metro areas. The county list includes county equivalents such as parishes. Changing states resets the city and county selections.

City and county names must match the same listed location. For example, choosing `Travis County` can match `Austin, Travis County, TX`, but not `Austin, TX`: the app does not infer a county from a city. Many sources omit county information. Strict location filtering can exclude suitable jobs, and a source's location can still be inaccurate. If an older saved city is no longer available, choose a listed city or **Any city** before searching.

## 3. Preview and receive matches

1. Choose **Preview new jobs**. Wait for the search to finish; it may take several minutes. A preview sends no alerts and does not mark jobs as seen.
2. Select a result and choose **Open selected job**, or double-click the result, to open its link in your browser.
3. When you are ready for alerts, choose **Search and send alerts**. New matches are saved locally, a Windows notification is attempted, and an email is sent if email is configured.
4. Choose **Show saved jobs** to view previous matches. The current U.S., state, city, and county filters apply to this view.

The first alerting search can report all current matches; later searches normally report only new ones. A preview also excludes jobs already marked as seen. Matches are appended to `matches.md`, and the app tracks reported job IDs in `seen.json`.

## 4. Set up Gmail alerts

1. Turn on **2-Step Verification** for your Google account.
2. In the app, choose **Email setup**, then **Create a Google app password**. Sign in if prompted and create an app password. Google may restrict app passwords for some accounts.
3. Enter your Gmail address and the app password in the app, then choose **Save Gmail settings**. Use the app password, not your normal Google password.
4. Choose **Send test email**. Check your inbox and spam folder for a message containing a test listing. The test does not send actual job matches.

The app stores the app password as readable Windows user environment data; other processes running under your Windows account may be able to read it. Never paste passwords into project files or share them. If you cannot use Gmail app passwords, see the SMTP settings in [README.md](../README.md).
Email is off by default in a new copy, even if the Windows account already has SMTP settings. Saving Gmail settings enables it for that copy.

## 5. Windows notifications

1. Open **Windows Settings > System > Notifications** and ensure notifications are enabled.
2. Run an alerting search that finds a new match while signed in. If the notification sender appears in the Windows app list, enable its notifications there.
3. To reduce interruptions from other programs, turn off notifications for those apps in the same settings page.

Windows notification delivery depends on your settings. Optional LoudToast setup, including its **Open Gmail** button and Do Not Disturb limitations, is described in [README.md](../README.md#alerts).

## 6. Schedule a daily search

1. Set and save the desired search and email settings.
2. Choose **Schedule daily**, enter a time in 24-hour format such as `07:00`, and choose **Save daily schedule**. Confirm replacement only if you intend to replace an existing `JobSignalWatcherUI` schedule.
3. The computer must be on at the scheduled time or become available later for a missed run to catch up. Windows notifications require you to be signed in.

The app does not remove other watcher schedules, which could send duplicate alerts. To change or disable the schedule later, open Windows **Task Scheduler** and find `JobSignalWatcherUI`.

## Troubleshooting

- **The app will not start:** Confirm Python 3.10 or later is installed and available on PATH, then try the launcher again.
- **Few or no jobs:** Check selected sources and filters. Try clearing city or county, choosing **All states**, or previewing again. Previously reported jobs do not appear in previews.
- **No email:** Confirm **Email alerts: configured** appears in the app, send a test email, and check spam. Verify your Gmail address and app password if the test fails.
- **A search reports errors:** One or more sources or an alert may have failed. Inspect `watcher.log` in the project folder for details.
- **No desktop notification:** Check Windows notification settings and that you are signed in; Do Not Disturb can suppress standard notifications.

Search preferences and history are stored locally in the project folder. Files such as `config.json`, `matches.md`, `seen.json`, and `watcher.log` may contain personal information and are excluded from Git; do not share them without reviewing their contents.
To share the app without your local settings or history, build a fresh ZIP using the [distribution instructions](../README.md#distribution), rather than sharing your configured folder.
