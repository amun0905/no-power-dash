"""Open every page in Norwegian and list text without a translation, and compare the numbers of charts drawn with the English version.
Needs: pip install playwright; python scripts/demo_data.py; python -m http.server 8000 (in the repo folder).
Usage: python scripts/check_norwegian.py [http://localhost:8000/site] [data folder address] [path to Chrome] [local echarts.min.js]"""
import sys

from playwright.sync_api import sync_playwright

arg = dict(enumerate(sys.argv[1:]))
site, data = arg.get(0, "http://localhost:8000/site"), arg.get(1, "/demo-data/web")
bad = 0
with sync_playwright() as p:
    ctx = p.chromium.launch(executable_path=arg.get(2)).new_context(viewport={"width": 1400, "height": 900})
    if arg.get(3):
        ctx.route("**/cdn.jsdelivr.net/**", lambda r: r.fulfill(path=arg[3], content_type="text/javascript"))
    for page in ("index", "prices", "battery", "hydro", "households", "supply", "guide"):
        count = {}
        for lang in ("en", "no"):
            g = ctx.new_page()
            errors = []
            g.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            g.goto(f"{site}/{page}.html?lang={lang}&data={data}")
            g.wait_for_timeout(2500)
            count[lang] = g.evaluate("[document.querySelectorAll('.chart path').length, document.querySelectorAll('td').length, document.querySelectorAll('.kpi').length]")
            missing = g.evaluate("[...ND.missing]") if lang == "no" else []
            bad += len(missing) + len(errors)
            print(page, lang, "ok" if not missing + errors else "", *(f"\n  no translation: {m[:150]}" for m in missing), *(f"\n  error: {e[:300]}" for e in errors))
        if count["en"] != count["no"]:
            bad += 1
            print("  drawn differently:", count)
sys.exit(bad > 0)
