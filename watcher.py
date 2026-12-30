"""Poll public job boards and alert only on new postings that match your filters."""
import argparse
import datetime
import functools
import json
import logging
import os
import re
import smtplib
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.message import EmailMessage
from pathlib import Path

from us_states import AMBIGUOUS_CODES, STATE_NAMES, STATES

ROOT = Path(__file__).resolve().parent
WORKDAY_PAGE = 20
# "Not remote", "non-remote" and "remote sensing" are not evidence of a remote job.
REMOTE = r"(?<!\bnot )(?<!\bnon[ -])\b(?:remote\b(?!\s+sensing)|work from home\b|home office\b)"
# Only accept unambiguous country-level labels. Unrecognized or mixed locations
# are excluded rather than inferring eligibility from a city or a global region.
US_LOCATION = re.compile(
    r"(?:(?:fully\s+)?remote(?:\s+work)?|work\s+from\s+home|home\s+office)?"
    r"\s*[-,:()]*\s*(?:the\s+)?(?:united\s+states(?:\s+of\s+america)?|u\.?s\.?a?\.?)"
    r"(?:\s+only)?\s*[-,:()]*\s*"
    r"(?:(?:fully\s+)?remote|work\s+from\s+home|home\s+office)?\s*[-,:()]*\s*",
    re.I,
)
NON_US_REGIONS = frozenset({
    "canada", "mexico", "brazil", "france", "germany", "india", "ireland",
    "united kingdom", "uk", "australia", "new zealand", "singapore", "japan",
    "poland", "united arab emirates", "uae", "emea", "apac", "latam", "europe",
})
log = logging.getLogger("watcher")


def http(url, body=None, attempts=5):
    headers = {"User-Agent": "job-signal-watcher",
               "Accept": "application/json, application/rss+xml, application/atom+xml, application/xml, */*;q=0.5"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers=headers)
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == attempts - 1:
                raise
            retry_after = error.headers.get("Retry-After", "")
            time.sleep(min(int(retry_after), 60) if retry_after.isdigit() else 2 ** (attempt + 1))


def job(key, title, url, location=""):
    return {"id": str(key), "title": title.strip(), "url": url, "location": location.strip()}


def fetch_greenhouse(board, fetch):
    data = json.loads(fetch(f"https://boards-api.greenhouse.io/v1/boards/{board['token']}/jobs"))
    return [job(j["id"], j["title"], j["absolute_url"], (j.get("location") or {}).get("name") or "")
            for j in data["jobs"]]


def fetch_lever(board, fetch):
    data = json.loads(fetch(f"https://api.lever.co/v0/postings/{board['token']}?mode=json"))
    result = []
    for j in data:
        location = (j.get("categories") or {}).get("location") or ""
        if j.get("workplaceType") == "remote":
            location += " (remote)"
        result.append(job(j["id"], j["text"], j["hostedUrl"], location))
    return result


def fetch_ashby(board, fetch):
    data = json.loads(fetch(f"https://api.ashbyhq.com/posting-api/job-board/{board['token']}"))
    result = []
    for j in data["jobs"]:
        location = j.get("location") or ""
        if j.get("isRemote"):
            location += " (remote)"
        result.append(job(j["id"], j["title"], j["jobUrl"], location))
    return result


def fetch_rippling(board, fetch):
    data = json.loads(fetch(f"https://api.rippling.com/platform/api/ats/v1/board/{board['token']}/jobs"))
    return [job(j["uuid"], j["name"], j["url"], (j.get("workLocation") or {}).get("label") or "")
            for j in data]


def fetch_workday(board, fetch):
    tenant, host, site = board["tenant"], board["host"], board["site"]
    base = f"https://{tenant}.{host}.myworkdayjobs.com"
    result = []
    for term in board.get("searches", [""]):
        for page in range(board.get("max_pages", 10)):
            body = {"limit": WORKDAY_PAGE, "offset": page * WORKDAY_PAGE,
                    "searchText": term, "appliedFacets": {}}
            postings = json.loads(fetch(f"{base}/wday/cxs/{tenant}/{site}/jobs", body))["jobPostings"]
            for j in postings:
                path = j.get("externalPath")
                if not path:
                    continue
                location = j.get("locationsText") or ""
                # "3 Locations" hides the real places, so treat it as unknown.
                if re.fullmatch(r"\d+ Locations", location):
                    location = ""
                posting = job(path, j["title"], f"{base}/{site}{path}", location)
                posting["detail"] = f"{base}/wday/cxs/{tenant}/{site}{path}"
                result.append(posting)
            if len(postings) < WORKDAY_PAGE:
                break
    return result


def resolve_location(posting, fetch):
    """Replace a Workday list summary with every location from the posting's detail page."""
    try:
        info = json.loads(fetch(posting["detail"]))["jobPostingInfo"]
        places = [info.get("location"), *info.get("additionalLocations", [])]
        suffix = " (remote)" if info.get("remoteType") == "Remote" else ""
        posting["location"] = "; ".join(p + suffix for p in places if p)
    except Exception:
        log.warning("No detail for %s", posting["url"], exc_info=True)


def local_name(element):
    return element.tag.rsplit("}", 1)[-1].lower()


def fetch_rss(board, fetch):
    """Read RSS 2.0, RSS 1.0 (RDF) or Atom; namespaces are ignored."""
    root = ET.fromstring(fetch(board["url"]))
    result = []
    for item in root.iter():
        if local_name(item) not in ("item", "entry"):
            continue
        fields, places, link = {}, [], ""
        for child in item:
            name, text = local_name(child), (child.text or "").strip()
            if name == "link":
                # Atom puts the URL in href and may also list self/enclosure links.
                if child.get("rel", "alternate") == "alternate":
                    link = link or child.get("href", "").strip() or text
            elif name in ("location", "region", "locationrestriction"):
                # Job feeds have no standard location element; these are the names seen in practice.
                if text:
                    places.append(text)
            elif text:
                fields.setdefault(name, text)
        if link:
            link = urllib.parse.urljoin(board["url"], link)
        key, title = fields.get("guid") or fields.get("id") or link, fields.get("title")
        if key and title:
            posting = job(key, title, link, "; ".join(places))
            company = fields.get("company") or fields.get("companyname")
            if company:
                posting["company"] = company
            result.append(posting)
    return result


FETCHERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "rippling": fetch_rippling,
    "workday": fetch_workday,
    "rss": fetch_rss,
}


def title_matches(title, config):
    exclude = config.get("exclude_title_pattern")
    if exclude and re.search(exclude, title, re.I):
        return False
    return bool(re.search(config["title_pattern"], title, re.I))


COUNTY_SUFFIX = r"(?:city and borough|census area|planning region|county|parish|borough|municipality)"


def county_name(text):
    return re.sub(rf"\s+(?:{COUNTY_SUFFIX}|city)$", "", text.strip(), flags=re.I).strip().casefold()


def us_place_details(place, selected_county=""):
    """Return whether a location is U.S. and its state, city and county, when listed."""
    if US_LOCATION.fullmatch(place):
        return True, None, "", ""
    clean = re.sub(r"\s*(?:[-–—]\s*|\()\s*(?:hybrid|on[ -]?site|remote)\s*\)?\s*$",
                   "", place, flags=re.I).strip()
    parts = [part.strip() for part in clean.split(",")]
    country = r"(?:the\s+)?(?:united\s+states(?:\s+of\s+america)?|u\.?s\.?a?\.?)"
    has_country = False
    prefix_country = False
    if len(parts) > 1 and re.fullmatch(country, parts[0], re.I):
        parts.pop(0)
        has_country = prefix_country = True
    elif len(parts) > 1 and re.fullmatch(country, parts[-1], re.I):
        parts.pop()
        has_country = True
    if not parts or len(parts) > 3 or any(not part or part.casefold() in NON_US_REGIONS for part in parts):
        return False, None, "", ""
    candidate = parts.pop(0 if prefix_country and len(parts) > 1 else -1)
    code = STATE_NAMES.get(candidate.casefold())
    if code == "GA" and not has_country:
        return False, None, "", ""
    if not code and candidate in STATES:
        code = candidate
        if code in AMBIGUOUS_CODES and not has_country:
            return False, None, "", ""
    if not code:
        return False, None, "", ""
    cities, counties = [], []
    for part in parts:
        if re.search(rf"\s+{COUNTY_SUFFIX}$", part, re.I):
            counties.append(county_name(part))
        elif re.search(r"\s+city$", part, re.I) and part.casefold() == selected_county.casefold():
            counties.append(county_name(part))
            cities.append(re.sub(r"\s+city$", "", part, flags=re.I).casefold())
        else:
            cities.append(part.casefold())
    if code == "DC" and selected_county.casefold() == "district of columbia":
        counties.append("district of columbia")
    cities = list(dict.fromkeys(cities))
    if len(cities) > 1 or len(counties) > 1:
        return False, None, "", ""
    return True, code, cities[0] if cities else "", counties[0] if counties else ""


def is_us_location(location, state=None, city="", county=""):
    if state is None and (city.strip() or county.strip()):
        state = ""
    if state is not None and state and state not in STATES:
        raise ValueError(f"Unknown U.S. state: {state}")
    places = [place.strip() for place in location.split(";")]
    if state is None:
        return bool(places) and all(place and US_LOCATION.fullmatch(place) for place in places)
    selected_county = county.strip()
    city, county = city.strip().casefold(), county_name(county)
    parsed = [us_place_details(place, selected_county) if place else (False, None, "", "") for place in places]
    return all(valid for valid, _, _, _ in parsed) and any(
        (not state or code == state) and (not city or place_city in (city, f"{city} city"))
        and (not county or place_county == county)
        for _, code, place_city, place_county in parsed
    )


def us_location_filters(config):
    local = config.get("us_only") and not config.get("remote_only")
    return {"state": config.get("us_state", "") if local else None,
            "city": config.get("us_city", "").strip() if local else "",
            "county": config.get("us_county", "").strip() if local else ""}


def location_matches(posting, rules, place_filter=None):
    wanted = rules.get("location_pattern")
    unwanted = rules.get("exclude_location_pattern")
    remote_only = rules.get("remote_only")

    def excluded(text):
        return bool(unwanted and re.search(unwanted, text, re.I))

    title = posting["title"]
    remote = posting.get("remote") or bool(re.search(REMOTE, title, re.I) and not excluded(title))

    def acceptable(place):
        if not place:
            # Without a remote filter, a false positive is cheaper than a miss.
            return remote or not remote_only
        if (wanted and not re.search(wanted, place, re.I)) or excluded(place):
            return False
        return not remote_only or remote or bool(re.search(REMOTE, place, re.I))

    # Each ";"-separated place is judged alone; one acceptable place is enough.
    return any(acceptable(place) and (place_filter is None or place_filter(place))
               for place in (part.strip() for part in posting["location"].split(";")))


def collect(config, seen, fetch=http):
    """Return (new matching postings, names of boards that failed)."""
    found, failed, keys = [], [], set(seen)
    filters = us_location_filters(config)
    state = filters["state"]
    if state and state not in STATES:
        raise ValueError(f"Unknown U.S. state: {state}")
    for board in config["boards"]:
        name = board["name"]
        try:
            source = {**board, "searches": [""]} if config.get("all_titles") and board["type"] == "workday" else board
            postings = FETCHERS[board["type"]](source, fetch)
        except Exception:
            log.exception("Could not read %s", name)
            failed.append(name)
            continue
        log.info("%s: %d postings", name, len(postings))
        rules = {**config, **board}
        for posting in postings:
            key = f"{board['type']}:{name}:{posting['id']}"
            if key in keys or (not config.get("all_titles") and not title_matches(posting["title"], rules)):
                continue
            if "detail" in posting:
                resolve_location(posting, fetch)
            posting["remote"] = board.get("all_remote", False)
            us_only = config.get("us_only")
            if (not us_only or is_us_location(posting["location"], **filters)) and location_matches(
                    posting, rules, lambda place: not us_only or is_us_location(place, **filters)):
                keys.add(key)
                found.append({"company": name, **posting, "key": key})
    return found, failed


def format_matches(found):
    return "\n".join(
        f"- {p['company']} | {p['title']} | {p['location'] or 'location not listed'} | {p['url']}"
        for p in found
    )


def send_email(found, us_only=False, state=None, city="", county=""):
    if us_only:
        eligible = [posting for posting in found if is_us_location(posting["location"], state, city, county)]
        if len(eligible) != len(found):
            log.warning("Excluded %d non-US or ambiguous postings from email", len(found) - len(eligible))
        found = eligible
        if not found:
            log.warning("No US-qualified postings remain; no email sent")
            return
    message = EmailMessage()
    message["Subject"] = f"{len(found)} new job match(es)"
    message["From"] = os.environ["SMTP_USER"]
    message["To"] = os.environ.get("ALERT_TO") or os.environ["SMTP_USER"]
    message.set_content(format_matches(found))
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=30) as smtp:
        smtp.starttls()
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)


LOUD_TOAST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$userModules = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'WindowsPowerShell\Modules'
if (($env:PSModulePath -split ';') -notcontains $userModules) {
    $env:PSModulePath = "$userModules;$env:PSModulePath"
}
if (-not (Get-Module -ListAvailable -Name LoudToast)) { exit 3 }
Import-Module LoudToast -ErrorAction Stop
$options = @{ Title = $env:TOAST_TITLE; Body = $env:TOAST_BODY; BreakThrough = 'Auto' }
if ($env:TOAST_GMAIL_URL) {
    $options.Buttons = @(New-ToastButton -Content 'Open Gmail' -Arguments $env:TOAST_GMAIL_URL -ActivationType Protocol)
}
Show-Toast @options
"""

TOAST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent('ToastText02')
$text = $xml.GetElementsByTagName('text')
$null = $text.Item(0).AppendChild($xml.CreateTextNode($env:TOAST_TITLE))
$null = $text.Item(1).AppendChild($xml.CreateTextNode($env:TOAST_BODY))
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show(
    [Windows.UI.Notifications.ToastNotification]::new($xml))
"""


def toast(title, body, gmail_account=""):
    if sys.platform != "win32":
        return
    gmail_url = ""
    if gmail_account:
        gmail_url = "https://mail.google.com/mail/?" + urllib.parse.urlencode({"authuser": gmail_account}) + "#inbox"
    options = {
        "env": {**os.environ, "TOAST_TITLE": title, "TOAST_BODY": body, "TOAST_GMAIL_URL": gmail_url},
        "check": True, "capture_output": True, "timeout": 30,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }
    try:
        try:
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", LOUD_TOAST_SCRIPT],
                **options,
            )
        except subprocess.CalledProcessError as error:
            if error.returncode != 3:
                raise
            log.warning("LoudToast is not installed; falling back to a standard desktop notification")
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", TOAST_SCRIPT],
                **options,
            )
    except subprocess.CalledProcessError as error:
        log.warning("Desktop notification failed: %s", (error.stderr or b"").decode(errors="replace"), exc_info=True)
    except (OSError, subprocess.SubprocessError):
        log.warning("Desktop notification failed", exc_info=True)


def notify(found, directory, gmail_account="", us_only=False, state=None, city="", county="", email_enabled=True):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(directory / "matches.md", "a", encoding="utf-8") as report:
        report.write(f"\n## {stamp}\n\n{format_matches(found)}\n")
    toast(f"{len(found)} new job match(es)", f"{found[0]['company']}: {found[0]['title']}", gmail_account)
    if email_enabled and os.environ.get("SMTP_HOST"):
        send_email(found, us_only=us_only, state=state, city=city, county=county)


def run(config, directory, dry_run=False, fetch=http, notifier=None):
    state = directory / "seen.json"
    seen = set(json.loads(state.read_text(encoding="utf-8"))) if state.exists() else set()
    found, failed = collect(config, seen, fetch)
    if found:
        print(format_matches(found))
    print(f"{len(found)} new match(es); {len(failed)} board(s) failed")
    if found and not dry_run:
        # State is saved only after notifying, so a failed alert is retried next run.
        if notifier is None:
            notifier = functools.partial(notify, gmail_account=config.get("gmail_account", ""),
                                         us_only=config.get("us_only", False),
                                         email_enabled=config.get("email_enabled", True),
                                         **us_location_filters(config))
        notifier(found, directory)
        temp = state.with_suffix(".tmp")
        temp.write_text(json.dumps(sorted(seen | {p["key"] for p in found})), encoding="utf-8")
        temp.replace(state)
    if failed and not dry_run:
        toast("Job watcher could not read some boards", ", ".join(failed), config.get("gmail_account", ""))
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="defaults to config.json, then config.example.json")
    parser.add_argument("--dry-run", action="store_true", help="print matches without alerting or saving state")
    args = parser.parse_args()

    path = args.config or ROOT / "config.json"
    if not args.config and not path.exists():
        path = ROOT / "config.example.json"

    logging.basicConfig(filename=ROOT / "watcher.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    # Job titles can contain characters the Windows console code page lacks.
    if sys.stdout:
        sys.stdout.reconfigure(errors="replace")
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
        return run(config, ROOT, args.dry_run)
    except Exception:
        log.exception("Run failed")
        raise


if __name__ == "__main__":
    sys.exit(main())
