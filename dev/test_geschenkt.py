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

# 1.117: „Los jetzt“ nur, solange der Zug noch sicher zu schaffen ist (Fehler aus 1.116: stand bis zur Abfahrt)
DEP7 = datetime(2026, 11, 10, 8, 4, tzinfo=TZ)   # +7 → fährt um 8:11
t738, t742 = datetime(2026, 11, 10, 7, 38, tzinfo=TZ), datetime(2026, 11, 10, 7, 42, tzinfo=TZ)
h = geschenkt.hint(tr(7), DEP7, 30, t738)
check("Weg 30 min, 7:38: noch zu schaffen → „Los jetzt“", h and h["now"])
check("Weg 30 min, 7:42: Ankunft 8:12 nach der Abfahrt 8:11 → gar kein Hinweis", geschenkt.hint(tr(7), DEP7, 30, t742) is None)
check("Grenze: 7:39 + 30 + 2 = 8:11 passt gerade noch", geschenkt.hint(tr(7), DEP7, 30, datetime(2026, 11, 10, 7, 39, tzinfo=TZ)) is not None)
check("Grenze: 7:40 + 30 + 2 = 8:12 zu spät", geschenkt.hint(tr(7), DEP7, 30, datetime(2026, 11, 10, 7, 40, tzinfo=TZ)) is None)
check("Rad 6 min: 8:03 noch ok, 8:04 nicht", geschenkt.hint(tr(7), DEP7, 6, datetime(2026, 11, 10, 8, 3, tzinfo=TZ)) is not None
      and geschenkt.hint(tr(7), DEP7, 6, datetime(2026, 11, 10, 8, 4, tzinfo=TZ)) is None)
check("Fußweg 8 min: 8:01 ok, 8:02 nicht", geschenkt.hint(tr(7), DEP7, 8, datetime(2026, 11, 10, 8, 1, tzinfo=TZ)) is not None
      and geschenkt.hint(tr(7), DEP7, 8, datetime(2026, 11, 10, 8, 2, tzinfo=TZ)) is None)
check("vor der verschobenen Zeit nie betroffen", geschenkt.hint(tr(7), DEP7, 30, datetime(2026, 11, 10, 7, 20, tzinfo=TZ))["now"] is False)

# ---- Rad im Regelfall, bei Regen zu Fuß (Leons Wunsch 22.12.) ----
from datetime import timedelta as _td  # noqa: E402
import anfahrt  # noqa: E402

HOME, STATION = (50.7374, 7.0982), (50.7320, 7.0970)
geschenkt._WEG.clear()


def rec(h, mm=0.0, cond="dry", p=0):
    return {"dt": datetime(2026, 11, 10, h, 0, tzinfo=TZ), "precipitation": mm, "condition": cond, "icon": cond,
            "precipitation_probability": p, "temperature": 8, "wind_gust_speed": 10}


anfahrt.resolve = lambda sess, text, cfg: STATION
anfahrt._session = lambda s: object()
anfahrt.bike_minutes = lambda sess, a, b, arrive, tz: (6, False)
anfahrt._plan = lambda sess, params: {"direct": [{"duration": 480, "legs": [{"mode": "WALK"}]}]}
dry = [rec(h) for h in (7, 8, 9)]
wet = [rec(7), rec(8, 1.2, "rain", 90), rec(9)]
check("trocken: Rad 6 min", geschenkt.to_station("Bonn Hbf", HOME, DEP, TZ, NOW, dry)[:2] == (6, "Rad"))
got = geschenkt.to_station("Bonn Hbf", HOME, DEP, TZ, NOW, wet)
check("Regen: zu Fuß 8 min (Transitous)", got[:2] == (8, "zu Fuß"))
check("Regenrisiko 40 % reicht auch", geschenkt.to_station("Bonn Hbf", HOME, DEP, TZ, NOW, [rec(8, 0, "dry", 40)])[1] == "zu Fuß")
check("ohne Vorhersage: Rad", geschenkt.to_station("Bonn Hbf", HOME, DEP, TZ, NOW, [])[1] == "Rad")
anfahrt._plan = lambda sess, params: {"direct": [{"duration": 50 * 60, "legs": [{"mode": "WALK"}]}]}
geschenkt._WEG.clear()
geschenkt.reise.walk_minutes = lambda *a, **k: (21, False)
got = geschenkt.to_station("Bonn Hbf", HOME, DEP, TZ, NOW, wet)
check("Regen, Fußweg 50 min zu lang: ÖPNV-Weg", got[:2] == (21, "ÖPNV"))
def boom(*a, **k):
    raise RuntimeError("aus")
anfahrt._plan = boom
geschenkt._WEG.clear()
got = geschenkt.to_station("Bonn Hbf", HOME, DEP, TZ, NOW, wet)
check("Auskunft aus: Fußweg aus der Luftlinie, geschätzt", got[1] == "zu Fuß" and got[2] is True)
h = geschenkt.hint(tr(14), DEP, 8, NOW, how="zu Fuß")
check("Text nennt abweichende Art", geschenkt.text(h).endswith("· zu Fuß"))
check("Rad bleibt unerwähnt", "·" not in geschenkt.text(geschenkt.hint(tr(14), DEP, 8, NOW)))

print("\n%d Fehler" % len(fails))
sys.exit(1 if fails else 0)
