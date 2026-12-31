import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
INDEX_HTML = DOCS_DIR / "index.html"


class TestDocsLandingPage(unittest.TestCase):
    def test_docs_files_exist(self):
        self.assertTrue(INDEX_HTML.is_file(), "docs/index.html missing")
        self.assertTrue((DOCS_DIR / "styles.css").is_file(), "docs/styles.css missing")
        for asset in ("preview.js", "assets/demo.mp4", "assets/share.jpg", "assets/blue-hour.webp"):
            self.assertTrue((DOCS_DIR / asset).is_file(), f"Missing site asset: {asset}")
        self.assertTrue((DOCS_DIR / "assets" / "icon.png").is_file(), "docs/assets/icon.png missing")

    def test_relative_assets_resolve_and_no_parent_traversal(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertNotIn("../assets/", html)
        self.assertNotIn("https://cdn.", html)

        refs = re.findall(r'(?:href|src)="(\./[^"]+)"', html)
        self.assertGreaterEqual(len(refs), 3)
        gallery = re.findall(r'data-image="([^"]+)"', html)
        self.assertEqual(len(set(gallery)), 5)
        refs.extend(f"./assets/{name}.webp" for name in gallery)
        for ref in refs:
            clean = ref.split("#", 1)[0].split("?", 1)[0]
            if clean in ("./", ""):
                continue
            target = (DOCS_DIR / clean[2:]).resolve()
            self.assertTrue(target.exists(), f"Broken relative docs reference: {ref}")

    def test_download_and_trust_copy_present(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertIn("https://apps.microsoft.com/detail/9P5G48TPPQDN", html)
        self.assertIn("https://github.com/TECHYpranav07/VibeLyrics/releases/latest", html)
        self.assertIn("SmartScreen", html)
        self.assertIn("https://github.com/microsoft/winget-pkgs/pull/519524", html)
        self.assertNotIn("winget install TECHYpranav07.VibeLyrics", html)
        self.assertIn("scoop install techypranav07/vibelyrics", html)
        self.assertIn("GPLv3", html)


if __name__ == "__main__":
    unittest.main()
