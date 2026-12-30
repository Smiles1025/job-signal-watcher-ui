# Install Job Signal Watcher on Windows

## What you need

- Windows and an internet connection to check job boards.
- Python 3.10 or later, installed separately. No additional Python packages are needed.
- A writable folder for the app and your saved settings.

## Install and start

1. If Python 3.10 or later is not installed, download it from [python.org](https://www.python.org/downloads/windows/) and install it. Enable **Add Python to PATH** if the installer offers that option.
2. In File Explorer, right-click the Job Signal Watcher ZIP and select **Extract All**. Choose a writable location, such as a folder in Documents, and select **Extract**.
3. Open the extracted **Job Signal Watcher** folder. Keep its files and folders together; do not run the app from inside the ZIP.
4. Double-click **Start Job Watcher.bat**. A splash screen and then the app should appear.
5. Choose your job titles, locations, and sources, then select **Save search**. Your settings will be loaded the next time you open the app.
6. To receive email alerts, select **Email setup** and enter your own Gmail address and Google app password. This is optional; email is off in a fresh copy. Use **Send test email** to check your setup.

For detailed search, Gmail, notification, and scheduling steps, see [HOWTO.md](HOWTO.md).

## Privacy and troubleshooting

- Your search settings and history are saved in the extracted folder. Gmail setup stores the app password as readable Windows user environment data; other processes running under your account may be able to read it. Use a Google app password, not your main password.
- If the launcher says the app could not start, open a new Command Prompt and run `python --version`. Install or repair Python and make sure the `python` command is available on PATH, then try the launcher again.
- If results are missing, loosen the location filters or check the selected sources. See [HOWTO.md](HOWTO.md#troubleshooting) for more help.
- Do not share your configured folder: it may contain your settings and job history. Share a fresh distribution ZIP instead.
