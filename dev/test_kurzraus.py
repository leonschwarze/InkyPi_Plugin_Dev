"""Kurz raus (tagesdashboard/kurzraus.py, seit 1.95) ohne Rendern.

  python dev/test_kurzraus.py

Prüft: Lücken zwischen Terminen (ganztägige zählen nicht, Überlappungen werden zusammengefasst), Mindestlänge 20 min
und Höchstlänge 3 h, nur hell, Regen/Regenrisiko/Böen/Kälte/Glätte sperren (je mit Gegenprobe), früheste Lücke
gewinnt, „jetzt bis …“ statt wandernder Beginn, bereits vorbeigegangene Lücken, Morgen-Tag, Lauf-Fenster deckt die Lücke ab,
Cache-Grenzen, Texte; dann Ende zu Ende mit dem echten generate_image (Karte erscheint, Schalter aus, Gegenprobe ohne Lücke).
"""
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dev"))
sys.path.insert(0, str(ROOT / "tagesdashboard"))

import kurzraus  # noqa: E402

FAILED = []
TZ = ZoneInfo("Europe/Berlin")
D = date(2026, 11, 24)


def check(name, condition):
    print(f"[{'ok' if condition else 'FEHLER'}] {name}")
    if not condition:
        FAILED.append(name)


def at(h, m=0, d=D):
    return datetime(d.year, d.month, d.day, 0, 0, tzinfo=TZ) + timedelta(hours=h, minutes=m)


def ev(a, b, all_day=False):
    return {"start": a, "end": b, "all_day": all_day}


def recs(*overs):
    over = {}
    for o in overs:
        for h, v in o.items():
            over.setdefault(h, {}).update(v)
    out = []
    for h in range(-24, 48):
        r = {"dt": at(0) + timedelta(hours=h), "temperature": 9.0, "precipitation": 0, "precipitation_probability": 5,
             "condition": "dry", "icon": "clear-day", "wind_gust_speed": 20, "wind_speed": 8, "sunshine": 30}
        r.update(over.get(h, {}))
        out.append(r)
    return out


SUN = (at(8, 1), at(16, 34))
EV = [ev(at(8), at(9)), ev(at(9, 45), at(11)), ev(at(11, 30), at(12, 15))]   # Lücken 9–9:45, 11–11:30, 12:15–…
NOW = at(7, 30)

# ---- Lücken ----------------------------------------------------------------------------------------------------
g = kurzraus.gaps(EV, D, TZ)
check("Lücken: zwei zwischen drei Terminen", g == [(at(9), at(9, 45)), (at(11), at(11, 30))])
check("Ganztägige Termine bilden keine Lücke", kurzraus.gaps(EV + [ev(at(0), at(23, 59), True)], D, TZ) == g)
over = [ev(at(8), at(10)), ev(at(9), at(11)), ev(at(12), at(13))]
check("Überlappende Termine werden zusammengefasst", kurzraus.gaps(over, D, TZ) == [(at(11), at(12))])
check("Ein einzelner Termin: keine Lücke", kurzraus.gaps([ev(at(8), at(9))], D, TZ) == [])

# ---- Auswahl ----------------------------------------------------------------------------------------------------
res = kurzraus.find(recs(), EV, NOW, D, SUN)
check("früheste Lücke gewinnt: 9–9:45", res and res["span"] == "9–9:45" and res["text"] == "Kurz raus 9–9:45")
check("Text: Temperatur, trocken, Sonne", res and res["why"] == "9° · trocken · Sonne")
check("last_start = Ende − 20 min", res and res["last_start"] == at(9, 25))
short = [ev(at(8), at(9)), ev(at(9, 15), at(10)), ev(at(11), at(11, 30))]
res = kurzraus.find(recs(), short, NOW, D, SUN)
check("Lücke von 15 min ist zu kurz, die nächste (10–11) gilt", res and res["span"] == "10–11")
edge = [ev(at(8), at(9)), ev(at(9, 20), at(10))]
check("genau 20 min: gilt", kurzraus.find(recs(), edge, NOW, D, SUN)["span"] == "9–9:20")
long_gap = [ev(at(8), at(9)), ev(at(12, 1), at(13))]
check("Lücke über 3 h ist ein freier Nachmittag, keine Pause", kurzraus.find(recs(), long_gap, NOW, D, SUN) is None)
check("Gegenprobe: genau 3 h gilt", kurzraus.find(recs(), [ev(at(8), at(9)), ev(at(12), at(13))], NOW, D, SUN) is not None)

# ---- Wetter und Licht (je mit Gegenprobe) --------------------------------------------------------------------------
only = [ev(at(10), at(11)), ev(at(11, 30), at(12))]
check("trocken: Karte", kurzraus.find(recs(), only, NOW, D, SUN) is not None)
check("Regen in der Lücke sperrt",
      kurzraus.find(recs({12: {"precipitation": 0.6, "condition": "rain", "icon": "rain"}}), only, NOW, D, SUN) is None)
check("Regen in einer anderen Stunde sperrt nicht",
      kurzraus.find(recs({14: {"precipitation": 0.6, "condition": "rain"}}), only, NOW, D, SUN) is not None)
check("Regenrisiko 40 % sperrt", kurzraus.find(recs({12: {"precipitation_probability": 40}}), only, NOW, D, SUN) is None)
check("Böen 60 km/h sperren", kurzraus.find(recs({12: {"wind_gust_speed": 60}}), only, NOW, D, SUN) is None)
check("−5 °C sperrt (zu kalt)", kurzraus.find(recs({12: {"temperature": -5.0}}), only, NOW, D, SUN) is None)
check("30 °C sperrt (zu heiß)", kurzraus.find(recs({12: {"temperature": 30.0}}), only, NOW, D, SUN) is None)
check("Glätte bis 11:15 sperrt", kurzraus.find(recs(), only, NOW, D, SUN, icy_until=at(11, 15)) is None)
check("Glätte, die vor der Lücke endet, sperrt nicht", kurzraus.find(recs(), only, NOW, D, SUN, icy_until=at(10, 30)) is not None)
dark = [ev(at(15, 45), at(16, 15)), ev(at(17), at(18))]
check("nach Sonnenuntergang (16:34) keine Karte", kurzraus.find(recs(), dark, NOW, D, SUN) is None)
dusk = [ev(at(15, 45), at(16, 10)), ev(at(16, 30), at(18))]
check("Lücke bis 16:30 (vor Sonnenuntergang) gilt, Hinweis „hell bis 16:34“",
      "hell bis 16:34" in (kurzraus.find(recs(), dusk, NOW, D, SUN) or {}).get("why", ""))
check("ohne Vorhersage keine Karte", kurzraus.find([], EV, NOW, D, SUN) is None)
check("ohne Sonnenzeiten keine Karte", kurzraus.find(recs(), EV, NOW, D, None) is None)
check("Minuszeichen bei Frost: „−2° · trocken“",
      kurzraus.find(recs({12: {"temperature": -2.0}}), only, NOW, D, SUN)["why"].startswith("−2° · trocken"))

# ---- Heute: nur, was noch kommt ---------------------------------------------------------------------------------
res = kurzraus.find(recs(), EV, at(9, 20), D, SUN)
check("läuft schon: „jetzt bis 9:45“", res and res["text"] == "Kurz raus jetzt bis 9:45")
res = kurzraus.find(recs(), EV, at(9, 30), D, SUN)
check("nur noch 15 min: die nächste Lücke (11–11:30)", res and res["span"] == "11–11:30")
res = kurzraus.find(recs(), EV, at(11, 20), D, SUN)
check("nach der letzten Lücke: nichts", res is None)
res = kurzraus.find(recs(), EV, at(10, 0), D, SUN)
check("mitten im Termin: nächste Lücke", res and res["span"] == "11–11:30")
check("Gegenprobe: jede Lücke von gestern ignoriert (Fokustag morgen)",
      kurzraus.find(recs(), [ev(at(8, d=D + timedelta(days=1)), at(9, d=D + timedelta(days=1))),
                             ev(at(10, d=D + timedelta(days=1)), at(11, d=D + timedelta(days=1)))],
                    at(20), D + timedelta(days=1), (at(8, 1, D + timedelta(days=1)), at(16, 33, D + timedelta(days=1))))["span"] == "9–10")

# ---- Lauf-Fenster ----------------------------------------------------------------------------------------------
run_over = {"start": at(8, 30), "end": at(11, 15)}
check("Lauf-Fenster deckt die Lücke ganz ab: keine Kurz-raus-Karte", kurzraus.find(recs(), EV, NOW, D, SUN, run=run_over)["span"] == "11–11:30")
check("Gegenprobe: Lauf-Fenster deckt eine andere Zeit ab", kurzraus.find(recs(), EV, NOW, D, SUN, run={"start": at(14), "end": at(16)})["span"] == "9–9:45")

# ---- Cache-Grenzen ---------------------------------------------------------------------------------------------
res = kurzraus.find(recs(), EV, NOW, D, SUN)
check("Grenzen: 15 min vor Beginn und letzter brauchbarer Start", kurzraus.boundaries(res) == [at(8, 45), at(9, 25)])
check("keine Grenzen ohne Karte", kurzraus.boundaries(None) == [])

# ---- Ende zu Ende mit dem echten Plugin --------------------------------------------------------------------------
def render(env, time, extra=()):
    e = dict(os.environ, **env)
    out = subprocess.run([sys.executable, str(ROOT / "dev" / "render.py"), "tagesdashboard", "--time", time,
                          "--scenario", "trocken", "--sizes", "800x480", "--html", "--out", "/tmp/kurzraus_test", *extra],
                         capture_output=True, text=True, env=e)
    html = next(Path("/tmp/kurzraus_test").glob(f"*{time[11:13]}{time[14:16]}_800x480.html"), None)
    return out, (html.read_text(encoding="utf-8") if html else "")


import shutil  # noqa: E402
shutil.rmtree("/tmp/kurzraus_test", ignore_errors=True)
out, html = render({"DEV_PROTO": "pause"}, "2026-11-10 08:30")
check("Plugin: Karte „Kurz raus 9–9:45“", "Kurz raus 9–9:45" in html and "kurz-card" in html)
shutil.rmtree("/tmp/kurzraus_test", ignore_errors=True)
out, html = render({"DEV_PROTO": "pause"}, "2026-11-10 08:30", ["--set", "kurzEnabled=false"])
check("Plugin: Schalter aus → keine Karte", "Kurz raus" not in html)
shutil.rmtree("/tmp/kurzraus_test", ignore_errors=True)
out, html = render({}, "2026-11-10 08:30")
check("Plugin: Gegenprobe ohne Lücke (Standardtermine) → keine Karte", "Kurz raus" not in html)
shutil.rmtree("/tmp/kurzraus_test", ignore_errors=True)
out, html = render({"DEV_PROTO": "pause"}, "2026-11-10 20:30")
check("Plugin: abends für morgen → Termine von morgen haben keine Lücke, keine Karte", "Kurz raus" not in html)

print("ALLES OK" if not FAILED else f"{len(FAILED)} FEHLER: {FAILED}")
sys.exit(1 if FAILED else 0)
