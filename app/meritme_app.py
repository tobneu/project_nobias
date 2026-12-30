"""MeritMe – Dashboard-Prototyp (Streamlit).

Start (aus dem Repo-Ordner, Env MeritMe):
    pip install -U streamlit                # einmalig
    python -m streamlit run app/meritme_app.py

Seiten: Shortlist (mit Detailansicht je Kandidat:in) · CV einordnen
Daten: eingefrorener Markt (nachweis.load_market), Skills und Score aus scripts/matching.py (Skills mit Cache),
Ranking und Seiten hier, Nachweise aus app/nachweis.py. Menschliche Prüfungen landen in data/processed/reviews.json (nicht ins Git).
"""
import hashlib
import html
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "scripts"))
sys.path.append(str(Path(__file__).resolve().parent))
from matching import compare_skills, extract_skills  # noqa: E402
from nachweis import DJINNI_DIR, PROCESSED, explain_labels, it_skills, label_market, load_market  # noqa: E402
from bausteine import (BREIT, LOGO_PATH, LOGO_SVG, _ST_VERSION, chips, markierter_text, rang_text,  # noqa: E402
                       rank_into_list, fusszeile, ranking, stil_laden, zeige_nachweise, zeige_skill_spalten)
from skillnamen import anzeige_name  # noqa: E402

REVIEWS_PATH = PROCESSED / "reviews.json"
ENGLISCH = ["no_english", "basic", "pre", "intermediate", "upper", "fluent"]
ENGLISCH_ANZEIGE = {"no_english": "keins", "basic": "A1/A2", "pre": "A2/B1", "intermediate": "B1/B2",
                    "upper": "B2/C1", "fluent": "C1/C2"}

st.set_page_config(page_title="meritme · Shortlist", layout="wide",
                   page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else None)
stil_laden()
fusszeile()


# =========================================================================================== Daten

@st.cache_resource(show_spinner="Lade Markt und berechne Labels …")
def lade_markt() -> pd.DataFrame:
    market = label_market(load_market())
    # Englisch und Erfahrung stammen nicht aus dem CV-Text, sondern aus den Profilfeldern von Djinni
    meta = pd.read_parquet(DJINNI_DIR / "cv_profiles_en.parquet", columns=["id", "English Level", "Experience Years"])
    market = market.merge(meta, on="id", how="left")
    market["pseudonym"] = market["id"].map(lambda i: "#IT-" + hashlib.sha1(i.encode()).hexdigest()[:4].upper())
    return market


@st.cache_data(show_spinner="Extrahiere Skills …")
def labels_fuer(text: str) -> set:
    return extract_skills(text)


@st.cache_data(show_spinner="Suche Fundstellen …")
def nachweise(text: str) -> dict:
    return explain_labels(text)


def lade_reviews() -> dict:
    if REVIEWS_PATH.exists():
        return json.loads(REVIEWS_PATH.read_text(encoding="utf-8"))
    return {"kandidaten": {}, "protokoll": []}


def speichere_reviews(reviews: dict) -> None:
    REVIEWS_PATH.write_text(json.dumps(reviews, ensure_ascii=False, indent=2), encoding="utf-8")


def review_von(reviews: dict, job_id: str, cv_id: str) -> dict:
    return reviews["kandidaten"].get(f"{job_id}|{cv_id}", {})


def korrigierte_labels(labels: set, review: dict) -> set:
    """Menschliche Korrekturen anwenden: hinzugefügte Skills rein, entfernte raus."""
    return (set(labels) | set(review.get("hinzugefuegt", []))) - set(review.get("entfernt", []))


# =========================================================================================== Sidebar

st.sidebar.markdown(f'<div class="logo">{LOGO_SVG}<span>meritme</span></div>', unsafe_allow_html=True)

seite = st.sidebar.radio("Navigation", ["Shortlist", "CV einordnen"],
                         key="seite", label_visibility="collapsed")

with st.sidebar.expander("Einstellungen"):
    pruefer = st.text_input("Prüfer:in (für das Protokoll)", value="Recruiter:in")
    st.checkbox("Ringe anzeigen (nur intern)", key="ringe_zeigen",
                help="Zeigt, aus welchem Ring ein CV stammt (A Kern, B Rand, C Außen). Recruiter:innen sehen das nicht.")

markt = lade_markt()
jobs = markt[markt["role"] == "job"].reset_index(drop=True)
liste = markt[markt["role"] == "liste"].reset_index(drop=True)

# Hochgeladene CVs (Seite „CV einordnen“) leben nur in dieser Sitzung und werden nirgends gespeichert
neue_cvs = st.session_state.setdefault("neue_cvs", [])
if neue_cvs:
    liste = pd.concat([liste, pd.DataFrame([
        {"id": n["id"], "role": "liste", "ring": "neu", "position": "hochgeladen", "text": n["text"],
         "labels": labels_fuer(n["text"]), "English Level": n["englisch"],
         "Experience Years": n["erfahrung"], "pseudonym": n["name"]} for n in neue_cvs])], ignore_index=True)

job_namen = {r["id"]: f"{r['position']} · {r['id'][:6]}" for _, r in jobs.iterrows()}
job_id = st.sidebar.selectbox("Stelle", list(job_namen), format_func=job_namen.get, key="job_id")
job = jobs.set_index("id").loc[job_id]

st.sidebar.divider()
st.sidebar.markdown('<div class="leitsatz">Das System empfiehlt.<br>Sie entscheiden.<br><br>Hochrisiko-KI nach AI Act, '
                    'Anhang III</div>', unsafe_allow_html=True)

reviews = lade_reviews()


def bewertete_liste() -> pd.DataFrame:
    """Score aller Listen-CVs für die gewählte Stelle, mit menschlichen Korrekturen."""
    rows = []
    for _, cv in liste.iterrows():
        rv = review_von(reviews, job_id, cv["id"])
        res = compare_skills(job["labels"], korrigierte_labels(cv["labels"], rv))
        rows.append({"id": cv["id"], "Kandidat:in": cv["pseudonym"], "ring": cv.get("ring", ""),
                     "score": res["score"],
                     "Treffer": f"{len(res['matched'])} / {len(job['labels'])}",
                     "Top-Skills": ", ".join(sorted(anzeige_name(u) for u in res["matched"])[:3]),
                     "englisch": cv["English Level"], "erfahrung": cv["Experience Years"],
                     "Arbeitserlaubnis": rv.get("arbeitserlaubnis", "unbekannt"),
                     "Status": rv.get("entscheidung", "offen") + (" · korrigiert" if rv.get("hinzugefuegt") or rv.get("entfernt") else "")})
    return pd.DataFrame(rows)


def oeffnen(cv_id: str) -> None:
    st.session_state["cv_id"] = cv_id


def zurueck() -> None:
    st.session_state.pop("cv_id", None)


# =========================================================================================== Shortlist

def zeige_shortlist() -> None:
    st.title("Shortlist")
    st.markdown(f'<div class="unterzeile">{html.escape(job["position"])} · {len(job["labels"])} geforderte Skills, '
                'aus der Stellenanzeige extrahiert</div>', unsafe_allow_html=True)
    with st.expander("Stellenanzeige und geforderte Skills"):
        st.markdown(chips(job["labels"], "extra"), unsafe_allow_html=True)
        st.text(job["text"])

    with st.container(border=True):
        st.markdown('<div class="spalte-titel">Ausschlusskriterien</div>', unsafe_allow_html=True)
        f1, f2, f3 = st.columns(3)
        min_englisch = f1.select_slider("Englisch mindestens", ENGLISCH, value=ENGLISCH[0],
                                        format_func=ENGLISCH_ANZEIGE.get)
        min_erfahrung = f2.slider("Erfahrung mindestens (Jahre)", 0, 11, 0)
        nur_erlaubnis = f3.checkbox("Nur mit bestätigter Arbeitserlaubnis",
                                    help="Steht nicht im Datensatz, wird in der Detailansicht von Recruiter:innen bestätigt.")
        st.caption("Englisch und Erfahrung sind Selbstangaben aus dem Djinni-Profil. Filter blenden nur aus, sie ändern "
                   "nie den Skill-Score. Achtung: Erfahrungsjahre und Sprachniveau können mit Alter und Herkunft "
                   "zusammenhängen. Nur setzen, wenn die Stelle es wirklich verlangt.")

    df = bewertete_liste()
    grund = pd.Series("", index=df.index)
    grund[df["englisch"].map(lambda e: ENGLISCH.index(e) if e in ENGLISCH else 0) < ENGLISCH.index(min_englisch)] += "Englisch "
    grund[df["erfahrung"].fillna(0) < min_erfahrung] += "Erfahrung "
    if nur_erlaubnis:
        grund[df["Arbeitserlaubnis"] != "ja"] += "Arbeitserlaubnis "
    sichtbar = df[grund == ""].copy()

    if len(sichtbar) < len(df):
        gruende = grund[grund != ""].str.split().explode().value_counts()
        st.info(f"{len(df) - len(sichtbar)} von {len(df)} ausgeblendet · "
                + " · ".join(f"{g}: {n}" for g, n in gruende.items()))
    if sichtbar.empty:
        st.warning("Keine Kandidat:innen erfüllen die Filter.")
        return

    rk = ranking(sichtbar["score"].to_numpy())
    sichtbar["Rang"] = [rang_text(r, b) for r, b in zip(rk["rank"], rk["block"])]
    sichtbar = sichtbar.assign(_r=rk["rank"].to_numpy()).sort_values("_r").reset_index(drop=True)
    zeige_tabelle(sichtbar)


RING_ANZEIGE = {"A": "A · Kern", "B": "B · Rand", "C": "C · Außen", "neu": "hochgeladen"}


def zeige_tabelle(t: pd.DataFrame) -> None:
    """Shortlist als Liste mit Öffnen-Knopf je Zeile (eine Tabelle mit Zeilenklick ist in Streamlit unzuverlässig)."""
    zeige_ring = st.session_state.get("ringe_zeigen", False)
    kopf = ["Rang", "Kandidat:in"] + (["Ring"] if zeige_ring else []) + \
           ["Treffer", "Skill-Score", "Top-Skills", "Englisch", "Erfahrung", "Status", ""]
    breiten = [0.7, 1.2] + ([0.5] if zeige_ring else []) + [0.85, 1.55, 2.4, 0.95, 1.0, 1.1, 0.95]
    mitte = {"vertical_alignment": "center"} if _ST_VERSION >= (1, 36) else {}

    st.caption("Rang „4–9“ = gleicher Score, geteilter Platz. Skill-Score = Anteil der geforderten Skills, "
               "die im CV vorkommen.")
    with st.container(border=True, key="shortlist"):
        for spalte, titel in zip(st.columns(breiten, **mitte), kopf):
            spalte.markdown(f'<div class="kopf">{titel}</div>', unsafe_allow_html=True)
        for _, r in t.iterrows():
            prozent = round(r["score"] * 100)
            neu_chip = ' <span class="status status-neu">neu</span>' if r["ring"] == "neu" else ""
            zellen = [f'<span class="mono">{r["Rang"]}</span>', f'<span class="mono">{r["Kandidat:in"]}</span>' + neu_chip]
            if zeige_ring:
                zellen.append(f'<span class="ring ring-{r["ring"]}" title="{RING_ANZEIGE.get(r["ring"], "")}">{r["ring"]}</span>')
            status = r["Status"].split(" · ")[0]
            zellen += [r["Treffer"],
                       f'<div class="balken"><div style="width:{prozent}%"></div></div><span class="prozent">{prozent} %</span>',
                       f'<span class="leise">{html.escape(r["Top-Skills"])}</span>',
                       ENGLISCH_ANZEIGE.get(r["englisch"], "–"),
                       f'{int(r["erfahrung"])} J.' if pd.notna(r["erfahrung"]) else "–",
                       f'<span class="status status-{status}">{html.escape(r["Status"])}</span>']
            spalten = st.columns(breiten, **mitte)
            for spalte, inhalt in zip(spalten, zellen):
                spalte.markdown(f'<div class="zelle">{inhalt}</div>', unsafe_allow_html=True)
            spalten[-1].button("Öffnen", key=f"oeffnen_{r['id']}", on_click=oeffnen, args=(r["id"],), **BREIT)


# =========================================================================================== Detailansicht

def zeige_kandidat(cv_id: str) -> None:
    st.button("← Zurück zur Shortlist", on_click=zurueck)
    cv = liste.set_index("id").loc[cv_id]
    rv = review_von(reviews, job_id, cv_id)
    labels = korrigierte_labels(cv["labels"], rv)
    res = compare_skills(job["labels"], labels)
    andere = bewertete_liste().query("id != @cv_id")["score"].to_numpy()
    rang, block = rank_into_list(res["score"], andere)
    proof = nachweise(cv["text"])

    st.title(f"Kandidat:in {cv['pseudonym']}")
    st.markdown(f'<div class="unterzeile">für {html.escape(job["position"])}</div>', unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Skill-Score", f"{res['score']:.0%}", help="Anteil der geforderten Skills, die im CV vorkommen")
    m2.metric("Geforderte Skills", f"{len(res['matched'])} von {len(job['labels'])}")
    m3.metric("Platz", f"{rang_text(rang, block)} von {len(liste)}",
              help="Bei gleichem Score teilen sich mehrere den Platz")
    m4.metric("Status", rv.get("entscheidung", "offen"))
    if rv.get("hinzugefuegt") or rv.get("entfernt"):
        st.warning("Skills wurden manuell angepasst, der Score enthält diese Korrektur.")

    st.subheader("Warum dieser Platz?")
    zeige_skill_spalten(res, proof)

    with st.container(border=True):
        t1, t2 = st.tabs(["Nachweis im CV", "Fundstellen je Skill"])
        with t1:
            st.caption("Grün = gefordert und vorhanden · Grau = zusätzlicher Skill, zählt nicht in den Score. Markiert sind wörtliche Fundstellen "
                       "und die Textabschnitte, aus denen ESCOX einen Skill abgeleitet hat.")
            st.markdown(markierter_text(cv["text"], proof, res["matched"]), unsafe_allow_html=True)
        with t2:
            zeige_nachweise(proof, res["matched"] | res["extra"])

    st.subheader("Menschliche Prüfung")
    alle_it = sorted(it_skills(), key=anzeige_name)
    with st.form("pruefung"):
        k1, k2 = st.columns(2)
        neu = k1.multiselect("Skill ergänzen", [u for u in alle_it if u not in labels], format_func=anzeige_name,
                              placeholder="Skill auswählen …")
        weg = k2.multiselect("Skill entfernen", sorted(labels, key=anzeige_name), format_func=anzeige_name,
                              placeholder="Skill auswählen …")
        begruendung = st.text_input("Begründung für Skill-Änderungen (Pflicht bei Änderungen)")
        e1, e2 = st.columns(2)
        erlaubnis = e1.radio("Arbeitserlaubnis", ["unbekannt", "ja", "nein"], horizontal=True,
                             index=["unbekannt", "ja", "nein"].index(rv.get("arbeitserlaubnis", "unbekannt")))
        entscheidung = e2.radio("Entscheidung", ["offen", "einladen", "zurückstellen"], horizontal=True,
                                index=["offen", "einladen", "zurückstellen"].index(rv.get("entscheidung", "offen")))
        notiz = st.text_area("Notiz (intern)", value=rv.get("notiz", ""))
        if st.form_submit_button("Prüfung speichern", type="primary"):
            if (neu or weg) and not begruendung.strip():
                st.error("Bitte eine Begründung für die Skill-Änderung angeben.")
            else:
                rv = dict(rv)
                rv["hinzugefuegt"] = sorted((set(rv.get("hinzugefuegt", [])) | set(neu)) - set(weg))
                rv["entfernt"] = sorted((set(rv.get("entfernt", [])) | set(weg)) - set(neu))
                rv.update(arbeitserlaubnis=erlaubnis, entscheidung=entscheidung, notiz=notiz)
                reviews["kandidaten"][f"{job_id}|{cv_id}"] = rv
                reviews["protokoll"].append({"zeit": datetime.now().isoformat(timespec="seconds"), "pruefer": pruefer,
                                             "stelle": job_id, "kandidat": cv_id, "hinzugefuegt": neu, "entfernt": weg,
                                             "begruendung": begruendung, "arbeitserlaubnis": erlaubnis,
                                             "entscheidung": entscheidung})
                speichere_reviews(reviews)
                st.success("Gespeichert.")
                st.rerun()

    with st.expander("Protokoll für diese Kandidatin / diesen Kandidaten"):
        eintraege = [e for e in reviews["protokoll"] if e["kandidat"] == cv_id and e["stelle"] == job_id]
        if eintraege:
            st.dataframe(pd.DataFrame(eintraege).assign(
                hinzugefuegt=lambda d: d["hinzugefuegt"].map(lambda x: ", ".join(map(anzeige_name, x))),
                entfernt=lambda d: d["entfernt"].map(lambda x: ", ".join(map(anzeige_name, x)))),
                hide_index=True, **BREIT)
        else:
            st.caption("Noch keine Einträge.")


# =========================================================================================== Seiten

if seite == "Shortlist":
    cv_id = st.session_state.get("cv_id")
    if cv_id in set(liste["id"]):
        zeige_kandidat(cv_id)
    else:
        zeige_shortlist()


elif seite == "CV einordnen":
    def hinzufuegen(text: str, englisch, erfahrung) -> None:
        nr = len(st.session_state["neue_cvs"]) + 1
        cv_id = "neu-" + hashlib.sha1(text.encode()).hexdigest()[:10]
        if cv_id not in {n["id"] for n in st.session_state["neue_cvs"]}:
            st.session_state["neue_cvs"].append({"id": cv_id, "name": f"#NEU-{nr}", "text": text,
                                                 "englisch": englisch, "erfahrung": erfahrung})
        st.session_state["hinzugefuegt_meldung"] = f"#NEU-{nr}"

    def entfernen(cv_id: str) -> None:
        st.session_state["neue_cvs"] = [n for n in st.session_state["neue_cvs"] if n["id"] != cv_id]
        if st.session_state.get("cv_id") == cv_id:
            st.session_state.pop("cv_id")

    st.title("CV einordnen")
    st.markdown(f'<div class="unterzeile">Neuen Lebenslauf gegen {html.escape(job["position"])} bewerten und in die '
                f'Bewerberliste ({len(liste)} CVs) einsortieren. Der Text bleibt nur in dieser Sitzung und wird nicht '
                'gespeichert.</div>', unsafe_allow_html=True)
    if st.session_state.pop("hinzugefuegt_meldung", None):
        st.success("Zur Shortlist hinzugefügt. Er erscheint dort mit der Markierung „neu“, für jede Stelle.")

    with st.container(border=True):
        datei = st.file_uploader("Textdatei (.txt) hochladen oder unten einfügen", type=["txt"])
        text = st.text_area("CV-Text", value=datei.read().decode("utf-8", errors="ignore") if datei else "", height=220)
        a1, a2 = st.columns(2)
        englisch = a1.selectbox("Englisch (optional)", [None] + ENGLISCH,
                                format_func=lambda e: "unbekannt" if e is None else ENGLISCH_ANZEIGE[e])
        erfahrung = a2.number_input("Erfahrung in Jahren (optional)", min_value=0, max_value=40, value=None, step=1)

    if text.strip():
        labels = labels_fuer(text)
        proof = nachweise(text)
        res = compare_skills(job["labels"], labels)
        schon_drin = any(n["text"] == text for n in neue_cvs)
        andere = bewertete_liste()
        if schon_drin:                                   # sich selbst nicht mitzählen
            andere = andere[~andere["id"].isin([n["id"] for n in neue_cvs if n["text"] == text])]
        rang, block = rank_into_list(res["score"], andere["score"].to_numpy())
        m1, m2, m3 = st.columns(3)
        m1.metric("Skill-Score", f"{res['score']:.0%}")
        m2.metric("Geforderte Skills", f"{len(res['matched'])} von {len(job['labels'])}")
        m3.metric("Platz", f"{rang_text(rang, block)} von {len(andere) + 1}",
                  help=f"{block - 1} weitere CVs mit gleichem Score" if block > 1 else None)
        st.button("Bereits in der Shortlist" if schon_drin else "Zur Shortlist hinzufügen", type="primary",
                  disabled=schon_drin, on_click=hinzufuegen, args=(text, englisch, erfahrung))
        zeige_skill_spalten(res, proof)
        with st.container(border=True):
            st.markdown(markierter_text(text, proof, res["matched"]), unsafe_allow_html=True)

    if neue_cvs:
        st.subheader("Hinzugefügte CVs (diese Sitzung)")
        with st.container(border=True):
            for n in neue_cvs:
                c1, c2 = st.columns([5, 1])
                c1.markdown(f"**{n['name']}** · {html.escape(n['text'][:90])} …")
                c2.button("Entfernen", key=f"weg_{n['id']}", on_click=entfernen, args=(n["id"],), **BREIT)
