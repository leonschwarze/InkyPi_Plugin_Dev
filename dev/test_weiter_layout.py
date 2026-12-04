"""Abfahrtsseite: Karten überlappen sich nie und nichts läuft in „Wann es weitergeht“ (seit 1.76).

  python dev/test_weiter_layout.py     # rendert mit dev/render.py --html und misst mit Playwright

Fehler vom 3.12.: Wechselt die Einstiegshaltestelle innerhalb einer Karte, kam je Verbindung eine Zeile dazu
(15 statt 12 Zeilen); im Querformat lief die dritte Karte in die Terminkarten. Seit 1.76 steht der Haltestellen-
buchstabe in der Verbindungszeile, jede Karte braucht höchstens 1 + Verbindungen Zeilen.
Fälle: normal und DEV_ABFAHRT_WECHSEL=1 (jede Karte mit Haltestellenwechsel), je quer und hochkant, mit zwei Terminkarten.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DEV = Path(__file__).resolve().parent
ROOT = DEV.parent
SIZES = {"800x480": (800, 480), "480x800": (480, 800)}
CASES = [("normal", {}), ("wechsel", {"DEV_ABFAHRT_WECHSEL": "1", "DEV_OHNE_FUSS": "1"})]
FAILED = []

MEASURE = """() => {
  const r = e => e.getBoundingClientRect();
  const cards = [...document.querySelectorAll('.wr-card')].map(r);
  const sec = document.querySelector('.wr-sec');
  const kids = [...document.querySelectorAll('.wr-card')].map(c => c.scrollHeight > c.clientHeight + 1);
  return {cards: cards.map(c => [c.top, c.bottom]), sec: sec ? r(sec).top : null, over: kids,
          letters: document.querySelectorAll('.wr-dep .wr-bl').length, froms: document.querySelectorAll('.wr-from').length,
          deps: document.querySelectorAll('.wr-dep').length};
}"""


def check(name, ok, detail=""):
    print(f"[{'ok' if ok else 'FEHLER'}] {name}" + (f" – {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def main():
    from playwright.sync_api import sync_playwright
    out = Path(tempfile.mkdtemp(prefix="weiter-layout-"))
    pages = []
    for name, extra in CASES:
        d = out / name
        d.mkdir()
        env = dict(os.environ, FONTCONFIG_FILE=str(DEV / "fonts-eink.conf"), **extra)
        res = subprocess.run([sys.executable, str(DEV / "render.py"), "tagesdashboard", "--weiter", "--time", "2026-11-10 11:03",
                              "--sizes", ",".join(SIZES), "--set", "tripEnabled=true", "--html", "--out", str(d)],
                             capture_output=True, text=True, env=env)
        check(f"{name}: render.py läuft", res.returncode == 0, res.stderr[-300:])
        for label in SIZES:
            found = sorted(d.glob(f"*_{label}.html"))
            check(f"{name} {label}: Seite gespeichert", len(found) == 1, str(found))
            if found:
                pages.append((name, label, found[0]))
    with sync_playwright() as p:
        browser = p.chromium.launch(env=dict(os.environ, FONTCONFIG_FILE=str(DEV / "fonts-eink.conf")))
        for name, label, path in pages:
            w, h = SIZES[label]
            page = browser.new_page(viewport={"width": w, "height": h})
            page.goto(path.as_uri())
            page.wait_for_timeout(400)
            m = page.evaluate(MEASURE)
            page.close()
            tag = f"{name} {label}"
            c = m["cards"]
            check(f"{tag}: drei Karten", len(c) == 3, str(len(c)))
            check(f"{tag}: Karten überlappen nicht", all(c[i][1] <= c[i + 1][0] + 0.5 for i in range(len(c) - 1)), str(c))
            check(f"{tag}: letzte Karte endet vor „Wann es weitergeht“", m["sec"] is not None and c[-1][1] <= m["sec"] + 0.5, f"{c[-1][1]} > {m['sec']}")
            check(f"{tag}: kein Karteninhalt läuft über", not any(m["over"]), str(m["over"]))
            check(f"{tag}: Buchstabe in jeder Verbindungszeile, keine Haltestellenzeile", m["letters"] == m["deps"] and m["froms"] == 0,
                  f"{m['letters']}/{m['deps']}, {m['froms']} Zeilen")
    print("ALLES OK" if not FAILED else f"{len(FAILED)} FEHLER")
    sys.exit(1 if FAILED else 0)


main()
