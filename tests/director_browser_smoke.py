"""Optional real Chromium test. Uses only generated test shapes and silent audio."""
import io
import json
import os
import wave
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

BASE = os.environ.get("NEO_BROWSER_TEST_URL", "http://127.0.0.1:31048")

def upload(path, data):
    req = Request(BASE + "/" + path, data=data, headers={"Origin": BASE, "X-Neo": "studio"}, method="POST")
    with urlopen(req, timeout=20) as response:
        assert response.status == 200

def png(image):
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()

def run():
    for name, ident, color in [("Test A", "a"*32, "#4477aa"), ("Test B", "b"*32, "#aa7744")]:
        image = Image.new("RGBA", (80, 160))
        draw = ImageDraw.Draw(image)
        draw.ellipse((18, 0, 62, 44), fill="#efbb99")
        draw.rounded_rectangle((12, 40, 68, 150), radius=8, fill=color)
        im = "Assets/Rig_" + ident + ".png"
        atlas = "Assets/RigFace_" + ident + ".png"
        upload(im, png(image))
        upload(atlas, png(Image.new("RGBA", (8, 5), "#442211")))
        upload("Assets/Rig_" + ident + ".json", json.dumps({
            "version": 1, "id": ident, "name": name, "image": im, "atlas": atlas,
            "width": 80, "height": 160, "patches": {"ah": {"source": [0, 0, 8, 5], "at": [36, 26, 8, 5]}}
        }).encode())
    silence = io.BytesIO()
    with wave.open(silence, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(b"\x00\x00" * 16000)
    upload("Audio/Clip_test_silence.bin", silence.getvalue())
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(BASE + "/director", wait_until="domcontentloaded")
        page.locator("#desk").wait_for(state="visible", timeout=30000)
        page.get_by_role("button", name="Lyrics", exact=True).click()
        page.locator("#lyricSinger").select_option("Assets/Rig_" + "a"*32 + ".json")
        page.locator("#lyricDuration").fill("2")
        page.locator("#lyricGroup").fill("1")
        page.locator("#lyricText").fill("[Verse]\nFirst test line\nSecond test line")
        page.locator("#lyricPlan").click()
        assert "2 scenes" in page.locator("#lyricReport").text_content()
        page.locator("#lyricBuild").click()
        page.wait_for_function("document.querySelector('#scenes').options.length === 2")
        page.get_by_role("button", name="Script", exact=True).click()
        page.locator("#scriptText").fill(
            "SCENE Browser test | 2\nCAST A | Test A | 860 | 50\nCAST B | Test B | 1060 | 50\n"
            "ACTION 0 | A | idle\nSAY 0 | A | 1 | Hello\nAUDIO 0 | A | Audio/Clip_test_silence.bin | 100"
        )
        page.locator("#scriptCheck").click()
        page.wait_for_function("document.querySelector('#scriptReport').textContent.includes('Ready: 1 scenes')", timeout=30000)
        page.locator("#scriptBuild").click()
        page.wait_for_function("document.querySelector('#scriptReport').textContent.includes('Film built')", timeout=30000)
        page.locator("#exportFormat").select_option("portrait")
        page.locator("#checkFilm").click()
        page.locator("#filmCheckReport").wait_for(state="visible")
        assert "0 errors" in page.locator("#filmCheckReport").input_value(), page.locator("#filmCheckReport").input_value()
        page.locator("#filmCheckProceed").click()
        page.locator("#hwatch").wait_for(state="visible", timeout=45000)
        page.wait_for_function("document.querySelector('#hvideo').videoWidth > 0", timeout=30000)
        assert page.locator("#hvideo").evaluate("v => [v.videoWidth,v.videoHeight]") == [1080, 1920]
        assert not errors, errors
        browser.close()
    print("Browser smoke: two-character script, clip decoding, project check and vertical MediaRecorder dimensions passed")

if __name__ == "__main__":
    run()
