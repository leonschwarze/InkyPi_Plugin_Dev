"""Block „Was jetzt gilt“ der Plan-B-Karte (seit 1.103) ohne Rendern.

  python dev/test_planb_rechte.py

Prüft: Fernverkehr (ICE/IC/EC …) bekommt ab 20 min „Zugbindung aufgehoben“ (Ticket gilt in allen Fernzügen), Regionalverkehr
die Mobilitätsgarantie (IC/ICE ohne Aufpreis); unter 20 min kein Block; Ausfall zählt immer; geplante Sperrungen nie.
"""
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
inkypi_src = Path(os.environ.get("INKYPI_DIR", REPO.parent / "InkyPi")).resolve() / "src"
sys.path.insert(0, str(REPO / "dev"))
from render import link_plugins  # noqa: E402

link_plugins(inkypi_src)
sys.path.insert(0, str(inkypi_src))
sys.path.insert(0, str(REPO / "tagesdashboard"))

import planb  # noqa: E402

fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    print(("ok     " if ok else "FEHLER ") + name + ("" if ok else f": {got!r} != {want!r}"))
    if not ok:
        fails += 1


def train(label, delay=22, state="late"):
    return {"label": label, "state": state, "delay": delay, "arrival": {"delay": delay}, "alerts": []}


def text(block):
    return [pre + bold + post for pre, bold, post in block["lines"]]


check("Gattung: ICE ist Fernverkehr", planb.own_kind(train("ICE 316")), "long")
check("Gattung: IC, EC, RJX", [planb.own_kind(train(x)) for x in ("IC 2023", "EC 8", "RJX 62")], ["long"] * 3)
check("Gattung: RE, RB, S sind Regionalverkehr", [planb.own_kind(train(x)) for x in ("RE 5", "RB 48", "S 13")], ["regional"] * 3)
check("Gattung ohne Zugzeile: aus der Einstellung", planb.own_kind(None, {"cat": "ICE"}), "long")

fern = planb.rights(train("ICE 316"), None, None)
check("Fernverkehr +22: Zugbindung aufgehoben", text(fern), ["Zugbindung aufgehoben (ab 20 min)", "Ticket gilt in allen Fernzügen der Strecke"])
check("Fernverkehr: nie das Wort Mobilitätsgarantie", any("Mobilitätsgarantie" in t for t in text(fern)), False)
reg = planb.rights(train("RE 5"), None, None)
check("Regional +22: Mobilitätsgarantie", text(reg), ["Mobilitätsgarantie greift (ab 20 min)", "IC/ICE ohne Aufpreis nutzbar"])
check("genau 20 min zählt", planb.rights(train("RE 5", 20), None, None) is not None, True)
check("19 min: kein Block", planb.rights(train("RE 5", 19), None, None), None)
check("19 min Fernverkehr: kein Block", planb.rights(train("ICE 316", 19), None, None), None)
check("Ausfall Regional: Block mit „Zug fällt aus“", text(planb.rights(train("RE 5", 0, "cancelled"), None, None))[0],
      "Mobilitätsgarantie greift (Zug fällt aus)")
check("Ausfall Fernverkehr: Zugbindung aufgehoben", text(planb.rights(train("ICE 316", 0, "cancelled"), None, None))[0],
      "Zugbindung aufgehoben (Zug fällt aus)")
check("Lage-Prognose ≥ 20 min zählt (Zug selbst +0)", planb.rights(train("RE 5", 0, "ok"), {"expected": 25}, None) is not None, True)
check("Sperrung: nie ein Block (Baumaßnahmen sind ausgenommen)", planb.rights(train("RE 5", 0, "cancelled"), None, {"title": "x"}), None)
check("Hinweis „Zug nehmen“ nennt bei Fernverkehr die Zugbindung",
      planb.note_card("take", train("ICE 316", 12), None, 12, None, None, None, None)["lines"][-1], "Zugbindung erst ab 20 min")
check("Hinweis „Zug nehmen“ nennt bei Regionalverkehr die Garantie",
      planb.note_card("take", train("RE 5", 12), None, 12, None, None, None, None)["lines"][-1], "Garantie erst ab 20 min")

print("\nALLES OK" if not fails else f"\n{fails} FEHLER")
sys.exit(1 if fails else 0)
