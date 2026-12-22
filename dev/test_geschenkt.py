"""Geschenkte Minuten (seit 1.115) ohne Rendern: Schwellen, Reserve, Ausfall, Rückfall.
Aufruf: python dev/test_geschenkt.py"""
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tagesdashboard"))
import geschenkt  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
DEP = datetime(2026, 11, 10, 8, 4, tzinfo=TZ)
NOW = datetime(2026, 11, 10, 7, 30, tzinfo=TZ)
fails = []


def check(name, cond):
    print(("ok    " if cond else "FEHLER"), name)
    if not cond:
        fails.append(name)


def tr(delay, state="late"):
    return {"state": state, "delay": delay}


# Rad 12 min + 5 min Puffer: planmäßig los 7:47
h = geschenkt.hint(tr(14), DEP, 12, NOW)
check("+14: Los 7:58 statt 7:47", h and geschenkt.hm(h["go"]) == "7:58" and geschenkt.hm(h["was"]) == "7:47")
check("+14: 11 min geschenkt (3 min Reserve)", h and h["gift"] == 11)
check("Text", h and geschenkt.text(h) == "Los erst 7:58 statt 7:47")
check("+5: zu wenig Verspätung, nichts", geschenkt.hint(tr(5, "slight"), DEP, 12, NOW) is None)
check("+6: gerade genug (3 min)", (geschenkt.hint(tr(6), DEP, 12, NOW) or {}).get("gift") == 3)
check("Gegenprobe: ohne Reserve wären es 6", geschenkt.SAFETY == 3)
check("pünktlich: nichts", geschenkt.hint(tr(0, "ok"), DEP, 12, NOW) is None)
check("Ausfall: nichts", geschenkt.hint(tr(30, "cancelled"), DEP, 12, NOW) is None)
check("Teilausfall: nichts", geschenkt.hint(tr(30, "partial"), DEP, 12, NOW) is None)
check("abgefahren: nichts", geschenkt.hint(tr(14, "gone"), DEP, 12, NOW) is None)
check("ohne Weg: nichts", geschenkt.hint(tr(14), DEP, None, NOW) is None)
check("ohne Zug: nichts", geschenkt.hint(None, DEP, 12, NOW) is None)

late = datetime(2026, 11, 10, 7, 59, tzinfo=TZ)
h = geschenkt.hint(tr(14), DEP, 12, late)
check("Zeit zum Gehen erreicht: „Los jetzt“", h and h["now"] and geschenkt.text(h) == "Los jetzt · sonst 7:47")
over = datetime(2026, 11, 10, 8, 19, tzinfo=TZ)
check("Zug sollte schon weg sein: nichts", geschenkt.hint(tr(14), DEP, 12, over) is None)

# Zug holt auf: beim nächsten Zeichnen springt die Zeit zurück
h2 = geschenkt.hint(tr(8), DEP, 12, NOW)
check("holt auf +14 → +8: Los 7:52", h2 and geschenkt.hm(h2["go"]) == "7:52")
check("holt auf → +4: Hinweis weg", geschenkt.hint(tr(4, "slight"), DEP, 12, NOW) is None)

# Radweg ohne Standort
check("ohne Standort kein Radweg", geschenkt.bike_to_station("Bonn Hbf", (None, None), DEP, TZ) is None)
check("ohne Bahnhof kein Radweg", geschenkt.bike_to_station("", (50.7, 7.1), DEP, TZ) is None)

# Kalenderfahrt: anderer Puffer
h = geschenkt.hint(tr(20), DEP, 45, NOW, buffer=10)
check("Kalenderfahrt: Weg 45 + Puffer 10 → war 7:09, Los 7:26", h and geschenkt.hm(h["was"]) == "7:09" and geschenkt.hm(h["go"]) == "7:26")

print("\n%d Fehler" % len(fails))
sys.exit(1 if fails else 0)
