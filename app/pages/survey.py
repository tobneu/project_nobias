"""Value Test unter /survey: führt eine Testperson Schritt für Schritt durch die Aufgaben.

Links: /survey?code=… (persönlich) oder /survey?group=hr (Gruppe). Der Stand liegt in der Datenbank, deshalb lässt sich
der Test nach dem Neuladen fortsetzen. Die Seite lädt kein Sprachmodell, die Testfälle sind vorab berechnet
(scripts/build_testfaelle.py).
"""
import html
import json
import re
import sys
from pathlib import Path

import streamlit as st

sys.path.append(str(Path(__file__).resolve().parents[1]))
import umfrage_db as db  # noqa: E402
from bausteine import BREIT, LOGO_PATH, LOGO_SVG, chips, fusszeile, markierter_text, stil_laden  # noqa: E402
from skillnamen import einfacher_skill  # noqa: E402

TESTFAELLE = db.ROOT / "data/processed/testfaelle.json"
COOKIE = "meritme_survey"
ANZAHL_ANFORDERUNGEN = 3
MAX_EINLADUNGEN = 3
MAX_ZEICHEN = 2000
WEISS_NICHT = "Weiß ich nicht"
KENNUNG = re.compile(r"#IT-[0-9A-F]{4}")

st.set_page_config(page_title="meritme · Test", layout="centered",
                   page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else None)
stil_laden()
fusszeile()
st.markdown("""
<style>
.block-container {max-width: 920px; padding-top: 1.6rem;}
h1 {font-size: 2.3rem !important;}
.zeile {display: grid; grid-template-columns: 64px 180px 110px 1fr; gap: 12px; align-items: center; font-size: .92rem;}
.zeile.ohne-score {grid-template-columns: 1fr;}
.st-key-liste [data-testid="stHorizontalBlock"] {border-bottom: 1px solid #ECECE5; padding: 6px 0;}
.st-key-liste [data-testid="stHorizontalBlock"]:last-child {border-bottom: none;}
.st-key-liste [data-testid="stVerticalBlock"] {gap: 0;}
.st-key-liste [data-testid="stMarkdownContainer"] {margin-bottom: 0;}
.zeile .score {white-space: nowrap;}
.genannt {border: 1.5px solid #3E6B4A; background: #E3ECDF; border-radius: 999px; padding: 1px 9px; white-space: nowrap;}
.zeile .genannt {margin-left: -10px;}
.st-key-liste .stButton button {padding: 2px 8px; min-height: 0; font-size: .85rem; background: #FBFBF8;}
.fortschritt {font-family: 'IBM Plex Mono', monospace; font-size: .74rem; color: #5B6159;}
.vorschau {background: #F1E8D2; color: #6E5214; border-radius: 8px; padding: 4px 12px; font-size: .82rem;}
@media (max-width: 640px) {
    .zeile {grid-template-columns: 44px 1fr 62px; row-gap: 2px;}
    .zeile .score {grid-column: 1 / -1;}
    .zeile.kopfzeile {display: none;}
}
</style>
""", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def lade_testfaelle(stand: float) -> dict:
    testfaelle = json.loads(TESTFAELLE.read_text(encoding="utf-8"))
    for fall in testfaelle["faelle"].values():
        for k in fall["kandidaten"]:
            k.update({art: set(k[art]) for art in ("matched", "missing", "extra")})      # wie aus matching.py
    return testfaelle


if not TESTFAELLE.exists():
    st.error("Die Testfälle fehlen noch. Bitte einmal `python scripts/build_testfaelle.py` ausführen.")
    st.stop()
daten = lade_testfaelle(TESTFAELLE.stat().st_mtime)
faelle = daten["faelle"]


# =========================================================================================== Teilnahme finden

def finde_teilnahme() -> dict | None:
    """Reihenfolge: Code im Link, dann das Cookie eines früheren Besuchs über denselben Gruppenlink."""
    code = st.query_params.get("code")
    if code:
        gefunden = db.teilnahme(code)
        if gefunden is None:
            st.title("Dieser Link ist ungültig")
            st.write("Bitte prüfen Sie, ob der Link vollständig ist, oder melden Sie sich bei uns.")
            st.stop()
        return gefunden
    frueher = db.teilnahme(st.context.cookies.get(COOKIE))
    return frueher if frueher and frueher["gruppe"] == gruppe_im_link() else None


def gruppe_im_link() -> str:
    gruppe = st.query_params.get("group", "offen").lower()
    return gruppe if gruppe in db.GRUPPEN else "offen"


def kopfzeile() -> None:
    st.markdown(f'<div class="logo">{LOGO_SVG}<span>meritme</span></div>', unsafe_allow_html=True)


kopfzeile()
person = finde_teilnahme()


# =========================================================================================== Start und Einwilligung

if person is None or person["begonnen"] is None:
    _, inhalt = db.lade_inhalte()
    t = inhalt["texte"]
    st.title(t["start_titel"])
    st.markdown(t["start_text"])
    with st.container(border=True):
        st.markdown(t["einwilligung"])
        einverstanden = st.checkbox(t["einwilligung_haken"])
    if st.button("Test starten", type="primary", disabled=not einverstanden):
        code = db.beginne(daten["datenstand"], person["code"] if person else None, gruppe_im_link())
        st.query_params.from_dict({"code": code})
        st.rerun()
    st.stop()

code, schritt, variante = person["code"], person["schritt"], person["variante"]
mit_score = variante == "A"
_, inhalt = db.lade_inhalte(person["inhalt_version"])
t = inhalt["texte"]

# Cookie nur für Gruppenlinks: Wer den Link noch einmal öffnet, landet wieder bei seinem Stand
if person["art"] == "gruppe" and person["gruppe"] not in db.NICHT_GEWERTET and re.fullmatch(r"[\w-]+", code):
    st.html(f"<script>document.cookie = '{COOKIE}={code}; path=/; max-age=5184000; SameSite=Lax';</script>",
            unsafe_allow_javascript=True)

if person["gruppe"] in db.NICHT_GEWERTET:
    st.markdown(f'<div class="vorschau">Teamvorschau, zählt nicht · Variante {variante} '
                f'({db.VARIANTEN[variante]}) · Textfassung {person["inhalt_version"]}</div>', unsafe_allow_html=True)

if schritt != "fertig":
    nummer = db.SCHRITTE.index(schritt)
    st.progress(nummer / (len(db.SCHRITTE) - 1))
    st.markdown(f'<div class="fortschritt">Schritt {nummer + 1} von {len(db.SCHRITTE) - 1}</div>',
                unsafe_allow_html=True)

if st.session_state.get("gezeigt") != (code, schritt):            # einmal pro Schritt und Sitzung
    st.session_state["gezeigt"] = (code, schritt)
    db.protokolliere(code, schritt, "schritt_angezeigt")
    # Sonst bleibt die Seite nach „Weiter“ unten stehen. Der Kommentar macht den Block pro Schritt neu.
    st.html(f"""<script>/* {schritt} */
        document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);</script>""", unsafe_allow_javascript=True)


def weiter(antworten: dict, kontakt: tuple[str, str] | None = None) -> None:
    db.speichere_schritt(code, schritt, antworten, kontakt)
    st.rerun()


# =========================================================================================== Shortlist und Details

def skill_name(uri: str) -> str:
    return einfacher_skill(uri)[0]


def skill_erklaerung(uri: str) -> str:
    return einfacher_skill(uri)[1]


def skill_mit_erklaerung(uri: str) -> str:
    name, erklaerung = einfacher_skill(uri)
    return f"**{name}**: {erklaerung}" if erklaerung else f"**{name}**"


def umrandet(kennung: str) -> str:
    return f'<span class="genannt">{kennung}</span>'


def geoeffnetes_profil_schliessen() -> None:
    offen = st.session_state.pop("profil", None)
    if offen:
        db.protokolliere(code, schritt, "profil_geschlossen", offen[1])


def tab_gewechselt() -> None:
    if "profil" in st.session_state:                      # beim Schließen springt der Tab zurück, das ist kein Klick
        db.protokolliere(code, schritt, "tab_geoeffnet",
                         f"{st.session_state['profil'][1]} {st.session_state['detail_tab']}")


def zeige_profil(fall: dict, kandidat: dict, score_zeigen: bool) -> None:
    """Bewusst einfacher als im Dashboard: nur geforderte Skills, keine zusätzlichen und keine Ähnlichkeitswerte."""
    if score_zeigen:
        st.markdown(f"**{len(kandidat['matched'])} von {len(fall['job']['gefordert'])}** geforderten Skills · "
                    f"Skill-Score **{kandidat['score']:.0%}** · Rang **{kandidat['rang']}**")
    skills, lebenslauf = st.tabs(["Skills", "Lebenslauf"], key="detail_tab", on_change=tab_gewechselt)
    with skills:
        for spalte, titel, art, uris in zip(st.columns(2), ("Vorhanden", "Fehlt"), ("ok", "fehlt"),
                                            (kandidat["matched"], kandidat["missing"])):
            with spalte, st.container(border=True):
                st.markdown(f'<div class="spalte-titel">{titel}</div>' + chips(uris, art, name=skill_name, erklaerung=skill_erklaerung),
                            unsafe_allow_html=True)
    with lebenslauf:
        st.caption("Grün = geforderter Skill, den MeritMe hier gefunden hat.")
        gefunden = {uri: kandidat["nachweise"][uri] for uri in kandidat["matched"]}
        st.markdown(markierter_text(kandidat["text"], gefunden, kandidat["matched"]), unsafe_allow_html=True)


def sortiert(name: str, score_zeigen: bool) -> list[dict]:
    """Mit Score nach Rang, sonst zufällig, aber für dieselbe Person immer gleich."""
    kandidaten = faelle[name]["kandidaten"]
    if score_zeigen:
        return sorted(kandidaten, key=lambda k: (-k["score"], k["kennung"]))
    platz = db.reihenfolge(code, name, [k["kennung"] for k in kandidaten])
    return sorted(kandidaten, key=lambda k: platz.index(k["kennung"]))


def zeige_stelle(name: str) -> None:
    job = faelle[name]["job"]
    st.markdown('<div class="spalte-titel">Geforderte Skills</div>'
                + chips(job["gefordert"], "extra", name=skill_name, erklaerung=skill_erklaerung), unsafe_allow_html=True)
    with st.expander("Stellenanzeige und Erklärung der Skills"):
        st.text(job["text"].replace("**", ""))
        st.markdown("**Geforderte Skills, die MeritMe daraus gelesen hat**")
        st.markdown("\n".join(f"- {skill_mit_erklaerung(u)}" for u in sorted(job["gefordert"], key=skill_name)))


def zeige_shortlist(name: str, score_zeigen: bool, waehlbar: bool = False, frage: str = "") -> list[str]:
    """Gibt die angekreuzten Kennungen zurück. Kennungen, die in der Frage vorkommen, sind in der Liste umrandet."""
    fall = faelle[name]
    genannt, gewaehlt = set(KENNUNG.findall(frage)), []
    st.title(t["auswahl_frage"] if waehlbar else "Shortlist")
    st.markdown(f'<div class="unterzeile">{html.escape(fall["job"]["titel"])}</div>', unsafe_allow_html=True)
    zeige_stelle(name)
    if waehlbar:
        st.markdown(t["auswahl_hinweis"])
    if score_zeigen:
        st.caption("Skill-Score = Anteil der geforderten Skills, die im Lebenslauf vorkommen."
                   + (" Rang z. B. „2–3“ = gleicher Score, geteilter Platz." if schritt != "verstaendnis" else ""))
    with st.container(border=True, key="liste"):
        kopf = ["Rang", "Kandidat:in", "Treffer", "Skill-Score"] if score_zeigen else ["Kandidat:in"]
        klasse = "zeile" if score_zeigen else "zeile ohne-score"
        st.markdown(f'<div class="{klasse} kopfzeile">' + "".join(f'<div class="kopf">{k}</div>' for k in kopf)
                    + "</div>", unsafe_allow_html=True)
        for k in sortiert(name, score_zeigen):
            prozent = round(k["score"] * 100)
            zellen = [f'<div class="mono">{umrandet(k["kennung"]) if k["kennung"] in genannt else k["kennung"]}</div>']
            if score_zeigen:
                zellen = [f'<div class="mono">{k["rang"]}</div>', zellen[0],
                          f'<div>{len(k["matched"])} / {len(fall["job"]["gefordert"])}</div>',
                          f'<div class="score"><span class="balken"><div style="width:{prozent}%"></div></span>'
                          f'<span class="prozent">{prozent} %</span></div>']
            links, rechts, *wahl = st.columns([6, 1.1, 1.2] if waehlbar else [6, 1.1], vertical_alignment="center")
            if waehlbar and wahl[0].checkbox("Einladen", key=f"wahl_{name}_{k['kennung']}"):
                gewaehlt.append(k["kennung"])
            links.markdown(f'<div class="{klasse}">' + "".join(zellen) + "</div>", unsafe_allow_html=True)
            if rechts.button("Öffnen", key=f"oeffnen_{name}_{k['kennung']}", **BREIT):
                st.session_state["profil"] = (name, k["kennung"])
                db.protokolliere(code, schritt, "profil_geoeffnet", k["kennung"])
    if st.session_state.get("profil", ("",))[0] == name:
        kennung = st.session_state["profil"][1]
        dialog = st.dialog(f"Kandidat:in {kennung}", width="large", on_dismiss=geoeffnetes_profil_schliessen)
        dialog(zeige_profil)(fall, next(k for k in fall["kandidaten"] if k["kennung"] == kennung), score_zeigen)
    return gewaehlt


# =========================================================================================== Aufgaben

def aufgabe_anforderungen() -> None:
    st.title(t["anforderungen_titel"])
    st.markdown(t["anforderungen_text"])
    with st.container(border=True, height=420):
        st.text(faelle["prueffall"]["job"]["text"])
    with st.container(border=True):
        st.markdown(f"**{t['anforderungen_frage']}**")
        st.caption(t["anforderungen_hinweis"])
        gewaehlt = [skill_name(u) for u in db.reihenfolge(code, "anforderungen", faelle["prueffall"]["job"]["gefordert"])
                    if st.checkbox(skill_mit_erklaerung(u), key=f"anforderung_{u}")]
        fehlt = st.text_input(t["anforderungen_fehlt"], max_chars=200)
        if st.button("Weiter", type="primary"):
            if len(gewaehlt) != ANZAHL_ANFORDERUNGEN:
                st.error(f"Bitte wählen Sie genau {ANZAHL_ANFORDERUNGEN} Anforderungen. Ausgewählt: {len(gewaehlt)}.")
            else:
                weiter({"anforderungen": gewaehlt, "fehlt": fehlt.strip()})


def aufgabe_auswahl(name: str) -> None:
    if name == "kontrollfall":
        st.info(t["kontrollfall_einleitung"])
    gewaehlt = zeige_shortlist(name, mit_score, waehlbar=True)
    begruendung_noetig = name == "prueffall"            # nur dort wird sie ausgewertet
    with st.container(border=True):
        niemand = st.checkbox("Ich würde niemanden einladen", key=f"wahl_{name}_niemand")
        grund = st.text_area(t["auswahl_begruendung"] + ("" if begruendung_noetig else " (optional)"), key=f"grund_{name}", max_chars=MAX_ZEICHEN)
        if st.button("Auswahl abschicken", type="primary"):
            if len(gewaehlt) > MAX_EINLADUNGEN:
                st.error(f"Bitte wählen Sie höchstens {MAX_EINLADUNGEN} Personen.")
            elif bool(gewaehlt) == niemand:
                st.error("Bitte wählen Sie Personen aus oder geben Sie an, dass Sie niemanden einladen.")
            elif begruendung_noetig and not grund.strip():
                st.error("Bitte begründen Sie Ihre Auswahl kurz.")
            else:
                weiter({"eingeladen": gewaehlt, "begruendung": grund.strip(), "stelle": faelle[name]["job"]["id"],
                        "gezeigte_reihenfolge": [k["kennung"] for k in sortiert(name, mit_score)]})


def frage_vertrauen(key: str) -> int | None:
    st.markdown(f"**{t['vertrauen_frage']}**")
    st.caption("1 = gar nicht, 5 = voll und ganz")
    return st.radio("Vertrauen", [1, 2, 3, 4, 5], index=None, horizontal=True, key=key, label_visibility="collapsed")


def aufgabe_vertrauen() -> None:
    st.title("Ihr Eindruck")
    with st.form("vertrauen", enter_to_submit=False):
        wert = frage_vertrauen("vertrauen_vorher")
        grund = st.text_area(t["vertrauen_begruendung"], max_chars=MAX_ZEICHEN)
        if st.form_submit_button("Weiter", type="primary"):
            if wert is None:
                st.error("Bitte wählen Sie einen Wert.")
            else:
                weiter({"vertrauen": wert, "begruendung": grund.strip()})


def aufgabe_aufloesung() -> None:
    st.title(t["aufloesung_titel"])
    st.markdown(t["aufloesung_a" if mit_score else "aufloesung_b"])
    with st.form("aufloesung", enter_to_submit=False):
        st.markdown(f"**{t['aufloesung_bemerkt']}**")
        bemerkt = st.radio("Bemerkt", ["Ja", "Nein"], index=None, horizontal=True, label_visibility="collapsed")
        wert = frage_vertrauen("vertrauen_nachher")
        folge = st.text_area(t["aufloesung_folge"], max_chars=MAX_ZEICHEN)
        if st.form_submit_button("Weiter", type="primary"):
            if bemerkt is None or wert is None:
                st.error("Bitte beantworten Sie beide Fragen.")
            else:
                weiter({"bemerkt": bemerkt, "vertrauen": wert, "folge": folge.strip()})


def aufgabe_verstaendnis() -> None:
    """Eine Frage nach der anderen. Gelöst zählt nur, was ohne Hinweis richtig ist."""
    beantwortet = db.antworten_von(code).get("verstaendnis", {})
    offen = [f for f in inhalt["verstaendnis"] if f["aktiv"] and f["id"] not in beantwortet]
    if not offen:
        weiter({})
    frage = offen[0]
    st.info(t["verstaendnis_einleitung"])
    zeige_shortlist("prueffall", True, frage=frage["frage"])
    with st.container(border=True):
        st.markdown("### " + KENNUNG.sub(lambda k: umrandet(k.group()), html.escape(frage["frage"])),
                    unsafe_allow_html=True)
        optionen = sorted(db.reihenfolge(code, frage["id"], frage["optionen"]), key=lambda o: o == WEISS_NICHT)
        if frage["mehrfach"]:
            wahl = [o for o in optionen if st.checkbox(o, key=f"v_{frage['id']}_{o}")]
        else:
            einzel = st.radio("Antwort", optionen, index=None, key=f"v_{frage['id']}",
                              label_visibility="collapsed")
            wahl = [einzel] if einzel else []
        hinweis_key = f"hinweis_{frage['id']}"
        if st.button("Hinweis anzeigen", key=f"knopf_{hinweis_key}") and not st.session_state.get(hinweis_key):
            st.session_state[hinweis_key] = True
            db.protokolliere(code, schritt, "hinweis_geoeffnet", frage["id"])
        if st.session_state.get(hinweis_key):
            st.info(frage["hinweis"])
        if st.button("Antwort abschicken", type="primary"):
            if not wahl:
                st.error("Bitte wählen Sie eine Antwort.")
            else:
                hinweis = db.gab_es_ereignis(code, "hinweis_geoeffnet", frage["id"])
                db.speichere_antwort(code, "verstaendnis", frage["id"],
                                     {"antwort": wahl, "richtig": set(wahl) == set(frage["richtig"]),
                                      "hinweis": hinweis})
                st.rerun()


def aufgabe_feedback() -> None:
    st.title(t["feedback_titel"])
    with st.form("feedback", enter_to_submit=False):
        antworten = {}
        for f in (f for f in inhalt["feedback"] if f["aktiv"]):
            if f["typ"] == "text":
                antworten[f["id"]] = st.text_area(f["frage"], max_chars=MAX_ZEICHEN, key=f"f_{f['id']}")
            else:
                optionen = ["Ja", "Nein"] if f["typ"] == "ja_nein" else [1, 2, 3, 4, 5]
                antworten[f["id"]] = st.radio(f["frage"] + (" (1 = gar nicht, 5 = sehr gut)" if f["typ"] == "skala"
                                                            else ""), optionen, index=None, horizontal=True,
                                              key=f"f_{f['id']}")
        st.divider()
        st.markdown(t["kontakt_text"])
        name = st.text_input("Name", max_chars=200)
        erreichbar = st.text_input("E-Mail oder Telefon", max_chars=200)
        zustimmung = st.checkbox(t["kontakt_haken"])
        if st.form_submit_button("Test abschließen", type="primary"):
            angegeben = bool(name.strip() or erreichbar.strip())
            if angegeben and not zustimmung:
                st.error("Für die Kontaktdaten brauchen wir Ihre Zustimmung. Sonst lassen Sie die Felder bitte leer.")
            elif zustimmung and not erreichbar.strip():
                st.error("Bitte geben Sie eine E-Mail oder Telefonnummer an oder entfernen Sie das Häkchen.")
            else:
                weiter(antworten, (name.strip(), erreichbar.strip()) if angegeben else None)


def fertig() -> None:
    st.title(t["danke_titel"])
    st.markdown(t["danke_text"])


AUFGABEN = {"anforderungen": aufgabe_anforderungen, "prueffall": lambda: aufgabe_auswahl("prueffall"),
            "kontrollfall": lambda: aufgabe_auswahl("kontrollfall"), "vertrauen": aufgabe_vertrauen,
            "aufloesung": aufgabe_aufloesung, "verstaendnis": aufgabe_verstaendnis, "feedback": aufgabe_feedback,
            "fertig": fertig}
AUFGABEN[schritt]()
