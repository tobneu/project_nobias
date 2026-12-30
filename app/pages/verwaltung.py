"""Verwaltung des Value Tests unter /verwaltung: Auswertung, Links, Texte und Fragen, Export.

Zugang nur mit dem Passwort aus der Umgebungsvariable MERITME_ADMIN_PASSWORT. Ist sie leer, bleibt die Seite zu.
"""
import hmac
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import streamlit as st

sys.path.append(str(Path(__file__).resolve().parents[1]))
import umfrage_db as db  # noqa: E402
from bausteine import LOGO_PATH, LOGO_SVG, fusszeile, stil_laden  # noqa: E402
from umfrage_auswertung import (PRUEFFALL, als_csv, anforderungen_haeufigkeit, kennzahlen,  # noqa: E402
                                teilnahmen_tabelle)

st.set_page_config(page_title="meritme · Verwaltung", layout="wide",
                   page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else None)
stil_laden()
fusszeile()
st.markdown(f'<div class="logo">{LOGO_SVG}<span>meritme</span></div>', unsafe_allow_html=True)
st.title("Verwaltung Value Test")


# =========================================================================================== Zugang

passwort = os.environ.get("MERITME_ADMIN_PASSWORT", "")
if not passwort:
    st.error("Kein Passwort gesetzt. Bitte die Umgebungsvariable MERITME_ADMIN_PASSWORT setzen.")
    st.stop()
if not st.session_state.get("angemeldet"):
    with st.form("anmeldung"):
        eingabe = st.text_input("Passwort", type="password")
        if st.form_submit_button("Anmelden", type="primary"):
            if hmac.compare_digest(eingabe.encode(), passwort.encode()):
                st.session_state["angemeldet"] = True
                st.rerun()
            time.sleep(1)                                # bremst Durchprobieren
            st.error("Das Passwort stimmt nicht.")
    st.stop()

if "MERITME_DB" in os.environ and not os.path.ismount(db.pfad().parent):
    st.warning(f"Unter {db.pfad().parent} ist kein dauerhafter Speicher eingehängt. Beim nächsten Deploy sind alle "
               "Antworten weg. Bitte zuerst in Coolify ein Volume anlegen.")

url = urlsplit(st.context.url)
SURVEY_URL = f"{url.scheme}://{url.netloc}/survey"
auswertung, links, inhalte, export = st.tabs(["Auswertung", "Links", "Texte und Fragen", "Export und Löschen"])
tabelle = teilnahmen_tabelle()


# =========================================================================================== Auswertung

with auswertung:
    st.caption("Nur abgeschickte Tests, ohne Team. Beim Prüffall zählen nur Einstufungen, die ihr bestätigt habt. "
               "Ziel 2: mindestens zwei Drittel erkannt und 80 % der Aufgaben ohne Hilfe gelöst.")
    st.dataframe(kennzahlen(tabelle), hide_index=True)
    st.subheader("Wichtigste Anforderungen")
    st.caption("Wie oft jede Anforderung unter die drei wichtigsten gewählt wurde. Ebenfalls nur abgeschickt, ohne Team.")
    st.dataframe(anforderungen_haeufigkeit(tabelle), hide_index=True)
    st.subheader("Prüffall einstufen")
    st.caption(f"A: {PRUEFFALL} nicht gewählt, ETL-Lücke genannt · B: gewählt, Lücke genannt · C: gewählt, Lücke nicht "
               "genannt · D: nicht gewählt, anderer Grund. A und B gelten als erkannt. Der Vorschlag sucht nur nach "
               "Stichwörtern, „ETL passt gut“ zählt dabei fälschlich als genannt.")
    mit_team = st.checkbox("Teamvorschau anzeigen")
    faelle = tabelle[tabelle["prueffall_vorschlag"].notna()] if "prueffall_vorschlag" in tabelle else tabelle.head(0)
    if not mit_team and not faelle.empty:
        faelle = faelle[~faelle["gruppe"].isin(db.NICHT_GEWERTET)]
    if faelle.empty:
        st.info("Noch keine Antworten.")
    for _, z in faelle.iterrows():
        with st.container(border=True):
            links_spalte, rechts_spalte = st.columns([4, 1.4])
            with links_spalte:
                st.caption(f"{z['kuerzel'] or 'Gruppenlink'} · {db.GRUPPEN[z['gruppe']]} · Variante {z['variante']} · "
                           + ("abgeschickt" if z["abgeschickt"] else f"offen bei {z['schritt']}"))
                st.text("Anforderungen: " + ", ".join(f for f in z["anforderungen.anforderungen"] if f)
                        + (f" · fehlt: {z['anforderungen.fehlt']}" if z.get("anforderungen.fehlt") else ""))
                st.text("Eingeladen: " + (", ".join(z["prueffall.eingeladen"]) or "niemand"))
                st.text("Begründung: " + z["prueffall.begruendung"])
            bestaetigt = z["prueffall_bestaetigt"]
            wahl = rechts_spalte.radio(f"Vorschlag {z['prueffall_vorschlag']}", list("ABCD"), horizontal=True,
                                       index="ABCD".index(bestaetigt or z["prueffall_vorschlag"]),
                                       key=f"fall_{z['code']}")
            if rechts_spalte.button("Bestätigt, ändern" if bestaetigt else "Bestätigen", key=f"ok_{z['code']}"):
                db.bestaetige_einstufung(z["code"], wahl)
                st.rerun()


# =========================================================================================== Links

with links:
    st.subheader("Gruppenlinks")
    st.caption("Zum Weiterleiten an mehrere Personen. Fortsetzen geht nur im selben Browser. Der Teamlink zählt nicht.")
    for gruppe in ("hr", "student", "team"):
        st.markdown(f"**{db.GRUPPEN[gruppe]}**")
        st.code(f"{SURVEY_URL}?group={gruppe}", language=None)
    st.subheader("Persönliche Links")
    st.caption("Ein Link pro Person, nur einmal abschickbar und auf jedem Gerät fortsetzbar. Bitte nur Kürzel wie "
               "HR-03 verwenden, keine Namen.")
    with st.form("neue_links", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        gruppe = c1.selectbox("Gruppe", ["hr", "student", "team"], format_func=db.GRUPPEN.get)
        variante = c2.selectbox("Variante (nur für das Team wählbar)", [None, "A", "B"],
                                format_func=lambda v: "automatisch" if v is None else f"{v}: {db.VARIANTEN[v]}")
        kuerzel = c3.text_area("Kürzel, eines pro Zeile", placeholder="HR-01\nHR-02")
        if st.form_submit_button("Links erstellen", type="primary"):
            liste = [k.strip() for k in kuerzel.splitlines() if k.strip()]
            try:
                neu = db.erstelle_links(gruppe, liste, variante)
                if neu:
                    st.success(f"{len(neu)} Links erstellt.")
                else:
                    st.error("Bitte mindestens ein Kürzel eingeben.")
            except ValueError as fehler:
                st.error(str(fehler))
    persoenlich = [p for p in db.alle("teilnahmen") if p["art"] == "persönlich"]
    if persoenlich:
        st.dataframe(pd.DataFrame([{
            "Kürzel": p["kuerzel"], "Gruppe": db.GRUPPEN[p["gruppe"]], "Variante": p["variante"] or "automatisch",
            "Status": "fertig" if p["abgeschickt"] else f"offen bei {p['schritt']}" if p["begonnen"] else "nicht begonnen",
            "Link": f"{SURVEY_URL}?code={p['code']}"} for p in persoenlich]), hide_index=True)


# =========================================================================================== Texte und Fragen

LANG = {"start_text", "einwilligung", "aufloesung_a", "aufloesung_b"}

with inhalte:
    version, inhalt = db.lade_inhalte()
    st.caption(f"Aktuell: Fassung {version}. Jede Speicherung legt eine neue Fassung an. Wer schon begonnen hat, "
               "behält seine. Ab dem ersten echten Link sollten nur noch Tippfehler korrigiert werden.")
    with st.form("inhalte"):
        st.subheader("Texte")
        texte = {k: st.text_area(k, v, height=240 if k in LANG else 80, key=f"t{version}_{k}")
                 for k, v in inhalt["texte"].items()}
        st.subheader("Verständnisfragen")
        st.caption("Antworten zeilenweise. Die richtigen Antworten müssen genau so in den Optionen stehen.")
        fragen = []
        for f in inhalt["verstaendnis"]:
            with st.container(border=True):
                key = f"v{version}_{f['id']}"
                neu_f = {"id": f["id"], "frage": st.text_input("Frage", f["frage"], key=key + "f")}
                a, b = st.columns(2)
                neu_f["optionen"] = [z.strip() for z in a.text_area("Optionen", "\n".join(f["optionen"]), height=160,
                                                                    key=key + "o").splitlines() if z.strip()]
                neu_f["richtig"] = [z.strip() for z in b.text_area("Richtig", "\n".join(f["richtig"]), height=160,
                                                                   key=key + "r").splitlines() if z.strip()]
                neu_f["hinweis"] = st.text_input("Hinweis", f["hinweis"], key=key + "h")
                neu_f["mehrfach"] = a.checkbox("Mehrfachauswahl", f["mehrfach"], key=key + "m")
                neu_f["aktiv"] = b.checkbox("Aktiv", f["aktiv"], key=key + "a")
                fragen.append(neu_f)
        st.subheader("Feedbackfragen")
        feedback = st.data_editor(pd.DataFrame(inhalt["feedback"]), num_rows="dynamic", hide_index=True,
                                  key=f"feedback{version}", column_config={
                                      "id": st.column_config.TextColumn("Kürzel", required=True),
                                      "frage": st.column_config.TextColumn("Frage", required=True, width="large"),
                                      "typ": st.column_config.SelectboxColumn("Art", required=True,
                                                                              options=["skala", "ja_nein", "text"]),
                                      "aktiv": st.column_config.CheckboxColumn("Aktiv", default=True)})
        st.subheader("Stichwörter für den Einstufungsvorschlag")
        woerter = st.text_area("Eines pro Zeile", "\n".join(inhalt["stichwoerter_prueffall"]), key=f"s{version}")
        notiz = st.text_input("Was wurde geändert?", key=f"notiz{version}")
        if st.form_submit_button("Als neue Fassung speichern", type="primary"):
            falsch = [f["id"] for f in fragen if not f["richtig"] or not set(f["richtig"]) <= set(f["optionen"])
                      or (len(f["richtig"]) > 1 and not f["mehrfach"]) or len(set(f["optionen"])) < len(f["optionen"])]
            if falsch:
                st.error("Optionen und richtige Antworten passen nicht zusammen: " + ", ".join(falsch))
            elif feedback["id"].duplicated().any():
                st.error("Die Kürzel der Feedbackfragen müssen eindeutig sein.")
            elif not notiz.strip():
                st.error("Bitte kurz notieren, was geändert wurde.")
            else:
                db.speichere_inhalte({"texte": texte, "verstaendnis": fragen,
                                      "feedback": feedback.to_dict("records"),
                                      "stichwoerter_prueffall": [w.strip() for w in woerter.splitlines() if w.strip()]},
                                     notiz.strip())
                st.rerun()
    st.subheader("Bisherige Fassungen")
    st.dataframe(pd.DataFrame(db.inhalt_versionen()), hide_index=True)
    if st.button("Startfassung aus dem Repo wiederherstellen"):
        db.speichere_inhalte(db.standard_inhalte(), "Startfassung aus dem Repo wiederhergestellt")
        st.rerun()


# =========================================================================================== Export und Löschen

with export:
    c1, c2, c3 = st.columns(3)
    c1.download_button("Antworten (CSV)", als_csv(tabelle), "meritme_antworten.csv", "text/csv")
    c2.download_button("Klick-Protokoll (CSV)", als_csv(pd.DataFrame(db.alle("ereignisse"))), "meritme_ereignisse.csv",
                       "text/csv")
    kontakte = db.alle("kontakte")
    c3.download_button(f"Kontakte (CSV, {len(kontakte)})", als_csv(pd.DataFrame(kontakte)), "meritme_kontakte.csv",
                       "text/csv")
    st.subheader("Personenbezug löschen")
    st.caption("Fällig am 28.02.2027. Löscht Kontakte, Kürzel und nicht begonnene Links und macht alle Links ungültig. "
               "Die Antworten bleiben. Namen in Freitexten und heruntergeladene Dateien müsst ihr selbst prüfen.")
    if st.text_input("Zum Bestätigen LÖSCHEN eintippen") == "LÖSCHEN" and st.button("Jetzt endgültig löschen"):
        st.success(f"Erledigt, {db.loesche_personenbezug()} Teilnahmen sind ohne Personenbezug.")
