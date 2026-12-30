import json
import posixpath
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts import build_distribution


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in build_distribution.FILES:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"public file")
        source = build_distribution.ROOT / "config.example.json"
        (self.root / "config.example.json").write_bytes(source.read_bytes())
        for name in ("config.json", "matches.md", "seen.json", "watcher.log", ".env"):
            (self.root / name).write_text("PRIVATE-SENTINEL", encoding="utf-8")

    def test_archive_contains_only_allowlisted_files_and_no_local_data(self):
        output = self.root / "dist" / "app.zip"
        build_distribution.build_distribution(self.root, output)
        with zipfile.ZipFile(output) as archive:
            self.assertIn("Job Signal Watcher/reference/INSTALL.md", archive.namelist())
            self.assertEqual(set(archive.namelist()),
                             {f"Job Signal Watcher/{name}" for name in build_distribution.FILES})
            for name in archive.namelist():
                self.assertNotIn(b"PRIVATE-SENTINEL", archive.read(name))
            defaults = json.loads(archive.read("Job Signal Watcher/config.example.json"))
            self.assertFalse(defaults["email_enabled"])
            self.assertNotIn("gmail_account", defaults)

    def test_personalized_defaults_are_rejected_without_creating_archive(self):
        path = self.root / "config.example.json"
        defaults = json.loads(path.read_text(encoding="utf-8"))
        defaults["gmail_account"] = "person@example.com"
        path.write_text(json.dumps(defaults), encoding="utf-8")
        output = self.root / "dist" / "app.zip"
        with self.assertRaisesRegex(ValueError, "nonpersonal defaults"):
            build_distribution.build_distribution(self.root, output)
        self.assertFalse(output.exists())

    def test_existing_archive_is_not_overwritten(self):
        output = self.root / "app.zip"
        output.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            build_distribution.build_distribution(self.root, output)
        self.assertEqual(output.read_bytes(), b"existing")

    def test_packaged_documentation_links_resolve_within_manifest(self):
        manifest = set(build_distribution.FILES)
        for name in ("README.md", "reference/INSTALL.md", "reference/HOWTO.md",
                     "reference/FORMS.md", "reference/REFEREENCE.md"):
            text = (build_distribution.ROOT / name).read_text(encoding="utf-8")
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if "://" in link or link.startswith("#"):
                    continue
                target = link.split("#", 1)[0]
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
                with self.subTest(document=name, link=link):
                    self.assertIn(resolved, manifest)


if __name__ == "__main__":
    unittest.main()
