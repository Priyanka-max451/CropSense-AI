"""
End-to-end browser test of the full user workflow (requires backend on :8000 and frontend on :3000).

    python tests/e2e/run_e2e.py

Uses the locally installed Google Chrome through Playwright (pip install playwright).
Live external services (Open-Meteo, SoilGrids) are called by the backend, so results vary.
Writes screenshots to docs/assets/screenshots/ and results to tests/results/e2e_results.json.
"""
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHOTS = os.path.join(ROOT, "docs", "assets", "screenshots")
OUT = os.path.join(ROOT, "tests", "results", "e2e_results.json")
APP = os.environ.get("E2E_APP_URL", "http://localhost:3000")
SOIL = os.path.join(ROOT, "cnn", "dataset", "test", "black", "black_0001.jpg")
NON_SOIL = os.path.join(ROOT, "cnn", "dataset", "test_non_soil", "non_soil_blue_sky.jpg")
GEO = {"latitude": 15.50, "longitude": 75.10}   # farmland near Dharwad, Karnataka

results, console_errors, failed_responses = [], [], []


def check(name, ok, detail=""):
    results.append({"check": name, "passed": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def shot(page, name):
    os.makedirs(SHOTS, exist_ok=True)
    page.screenshot(path=os.path.join(SHOTS, name), full_page=True)


def to_analysis(page):
    page.goto(APP)
    page.wait_for_selector("button.btn-primary", timeout=60000)
    page.locator("button.btn-primary").first.click()
    page.get_by_text("Select →").first.click()
    page.wait_for_selector("text=Detect My Location")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, geolocation=GEO,
                                  permissions=["geolocation"], locale="en-IN")
        ctx.add_init_script("window.localStorage.setItem('cropsense.language','en')")
        page = ctx.new_page()
        page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))
        page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))
        page.on("response", lambda r: r.status >= 400 and failed_responses.append(f"{r.status} {r.url}"))

        # 1. Landing page
        page.goto(APP)
        page.wait_for_selector("button.btn-primary", timeout=60000)
        shot(page, "01_landing.png")
        check("landing page renders", page.locator("button.btn-primary").count() > 0)

        # 2. Non-soil image is rejected with a clear message
        to_analysis(page)
        page.get_by_text("Detect My Location").click()
        page.wait_for_selector("text=Lat", timeout=20000)
        page.set_input_files("input[type=file]", NON_SOIL)
        page.get_by_text("Run Hybrid AI Analysis").click()
        alert = page.wait_for_selector("[role=alert]", timeout=120000)
        check("non-soil image rejected with message", alert is not None, alert.inner_text()[:120] if alert else "")
        shot(page, "02_non_soil_rejected.png")

        # 3. Real soil photo → results
        page.set_input_files("input[type=file]", SOIL)
        t0 = time.time()
        page.get_by_text("Run Hybrid AI Analysis").click()
        try:
            page.wait_for_selector("text=Analysis Complete", timeout=150000)
            check("prediction completes", True, f"{time.time() - t0:.1f}s")
        except Exception as e:
            body = page.locator("[role=alert]").all_inner_texts()
            check("prediction completes", False, f"{e}; alerts={body}")
            raise
        page.wait_for_timeout(800)
        shot(page, "03_results.png")
        txt = page.inner_text("body")
        check("results show soil type", "Soil Type" in txt)
        check("results show data sources", "Data sources" in txt and "SoilGrids" in txt)
        check("results show rainfall definition", "past 30 days" in txt)
        check("results show NPK units", "kg/ha" in txt)
        check("results show disclaimer", "not a harvest guarantee" in txt)
        check("no 'profit' claims shown", "Profit" not in txt)
        check("three crop cards", page.locator("text=Why this crop").count() == 3)

        # 4. PDF report opens with full content
        with ctx.expect_page(timeout=15000) as pinfo:
            page.get_by_role("button", name="Download PDF").click()
        rep = pinfo.value
        rep.wait_for_load_state()
        rtxt = rep.inner_text("body")
        check("PDF report window opens", "CropSense AI" in rtxt)
        for s in ("Data sources", "Agronomic disclaimer", "kg/ha", "Crop comparison"):
            check(f"report contains '{s}'", s in rtxt)
        rep.screenshot(path=os.path.join(SHOTS, "04_report.png"), full_page=True)
        rep.close()

        # 5. Comparison dashboard
        page.get_by_role("button", name="Compare Crops").click()
        page.wait_for_selector("text=Crop Comparison Dashboard")
        ctext = page.inner_text("body").lower()
        check("comparison shows soil suitability & limitations", "soil suitability" in ctext and "important limitations" in ctext)
        check("comparison labels missing yield", "not available" in ctext)
        shot(page, "05_compare.png")
        page.get_by_role("button", name="Back to Results").click()

        # 6. History
        page.get_by_role("button", name="New Analysis").click()
        page.wait_for_selector("button.btn-primary", timeout=30000)
        page.get_by_role("button", name="History").first.click()
        page.wait_for_selector(".history-card", timeout=20000)
        check("history lists the new prediction", page.locator(".history-card").count() >= 1)
        page.locator(".link-btn").first.click()
        check("history details expand", page.locator(".details").count() == 1)
        shot(page, "06_history.png")

        # 8. Input far outside training data -> ranking withheld, unvalidated output only on request
        to_analysis(page)
        page.get_by_text("Detect My Location").click()
        page.wait_for_selector("text=Lat", timeout=20000)
        page.set_input_files("input[type=file]", SOIL)
        page.get_by_text("Soil test values (optional)").click()
        page.get_by_label("Nitrogen N (kg/ha)").fill("370")
        page.get_by_label("Phosphorus P (kg/ha)").fill("40")
        page.get_by_label("Potassium K (kg/ha)").fill("45")
        page.get_by_text("Run Hybrid AI Analysis").click()
        page.wait_for_selector("text=Analysis Complete", timeout=150000)
        check("blocked: ranking withheld message", page.locator("text=Crop ranking withheld").count() == 1)
        check("blocked: no crop cards until requested", page.locator("text=Why this crop").count() == 0)
        check("blocked: compare disabled", page.get_by_role("button", name="Compare Crops").is_disabled())
        page.get_by_role("button", name="Show unvalidated model output anyway").click()
        check("blocked: unvalidated output on request", page.locator("text=Why this crop").count() == 3)
        check("blocked: cards labelled unvalidated, no 'Top Pick'",
              page.locator("text=Unvalidated").count() >= 3 and page.locator("text=Top Pick").count() == 0)
        page.wait_for_timeout(1500)                      # let entrance animations finish before the screenshot
        txt = page.inner_text("body")
        check("input table shows user soil test as source", "Your soil test (entered by you)" in txt and "far outside" in txt)
        shot(page, "08_blocked.png")

        # 9. Every landing-page navigation / footer button works without errors
        page.get_by_role("button", name="New Analysis").click()
        page.wait_for_selector("footer", timeout=30000)
        before = len(console_errors)
        for label in ("How It Works", "Features", "Preview"):
            btns = page.get_by_role("button", name=label)
            if btns.count():
                btns.first.click()
                page.wait_for_timeout(400)
        check("landing nav buttons work without errors", len(console_errors) == before, f"{btns.count()} buttons")

        # 10. Language switching (Hindi) + translated safety text
        page.get_by_role("button", name="Choose language").first.click()
        page.get_by_role("option", name="हिन्दी").first.click()
        page.wait_for_timeout(500)
        hi_txt = page.inner_text("body")
        check("language switch to Hindi", any("\u0900" <= ch <= "\u097F" for ch in hi_txt))
        page.get_by_role("button", name="Choose language").first.click() if page.get_by_role("button", name="Choose language").count() else None
        page.evaluate("window.localStorage.setItem('cropsense.language','en')")

        # 11. Geolocation denied + live place-name search + invalid file type (fresh context, no permission)
        g = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-IN")
        g.add_init_script("window.localStorage.setItem('cropsense.language','en')")
        gp = g.new_page()
        gp.on("pageerror", lambda e: console_errors.append(f"geo pageerror: {e}"))
        gp.goto(APP)
        gp.wait_for_selector("button.btn-primary", timeout=60000)
        gp.locator("button.btn-primary").first.click()
        gp.get_by_text("Select →").first.click()
        gp.get_by_text("Detect My Location").click()
        try:
            gp.wait_for_selector("text=/permission denied|detection failed|timed out/i", timeout=15000)
            check("geolocation denied shows message", True)
        except Exception as e:
            check("geolocation denied shows message", False, str(e)[:120])
        gp.get_by_text("Search Location →").click()
        gp.get_by_placeholder("Enter location name").fill("Dharwad, Karnataka")
        gp.get_by_role("button", name="Search", exact=True).click()
        try:
            gp.wait_for_selector("text=Lat", timeout=20000)
            loc_txt = gp.inner_text("body")
            check("place-name search finds coordinates (live Nominatim)", "Dharwad" in loc_txt, "")
        except Exception as e:
            check("place-name search finds coordinates (live Nominatim)", False, str(e)[:120])
        bad = os.path.join(ROOT, "README.md")
        gp.set_input_files("input[type=file]", bad)
        gp.wait_for_timeout(300)
        check("invalid file type rejected in browser", "Unsupported file" in gp.inner_text("body"))
        g.close()

        # 12. Tablet layout
        tb = browser.new_context(viewport={"width": 820, "height": 1180}, geolocation=GEO, permissions=["geolocation"])
        tb.add_init_script("window.localStorage.setItem('cropsense.language','en')")
        tp = tb.new_page()
        tp.goto(APP)
        tp.wait_for_selector("button.btn-primary", timeout=60000)
        ov = tp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("tablet landing has no horizontal overflow", ov <= 1, f"overflow={ov}px")
        tp.screenshot(path=os.path.join(SHOTS, "09_tablet_landing.png"))
        tb.close()

        # 7. Mobile layout of results (responsive)
        m = browser.new_context(viewport={"width": 390, "height": 844}, geolocation=GEO, permissions=["geolocation"],
                                is_mobile=True, has_touch=True)
        m.add_init_script("window.localStorage.setItem('cropsense.language','en')")
        mp = m.new_page()
        mp.on("pageerror", lambda e: console_errors.append(f"mobile pageerror: {e}"))
        mp.goto(APP)
        try:
            mp.wait_for_selector("#root button", state="attached", timeout=60000)
        except Exception:
            mp.screenshot(path=os.path.join(SHOTS, "07_mobile_FAILED.png"))
            raise
        mp.wait_for_timeout(1500)
        overflow = mp.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        check("mobile landing has no horizontal overflow", overflow <= 1, f"overflow={overflow}px")
        mp.screenshot(path=os.path.join(SHOTS, "07_mobile_landing.png"), full_page=False)
        m.close()

        browser.close()

    print("HTTP errors seen:", failed_responses)
    # The 400 from the deliberate non-soil upload is expected; browsers log it as a console error.
    # Chrome may log one failed request more than once, so judge resource errors by the HTTP responses.
    unexpected_http = [r for r in failed_responses if not (r.startswith("400 ") and r.endswith("/predict"))]
    real_errors = [e for e in console_errors if not e.startswith("Failed to load resource")] + unexpected_http
    real_errors = [e for e in real_errors if "favicon" not in e.lower()]
    check("no browser console errors", not real_errors, "; ".join(real_errors[:5]))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({"app": APP, "passed": sum(r["passed"] for r in results), "total": len(results),
                   "results": results, "console_errors": real_errors}, f, indent=2)
    print(f"\n{sum(r['passed'] for r in results)}/{len(results)} checks passed -> {OUT}")
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
