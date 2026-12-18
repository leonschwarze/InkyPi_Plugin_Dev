"""Ausführliches Protokoll (seit 1.105): Begründungen der Entscheidungen im Journal, wenn es in den Einstellungen
(Erweitert → „Ausführlich protokollieren“) eingeschaltet ist.

Ohne Schalter bleibt das Journal wie bisher. Die Zeilen beginnen mit „Warum“, damit sie sich mit
`journalctl -u inkypi.service | grep Warum` herausfiltern lassen. Es stehen nie Termintitel, Adressen oder
Namen darin, nur Entscheidungen und Zahlen."""

_ON = False


def set_on(on):
    global _ON
    _ON = bool(on)


def on():
    return _ON


def warum(log, text, *args):
    """Eine Begründungszeile, nur bei eingeschaltetem Schalter."""
    if _ON:
        log.info("Warum " + text, *args)
