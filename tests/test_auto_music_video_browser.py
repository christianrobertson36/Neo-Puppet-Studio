"""Optional end-to-end browser test on an isolated server with a real project bundle.
Set NEO_TEST_BUNDLE to a previously exported project containing a voice-ready view set
with a walk-ready view and a soundtrack. Never point this at production.
"""
import json
import os
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

URL = os.getenv("NEO_BROWSER_TEST_URL", "http://127.0.0.1:18890")
BUNDLE = os.getenv("NEO_TEST_BUNDLE")

@unittest.skipUnless(BUNDLE, "NEO_TEST_BUNDLE not supplied")
class AutoMusicBrowserTests(unittest.TestCase):
    def test_build_save_and_export(self):
        from playwright.sync_api import sync_playwright
        req = Request(URL + "/project-bundle", data=Path(BUNDLE).read_bytes(), headers={
            "Origin": URL, "X-Neo": "studio", "Content-Type": "application/zip"}, method="POST")
        with urlopen(req, timeout=30) as response:
            imported = json.load(response)
        with urlopen(URL + "/" + imported["project"]) as response:
            doc = json.load(response)
        singer = doc["lyricsDraft"]["singer"]
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.getenv("NEO_CHROMIUM") or None,
                args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(URL + "/director", wait_until="domcontentloaded")
            page.locator("#desk").wait_for(state="visible", timeout=30000)
            # Load the actual soundtrack and the imported reviewed rig set.
            page.get_by_role("button", name="Projects", exact=True).click()
            page.locator("#projects").select_option(imported["project"])
            page.locator("#openProject").click()
            page.wait_for_function("document.querySelector('#hvoc').duration > 0")
            page.get_by_role("button", name="Lyrics", exact=True).click()
            page.locator("#lyricSinger").select_option(singer)
            page.locator("#lyricUseAudio").click()
            page.locator("#lyricIntro").fill("0")
            page.locator("#lyricOutro").fill("0")
            page.locator("#lyricGroup").fill("1")
            page.locator("#lyricText").fill(doc["lyricsDraft"]["text"])
            page.locator("#lyricGestures").check()
            page.locator("#lyricCamera").check()
            page.locator("#lyricWalk").check()
            page.locator("#lyricPlan").click()
            report=page.locator("#lyricReport").text_content()
            self.assertIn("5 scenes",report)
            self.assertIn("medium",report)
            self.assertIn("walk",report)
            page.locator("#lyricBuild").click()
            page.wait_for_function("document.querySelector('#scenes').options.length === 5")
            page.get_by_role("button", name="Projects", exact=True).click()
            saved_count = page.locator("#projects option").count()
            page.locator("#saveProject").click()
            page.wait_for_function("n => document.querySelector('#projects').options.length > n",arg=saved_count)
            saved = page.locator("#projects").input_value()
            with urlopen(URL + "/" + saved) as response:
                built = json.load(response)
            self.assertEqual(len(built["shots"]), 5)
            self.assertTrue(any(s["items"][0]["rigTravel"] for s in built["shots"]))
            self.assertTrue(any(s["items"][0]["rigCues"] for s in built["shots"]))
            self.assertTrue(any(s["z"]==125 for s in built["shots"]))
            self.assertEqual(built["soundPath"],doc["soundPath"])
            page.get_by_role("button", name="Lyrics", exact=True).click()
            page.locator("#lyricExport").click()
            page.locator("#filmCheckReport").wait_for(state="visible")
            self.assertIn("0 errors", page.locator("#filmCheckReport").input_value())
            page.locator("#filmCheckProceed").click()
            page.locator("#hwatch").wait_for(state="visible", timeout=90000)
            page.wait_for_function("document.querySelector('#hvideo').videoWidth > 0",timeout=30000)
            self.assertEqual(page.locator("#hvideo").evaluate("v=>[v.videoWidth,v.videoHeight]"),[1920,1080])
            self.assertFalse(errors, errors)
            browser.close()

if __name__ == "__main__":
    unittest.main()
