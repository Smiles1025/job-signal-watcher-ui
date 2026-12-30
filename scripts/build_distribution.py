"""Build a distributable ZIP from an explicit list of application files."""
import argparse
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    ".gitignore", "README.md", "reference/INSTALL.md", "reference/HOWTO.md",
    "reference/FORMS.md", "reference/REFEREENCE.md",
    "Start Job Watcher.bat", "app.py", "watcher.py", "us_states.py",
    "config.example.json", "scripts/register_task.ps1",
    "assets/app-icon.png", "assets/app-icon.ico", "scripts/generate-icons.ps1",
    "data/us_locations.json", "scripts/build_location_data.py", "scripts/build_distribution.py",
    "tests/__init__.py", "tests/test_app.py", "tests/test_watcher.py", "tests/test_distribution.py",
)


def build_distribution(root, output):
    root = Path(root)
    output = Path(output)
    files = {}
    for name in FILES:
        path = root
        for part in Path(name).parts:
            path = path / part
            if path.is_symlink():
                raise ValueError(f"Distribution file cannot be a symbolic link: {name}")
        files[name] = path.read_bytes()

    defaults = json.loads(files["config.example.json"])
    allowed = {"title_pattern", "exclude_title_pattern", "all_titles", "remote_only",
               "us_only", "email_enabled", "exclude_location_pattern", "boards"}
    board_fields = {"name", "type", "token", "tenant", "host", "site", "searches", "url",
                    "all_remote", "location_pattern", "exclude_location_pattern"}
    if (set(defaults) != allowed or defaults["email_enabled"] is not False
            or defaults["all_titles"] is not True or defaults["title_pattern"] != ".*"
            or defaults["exclude_title_pattern"] != ""
            or any(set(board) - board_fields for board in defaults["boards"])
            or any(board.get("type") == "workday" and board.get("searches") != [""]
                   for board in defaults["boards"])
            or re.search(rb"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", files["config.example.json"])):
        raise ValueError("Example configuration must contain only neutral, nonpersonal defaults.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as target:
        try:
            with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, content in files.items():
                    archive.writestr(f"Job Signal Watcher/{name}", content)
        except Exception:
            target.close()
            output.unlink()
            raise
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "Job-Signal-Watcher.zip")
    args = parser.parse_args()
    result = build_distribution(ROOT, args.output)
    print(f"Created {result}")


if __name__ == "__main__":
    main()
