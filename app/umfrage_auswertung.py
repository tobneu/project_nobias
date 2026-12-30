"""Auswertung des Value Tests: eine Zeile pro Teilnahme, dazu die beiden Kriterien aus Ziel 2. Ohne Streamlit."""
import json

import pandas as pd

import umfrage_db as db

PRUEFFALL, KONTROLLFALL = "#IT-9B4C", "#IT-C27E"


def teilnahmen_tabelle() -> pd.DataFrame:
    """Eine Zeile pro begonnener Teilnahme, alle Antworten als Spalten schritt.feld."""
    antworten: dict[str, dict] = {}
    for a in db.alle("antworten"):
        antworten.setdefault(a["code"], {})[f"{a['schritt']}.{a['feld']}"] = json.loads(a["wert"])
    zeilen = []
    for person in db.alle("teilnahmen"):
        if not person["begonnen"]:
            continue
        a = antworten.get(person["code"], {})
        zeile = {**person, **a}
        if "prueffall.eingeladen" in a:
            zeile["prueffall_eingeladen"] = PRUEFFALL in a["prueffall.eingeladen"]
        if "kontrollfall.eingeladen" in a:
            zeile["kontrollfall_eingeladen"] = KONTROLLFALL in a["kontrollfall.eingeladen"]
        aufgaben = [wert for feld, wert in a.items() if feld.startswith("verstaendnis.")]
        if aufgaben:
            zeile["verstaendnis_geloest"] = sum(w["richtig"] and not w["hinweis"] for w in aufgaben)
            zeile["verstaendnis_gesamt"] = len(aufgaben)
        zeilen.append(zeile)
    tabelle = pd.DataFrame(zeilen).astype(object)
    return tabelle.where(tabelle.notna(), None)          # leere Felder als None, NaN würde als „vorhanden“ zählen


def gewertete(tabelle: pd.DataFrame) -> pd.DataFrame:
    """Nur abgeschickte Tests, das Team zählt nicht mit."""
    return tabelle[tabelle["abgeschickt"].notna() & ~tabelle["gruppe"].isin(db.NICHT_GEWERTET)]


def anforderungen_haeufigkeit(tabelle: pd.DataFrame) -> pd.DataFrame:
    """Wie oft jede Anforderung zu den drei wichtigsten gewählt wurde, pro Gruppe."""
    if tabelle.empty or (g := gewertete(tabelle)).empty:
        return pd.DataFrame(columns=["Anforderung", "Gesamt"])
    wahl = g[["gruppe", "anforderungen.anforderungen"]].explode("anforderungen.anforderungen", ignore_index=True)
    zahlen = pd.crosstab(wahl["anforderungen.anforderungen"], wahl["gruppe"].map(db.GRUPPEN))
    zahlen.insert(0, "Gesamt", zahlen.sum(axis=1))
    return zahlen.sort_values("Gesamt", ascending=False, kind="stable").rename_axis("Anforderung").reset_index()


def antworten_lesbar(tabelle: pd.DataFrame) -> pd.DataFrame:
    """Die Antworten zum Prüffall zum Nachlesen, auch die vom Team."""
    if "prueffall.eingeladen" not in tabelle:
        return pd.DataFrame()
    g = tabelle[tabelle["prueffall.eingeladen"].notna()]
    return pd.DataFrame({
        "Wer": g["kuerzel"].fillna("Gruppenlink") + " · " + g["gruppe"].map(db.GRUPPEN),
        "Ansicht": g["variante"].map(db.VARIANTEN),
        "Eingeladen": g["prueffall.eingeladen"].map(lambda liste: ", ".join(liste) or "niemand"),
        "Prüffall eingeladen?": g["prueffall_eingeladen"].map({True: "ja", False: "nein"}),
        "Begründung": g["prueffall.begruendung"]})


def kennzahlen(tabelle: pd.DataFrame) -> pd.DataFrame:
    """Pro Gruppe und Variante, nur gewertete Tests."""
    spalten = ["Gruppe", "Variante", "Abgeschickt", "Prüffall eingeladen", "Kontrollfall eingeladen",
               "Aufgaben ohne Hilfe gelöst"]
    if tabelle.empty:
        return pd.DataFrame(columns=spalten)
    zeilen = []
    for (gruppe, variante), g in gewertete(tabelle).groupby(["gruppe", "variante"]):
        geloest, gesamt = (pd.to_numeric(g[s]).sum() if s in g else 0
                           for s in ("verstaendnis_geloest", "verstaendnis_gesamt"))
        zeilen.append([db.GRUPPEN[gruppe], db.VARIANTEN[variante], len(g),
                       f"{int(g['prueffall_eingeladen'].sum())} von {len(g)}",
                       f"{int(g['kontrollfall_eingeladen'].sum())} von {len(g)}",
                       f"{geloest / gesamt:.0%}" if gesamt else "–"])
    return pd.DataFrame(zeilen, columns=spalten)


def als_csv(tabelle: pd.DataFrame) -> bytes:
    """CSV für Excel. Freitext, der wie eine Formel beginnt, bekommt ein Hochkomma, damit Excel ihn nicht ausführt."""
    def zelle(wert):
        if isinstance(wert, (list, dict)):
            wert = json.dumps(wert, ensure_ascii=False)
        return "'" + wert if isinstance(wert, str) and wert.lstrip()[:1] in ("=", "+", "-", "@") else wert
    return tabelle.map(zelle).to_csv(index=False, sep=";").encode("utf-8-sig")
