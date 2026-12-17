"""
Simulierte Antworten der Timetables-API der Bahn (IRIS) für Bonn Hbf.

Szenarien (render.py --train ...):
  ok       pünktlich
  leicht   +3 Minuten
  spaet    +7 Minuten
  ausfall  fällt aus
  gleis    Gleiswechsel 1 -> 3, +2 Minuten
  kurz     endet vorzeitig in Köln Hbf, +12 Minuten (Düsseldorf entfällt)
  stoerung +9, Signalstörung (Freitext) und Grund, in Düsseldorf +13 mit Gleishinweis
  sev      Streckensperrung hinter Köln, Ersatzverkehr, Düsseldorf entfällt (drei Meldungen)
  ohnelive Sollfahrplan da, Änderungen nicht abrufbar
  down     Bahn-API gar nicht erreichbar
  mittel   +17 (seit 1.102: unter der Garantie, Plan B sagt „Zug nehmen“)
  stark    +22 (Plan B, seit 1.83); vorgaenger: RE 5 pünktlich, aber der Zug 7:34 (Linie RE 5) fährt mit +22
  strecke  (seit 1.84) RE 5 pünktlich, aber vier Züge davor und danach (RE 5, ICE, RE 1) hängen mit +18 bis +30:
           die Streckenlage ist „streckenweit“
  einzel   (seit 1.84) RE 5 selbst +22, dazu nur ein ICE um 7:19 mit +45, sonst alles pünktlich: Einzelfall
Der Grundverkehr (RE 1 6:34 und 7:50, RE 5 7:04, ICE 523 7:19, RE 1 8:34) steht in jedem Szenario im Sollfahrplan;
ohne Änderungen gelten schon abgefahrene Züge als pünktlich (Streckenlage, seit 1.84).

Im Sollfahrplan stehen um 8:04 bewusst zwei Züge (RE 5 und RB 48), damit die Suche
nach Linie geprüft wird, und der RE 5 der Gegenrichtung um 8:57. In Düsseldorf Hbf kommt
derselbe Zug um 8:58 an (gleiche Fahrt-ID); um 8:58 steht dort auch ein RE 5 der Gegenrichtung.
Meldungen: ein alter Verspätungsgrund hängt immer am Zug (darf nur bei Verspätung erscheinen),
dazu eine abgelaufene und eine inhaltsleere Meldung, die nie erscheinen dürfen.
"""

import os
import requests

SCENARIOS = ["ok", "leicht", "spaet", "ausfall", "gleis", "kurz", "stoerung", "sev", "ohnelive", "down", "stark", "vorgaenger",
             "strecke", "einzel", "mittel"]

NORD = "Brühl|Köln Süd|Köln Hbf|Köln Messe/Deutz|Düsseldorf Hbf|Düsseldorf Flughafen|Duisburg Hbf|Oberhausen Hbf|Wesel"


# Köln Hbf (seit 1.79, Kalenderfahrten): ICE 316 nach Bruxelles-Midi um 9:43, Gleis 5; „Bruxelles Midi“ kennt die
# Auskunft nicht (Ausland), wie in echt. Szenarien wie oben: ok, leicht, spaet, ausfall, gleis (andere = ok).
KOELN = "8000207"


def _rb48():
    """DEV_PROTO=reise-rb48 (seit 1.85): zusätzlich RB 48 (Linie 48) ab Bonn Hbf 8:54, an Köln Hbf 9:22."""
    return "reise-rb48" in os.environ.get("DEV_PROTO", "")


RB48_ID = "-7781-{d}0854"


class _Resp:
    def __init__(self, text, status=200):
        self.content = text.encode("utf-8")
        self.text = text
        self.status_code = status


def _rb48_bonn(d):
    if not _rb48():
        return ""
    return (f'<s id="{RB48_ID.format(d=d)}-9"><tl f="N" t="p" o="800337" c="RB" n="11437"/>\n'
            f' <dp pt="{d}0854" pp="2" l="48" ppth="Roisdorf|Brühl|Köln Hbf|Solingen Hbf|Wuppertal-Oberbarmen"/></s>\n')


def _folge_plan(d):
    """Folgezüge des RE 5 (seit 1.101), nur mit DEV_FOLGE, damit alle übrigen Bilder und Tests gleich bleiben."""
    if not os.environ.get("DEV_FOLGE"):
        return ""
    return (f'<s id="-6661-{d}0834-6"><tl f="N" t="p" o="X1" c="RE" n="10420"/>\n'
            f' <dp pt="{d}0834" pp="1" l="5" ppth="{NORD}"/></s>\n'
            f'<s id="-6662-{d}0904-6"><tl f="N" t="p" o="X1" c="RE" n="10422"/>\n'
            f' <dp pt="{d}0904" pp="1" l="5" ppth="{NORD}"/></s>\n'
            f'<s id="-6663-{d}0934-6"><tl f="N" t="p" o="X1" c="RE" n="10424"/>\n'
            f' <dp pt="{d}0934" pp="1" l="5" ppth="{NORD}"/></s>\n')


def _folge_changes(d):
    """DEV_FOLGE=ok: alle pünktlich; spaet: 8:34 +3, 9:04 +9; ausfall: 8:34 fällt aus."""
    mode = os.environ.get("DEV_FOLGE", "")
    if mode == "spaet":
        return (f'<s id="-6661-{d}0834-6" eva="8000044"><dp ct="{d}0837"/></s>\n'
                f'<s id="-6662-{d}0904-6" eva="8000044"><dp ct="{d}0913"/></s>\n')
    if mode == "ausfall":
        return f'<s id="-6661-{d}0834-6" eva="8000044"><dp cs="c"/></s>\n'
    return ""


def _plan(day):
    d = day.strftime("%y%m%d")
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<timetable station='Bonn Hbf'>
<s id="-5551-{d}0804-6"><tl f="N" t="p" o="X1" c="RE" n="10418"/>
 <ar pt="{d}0802" pp="1" l="5" ppth="Koblenz Hbf|Andernach|Remagen|Bonn-Bad Godesberg|Bonn UN Campus"/>
 <dp pt="{d}0804" pp="1" l="5" ppth="{NORD}"/></s>
<s id="-4441-{d}0734-6"><tl f="N" t="p" o="X1" c="RE" n="10416"/>
 <dp pt="{d}0734" pp="1" l="5" ppth="{NORD}"/></s>
<s id="-4301-{d}0634-6"><tl f="N" t="p" o="X1" c="RE" n="10100"/>
 <dp pt="{d}0634" pp="2" l="1" ppth="{NORD}"/></s>
<s id="-4311-{d}0704-6"><tl f="N" t="p" o="X1" c="RE" n="10414"/>
 <dp pt="{d}0704" pp="1" l="5" ppth="{NORD}"/></s>
<s id="-4321-{d}0719-7"><tl f="F" t="p" o="80" c="ICE" n="523"/>
 <dp pt="{d}0719" pp="4" l="" ppth="Köln Hbf|Düsseldorf Hbf|Duisburg Hbf|Dortmund Hbf"/></s>
<s id="-4331-{d}0750-6"><tl f="N" t="p" o="X1" c="RE" n="10102"/>
 <dp pt="{d}0750" pp="2" l="1" ppth="{NORD}"/></s>
<s id="-4341-{d}0834-6"><tl f="N" t="p" o="X1" c="RE" n="10104"/>
 <dp pt="{d}0834" pp="2" l="1" ppth="{NORD}"/></s>
<s id="-7771-{d}0804-9"><tl f="N" t="p" o="800337" c="RB" n="11433"/>
 <dp pt="{d}0804" pp="2" l="48" ppth="Roisdorf|Brühl|Köln Hbf|Solingen Hbf|Wuppertal-Oberbarmen"/></s>
{_folge_plan(d)}{_rb48_bonn(d)}<s id="-8881-{d}0857-6"><tl f="N" t="p" o="X1" c="RE" n="10421"/>
 <dp pt="{d}0857" pp="3" l="5" ppth="Bonn UN Campus|Bonn-Bad Godesberg|Remagen|Andernach|Koblenz Hbf"/></s>
</timetable>"""


def _rb48_koeln(d):
    if not _rb48():
        return ""
    return (f'<s id="{RB48_ID.format(d=d)}-12"><tl f="N" t="p" o="800337" c="RB" n="11437"/>\n'
            f' <ar pt="{d}0922" pp="9" l="48" ppth="Bonn Hbf|Roisdorf|Brühl"/>\n'
            f' <dp pt="{d}0924" pp="9" l="48" ppth="Solingen Hbf|Wuppertal-Oberbarmen"/></s>\n')


def _rb48_aenderung(d, scenario, ort):
    """Verspätung/Ausfall der RB 48 in Bonn (Abfahrt) bzw. Köln (Ankunft) je Szenario."""
    if not _rb48():
        return ""
    dp = {"leicht": f'ct="{d}0858"', "spaet": f'ct="{d}0919"', "gleis": f'ct="{d}0854" cp="3"',
          "ausfall": f'cs="c" clt="{d}0800"'}.get(scenario, "")
    ar = {"leicht": f'ct="{d}0926"', "spaet": f'ct="{d}0947"', "ausfall": 'cs="c"'}.get(scenario, "")
    if ort == "bonn":
        return f'<s id="{RB48_ID.format(d=d)}-9" eva="8000044"><dp {dp}/></s>\n'
    return f'<s id="{RB48_ID.format(d=d)}-12" eva="8000207"><ar {ar}/></s>\n'


def _plan_koeln(day):
    d = day.strftime("%y%m%d")
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<timetable station='Köln Hbf'>
{_rb48_koeln(d)}<s id="-3161-{d}0943-5"><tl f="F" t="p" o="80" c="ICE" n="316"/>
 <dp pt="{d}0943" pp="5" l="" ppth="Aachen Hbf|Liège-Guillemins|Bruxelles-Midi"/></s>
<s id="-2181-{d}0943-3"><tl f="N" t="p" o="X1" c="RE" n="10218"/>
 <dp pt="{d}0943" pp="8" l="1" ppth="Köln Messe/Deutz|Düsseldorf Hbf|Hamm(Westf)"/></s>
</timetable>"""


def _changes_koeln(day, scenario):
    d = day.strftime("%y%m%d")
    dp = {"leicht": f'ct="{d}0946"', "spaet": f'ct="{d}0953"', "gleis": f'ct="{d}0943" cp="6"',
          "ausfall": f'cs="c" clt="{d}0900"'}.get(scenario, "")
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<timetable station='Köln Hbf'>
{_rb48_aenderung(d, scenario, "koeln")}<s id="-3161-{d}0943-5"><dp {dp}/></s>
</timetable>"""


def _nachbarn(d, scenario):
    """Änderungen der Nachbarzüge (Streckenlage, seit 1.84)."""
    cts = {
        "vorgaenger": {"4441-0734": "0756"},
        "strecke": {"4311-0704": "0722", "4321-0719": "0749", "4441-0734": "0758", "4331-0750": "0810"},
        "einzel": {"4321-0719": "0804"},
    }.get(scenario, {})
    return "".join(f'<s id="-{k.split("-")[0]}-{d}{k.split("-")[1]}-{"7" if k.startswith("4321") else "6"}" eva="8000044">'
                   f'<dp ct="{d}{v}"/></s>\n' for k, v in cts.items())


def _changes(day, scenario):
    d = day.strftime("%y%m%d")
    dp = {
        "ok": "",
        "leicht": f'ct="{d}0807"',
        "spaet": f'ct="{d}0811"',
        "ausfall": f'cs="c" clt="{d}0640"',
        "gleis": f'ct="{d}0806" cp="3"',
        "kurz": f'ct="{d}0816" cpth="Brühl|Köln Süd|Köln Hbf"',
        "stoerung": f'ct="{d}0813"',
        "stark": f'ct="{d}0826"',
        "mittel": f'ct="{d}0821"',
        "einzel": f'ct="{d}0826"',
        "sev": f'cpth="Brühl|Köln Süd|Köln Hbf"',
    }.get(scenario, "")
    extra = {
        "stoerung": f'''<m id="r10" t="d" c="34" ts="{d}0750"/>
  <m id="r11" t="h" pr="2" cat="Störung" from="{d}0700" to="{d}1200" ts="{d}0745"
     ext="Zwischen Köln Hbf und Leverkusen Mitte kommt es wegen einer Signalstörung zu Verspätungen und einzelnen Teilausfällen. Bitte planen Sie mehr Zeit ein."/>''',
        "sev": f'''<m id="r20" t="h" pr="1" cat="Störung" from="{d}0600" to="{d}1400" ts="{d}0710"
     ext="Nach einem Notarzteinsatz ist die Strecke zwischen Köln Hbf und Düsseldorf Hbf gesperrt. Der RE 5 endet in Köln Hbf."/>
  <m id="r21" t="f" c="78" ts="{d}0712"/>
  <m id="r22" t="d" c="8" ts="{d}0705"/>''',
    }.get(scenario, "")
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<timetable station='Bonn Hbf' eva='8000044'>
{_rb48_aenderung(d, scenario, "bonn")}<s id="-7771-{d}0804-9" eva="8000044"><dp ct="{d}0809"/></s>
{_nachbarn(d, scenario)}{_folge_changes(d)}
<s id="-5551-{d}0804-6" eva="8000044">
  <m id="r2" t="h" pr="3" cat="Information" ts="{d}0500"/>
  <m id="r3" t="h" pr="2" cat="Bauarbeiten" from="{d}0000" to="{d}0600" ext="Nächtliche Bauarbeiten zwischen Bonn und Köln (abgelaufen)"/>
  <dp {dp}><m id="r1" t="d" c="43" ts="{d}0630"/>{extra}</dp></s>
</timetable>"""


def _plan_dus(day, hour):
    d = day.strftime("%y%m%d")
    if hour != "08":
        return "<timetable station='Düsseldorf Hbf'/>"
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<timetable station='Düsseldorf Hbf'>
<s id="-9991-{d}0745-3"><tl f="N" t="p" o="X1" c="RE" n="10417"/>
 <ar pt="{d}0858" pp="15" l="5" ppth="Wesel|Duisburg Hbf|Düsseldorf Flughafen"/>
 <dp pt="{d}0900" pp="15" l="5" ppth="Köln Messe/Deutz|Köln Hbf|Bonn Hbf|Koblenz Hbf"/></s>
<s id="-5551-{d}0804-14"><tl f="N" t="p" o="X1" c="RE" n="10418"/>
 <ar pt="{d}0858" pp="16" l="5" ppth="Bonn Hbf|Brühl|Köln Süd|Köln Hbf|Köln Messe/Deutz"/>
 <dp pt="{d}0900" pp="16" l="5" ppth="Duisburg Hbf|Oberhausen Hbf|Wesel"/></s>
</timetable>"""


def _changes_dus(day, scenario):
    d = day.strftime("%y%m%d")
    ar = {
        "leicht": f'ct="{d}0901"', "spaet": f'ct="{d}0906"', "ausfall": 'cs="c"',
        "gleis": f'ct="{d}0900"', "kurz": 'cs="c"', "sev": 'cs="c"', "stark": f'ct="{d}0920"', "mittel": f'ct="{d}0915"', "einzel": f'ct="{d}0920"',
        "stoerung": f'ct="{d}0911" cp="18"',
    }.get(scenario, "")
    extra = ""
    if scenario == "stoerung":
        extra = f'''<m id="r30" t="h" pr="3" cat="Bauarbeiten" from="{d}0500" to="{d}2300" ts="{d}0400"
     ext="Wegen Bauarbeiten ist Gleis 16 in Düsseldorf Hbf gesperrt. Ankunft heute an Gleis 18."/>'''
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<timetable station='Düsseldorf Hbf' eva='8000085'>
<s id="-9991-{d}0745-3" eva="8000085"><ar ct="{d}0904"/></s>
<s id="-5551-{d}0804-14" eva="8000085"><ar {ar}>{extra}<m id="r1" t="d" c="43" ts="{d}0630"/></ar></s>
</timetable>"""


def install(now, scenario):
    previous = requests.Session.get

    def fake_get(session, url, params=None, timeout=None, **kw):
        if "iris.noncd.db.de" in url or "apis.deutschebahn.com" in url:
            if scenario == "down" or (scenario == "ohnelive" and "/fchg/" in url):
                raise requests.ConnectionError("simulierter Ausfall der Bahn-API")
            if f"/{KOELN}" in url:  # Köln Hbf (Kalenderfahrten)
                if "/plan/" in url:
                    return _Resp(_plan_koeln(now.date()))
                if "/fchg/" in url:
                    return _Resp(_changes_koeln(now.date(), scenario))
            if "/station/" in url and "Bruxelles" in url:
                return _Resp("<stations/>")  # Ausland: unbekannt
            dus = "/8000085" in url
            # Siegburg/Bonn (Plan B, seit 1.88): eigene Lage, Standard ruhig; DEV_ALT=strecke: wie Bonn Hbf
            ksi = "/8005556" in url
            alt = os.environ.get("DEV_ALT", "ruhig") if ksi else None
            if "/plan/" in url:
                return _Resp(_plan_dus(now.date(), url.rstrip("/").rsplit("/", 1)[1]) if dus else _plan(now.date()))
            if "/fchg/" in url:
                if ksi:
                    return _Resp(_changes(now.date(), scenario if alt == "strecke" else "ok"))
                return _Resp(_changes_dus(now.date(), scenario) if dus else _changes(now.date(), scenario))
            if "/station/" in url:
                # gesuchten Bahnhof zurückgeben (Siegburg/Bonn mit Schrägstrich seit 1.86 für den Plan-B-QR-Code)
                name = url.rsplit("/station/", 1)[1]
                if name.lower().startswith("siegburg"):
                    return _Resp("<stations><station name='Siegburg/Bonn' eva='8005556' ds100='KSI'/></stations>")
                return _Resp("<stations><station name='Bonn Hbf' eva='8000044' ds100='KB'/></stations>")
            return _Resp("", 404)
        return previous(session, url, params=params, timeout=timeout, **kw)

    requests.Session.get = fake_get
