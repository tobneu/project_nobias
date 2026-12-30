"""Anzeige-Bausteine, die Dashboard und Testseite gemeinsam nutzen: Stil, Skill-Spalten, markierter CV-Text, Ränge.

Lädt weder das Sprachmodell noch matching.py, damit die Testseite schnell startet.
"""
import html
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from skillnamen import anzeige_name, ist_unsicher

_ST_VERSION = tuple(int(x) for x in st.__version__.split(".")[:2])
BREIT = {"width": "stretch"} if _ST_VERSION >= (1, 46) else {"use_container_width": True}

LOGO_PATH = Path(__file__).resolve().parent / "assets" / "logo.png"
# Logo C2 „Schnittmenge“: dunkel = Stelle, grau = Lebenslauf, grün = belegte Treffer
LOGO_SVG = ('<svg width="46" height="32" viewBox="0 0 64 44" aria-hidden="true">'
            '<circle cx="23" cy="22" r="18" fill="#1E231F"/><circle cx="41" cy="22" r="18" fill="#C9CCC3"/>'
            '<path d="M32 6.41 A18 18 0 0 1 32 37.59 A18 18 0 0 1 32 6.41 Z" fill="#3E6A4C"/></svg>')


# =========================================================================================== Stil

# Schrift und Grundfarben stehen in .streamlit/config.toml. Hier: Karten, Chips, Liste, Logo.
# Farbregel: Grün (Moos) nur für Belegtes. Kein Rot, fehlende Skills sind grau. Ocker = bitte prüfen.
STIL = """
<style>
.block-container {padding-top: 2.2rem; max-width: 1280px;}
h1, h2, h3 {font-family: 'Newsreader', Georgia, serif !important; font-weight: 400 !important; letter-spacing: -0.02em;}
h1 {font-size: 2.9rem !important; line-height: 1.05 !important;}
.mono, div[data-testid="stMetricValue"] {font-family: 'IBM Plex Mono', ui-monospace, monospace !important;}

/* Karten: helle Fläche, feine Linie, kaum Schatten */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
div[data-testid="stForm"], div[data-testid="stExpander"] details {
    background: #FBFBF8; border: 1px solid #D9D9D0 !important; border-radius: 16px; box-shadow: none;
}
div[data-testid="stMetric"] {background: transparent; border-top: 1px solid #D9D9D0; padding: 12px 0 4px; border-radius: 0;}
div[data-testid="stMetricLabel"] p {color: #5B6159; font-size: .82rem;}
div[data-testid="stMetricValue"] {font-weight: 400; font-size: 1.9rem; letter-spacing: -0.02em;}

/* Knöpfe rund und ruhig */
.stButton button, .stFormSubmitButton button, .stDownloadButton button {border-radius: 999px; font-weight: 500;}

/* Sidebar */
section[data-testid="stSidebar"] {border-right: 1px solid #D9D9D0;}
.logo {display: flex; align-items: center; gap: 10px; margin: 4px 0 18px;}
.logo span {font-family: 'Inter', sans-serif; font-weight: 500; font-size: 1.45rem; letter-spacing: -0.03em; color: #1E231F;}
.leitsatz {font-family: 'IBM Plex Mono', monospace; font-size: .74rem; color: #5B6159; line-height: 1.5;}

/* Skill-Chips */
.chips {display: flex; flex-wrap: wrap; gap: 6px; margin: 4px 0 6px;}
.chip {display: inline-flex; align-items: center; gap: 6px; padding: 3px 11px; border-radius: 999px;
       font-size: .84rem; border: 1px solid transparent; line-height: 1.5;}
.chip.ok    {background: #E3EBE1; color: #2C4F37;}
.chip.fehlt {background: transparent; border: 1px dashed #B9BBB2; color: #5B6159;}
.chip.extra {background: #E5E8EA; color: #3B4650;}
.chip .pruefen {background: #F1E8D2; color: #6E5214; border-radius: 999px; padding: 0 7px; font-size: .72rem; font-weight: 500;}
.spalte-titel {font-family: 'IBM Plex Mono', monospace; font-size: .72rem; text-transform: uppercase; letter-spacing: .06em;
               color: #5B6159; margin-bottom: 6px;}
.cv-text {white-space: pre-wrap; font-size: .95rem; line-height: 1.75; max-height: 460px; overflow: auto;
          background: #FBFBF8; border: 1px solid #D9D9D0; border-radius: 12px; padding: 16px 20px; color: #2B302B;}
.cv-text mark {padding: 1px 4px; border-radius: 4px; color: inherit;}

/* Shortlist-Liste */
.st-key-shortlist [data-testid="stHorizontalBlock"] {border-bottom: 1px solid #ECECE5; padding: 6px 0; gap: 12px;}
.st-key-shortlist [data-testid="stHorizontalBlock"]:last-child {border-bottom: none;}
.st-key-shortlist [data-testid="stVerticalBlock"] {gap: 0;}
.st-key-shortlist [data-testid="stHorizontalBlock"]:hover {background: #F4F4EF;}
.st-key-shortlist .stButton button {padding: 2px 8px; min-height: 0; font-size: .85rem; background: #FBFBF8;}
.kopf, .zelle {white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
.kopf {font-family: 'IBM Plex Mono', monospace; font-size: .7rem; text-transform: uppercase; letter-spacing: .06em; color: #5B6159;}
.zelle {font-size: .92rem; line-height: 1.4;}
.leise {color: #4A5049;}
.balken {display: inline-block; width: 54px; height: 6px; background: #DEDED6; border-radius: 99px;
         vertical-align: middle; margin-right: 8px; overflow: hidden;}
.balken div {height: 100%; background: #3E6A4C; border-radius: 99px;}
.prozent {font-family: 'IBM Plex Mono', monospace; font-size: .84rem;}
.status {padding: 2px 10px; border-radius: 99px; font-size: .78rem; background: #E8E8E1; color: #4A5049;}
.status-neu {background: #1E231F; color: #FBFBF8; font-size: .68rem; padding: 1px 7px;}
.status-einladen {background: #E3EBE1; color: #2C4F37;}
.status-zurückstellen {background: #F1E8D2; color: #6E5214;}
.ring {font-family: 'IBM Plex Mono', monospace; padding: 2px 8px; border-radius: 6px; font-size: .76rem; border: 1px solid #D9D9D0;}
.ring-A {background: #E3EBE1; color: #2C4F37;} .ring-B {background: #FBFBF8; color: #3B4650;}
.ring-C {background: transparent; color: #5B6159;}
.unterzeile {color: #5B6159; font-size: .95rem; margin-top: -0.4rem; margin-bottom: 1.2rem;}

/* Fußzeile: wird früh erzeugt, damit sie auch bei st.stop() da ist, und per order ans Ende gestellt */
.st-key-fusszeile, [data-testid="stLayoutWrapper"]:has(> .st-key-fusszeile) {order: 999;}
.fusszeile {border-top: 1px solid #D9D9D0; margin-top: 2.5rem; padding-top: 12px; color: #5B6159; font-size: .78rem; line-height: 1.5;}
.fusszeile a {color: inherit;}
</style>
"""


def stil_laden() -> None:
    st.markdown(STIL, unsafe_allow_html=True)


def fusszeile() -> None:
    """Pflichtangaben laut ESCO: der englische Satz im genauen Wortlaut und ein Hinweis auf unsere Änderungen.

    Quelle: https://esco.ec.europa.eu/en/about-esco/faq (Frage zur Lizenz)
    """
    with st.container(key="fusszeile"):
        st.markdown('<div class="fusszeile"><span lang="en">This service uses the ESCO classification of the European '
                    'Commission.</span> <a href="https://esco.ec.europa.eu/en" target="_blank" rel="noopener">'
                    'esco.ec.europa.eu</a><br>Angepasste Fassung: MeritMe nutzt nur die IT-Skills aus ESCO 1.2 und '
                    'zeigt manche Namen gekürzt oder ins Deutsche übersetzt.</div>', unsafe_allow_html=True)


# =========================================================================================== Ränge

TOL = 1e-12          # Scores gelten als gleich, wenn sie sich um weniger unterscheiden (Rundungsfehler)


def rank_into_list(candidate_score: float, list_scores) -> tuple[float, int]:
    """Platz eines Kandidaten, wenn er in eine Liste mit diesen Scores einsortiert wird (1 = bester).

    Gleichstand: mittlerer Rang des Blocks. Beispiel: 5 CVs besser, 21 gleich -> Block belegt mit dem Kandidaten
    die Plätze 6–27 -> Rang 16,5, Blockgröße 22.
    Rückgabe: (Rang, Blockgröße inkl. Kandidat)
    """
    list_scores = np.asarray(list_scores, dtype=float)
    better = int((list_scores > candidate_score + TOL).sum())
    equal = int((np.abs(list_scores - candidate_score) <= TOL).sum())
    return better + 1 + equal / 2, equal + 1


def ranking(list_scores) -> pd.DataFrame:
    """Rangliste einer Bewerberliste für einen Job: Rang (mittlerer Rang bei Gleichstand) und Blockgröße je CV."""
    s = pd.Series(np.asarray(list_scores, dtype=float)).round(12)
    return pd.DataFrame({"score": s, "rank": s.rank(ascending=False, method="average"),
                         "block": s.map(s.value_counts())})


def rang_text(rang: float, block: int) -> str:
    if block <= 1:
        return f"{rang:.0f}"
    return f"{rang - (block - 1) / 2:.0f}–{rang + (block - 1) / 2:.0f}"


# =========================================================================================== Bausteine

def chips(uris, art: str, proof: dict | None = None, name=anzeige_name, erklaerung=lambda uri: "") -> str:
    """Skills als Chips. art: ok (vorhanden), fehlt, extra (zusätzlich). Die Erklärung erscheint beim Darüberfahren."""
    if not uris:
        return '<div class="chips"><span class="chip fehlt">keine</span></div>'
    teile = []
    for uri in sorted(uris, key=name):
        warn = ('<span class="pruefen" title="Nur von ESCOX erkannt und knapp über der Schwelle – bitte prüfen">'
                'prüfen</span>') if proof and ist_unsicher(proof.get(uri, [])) else ""
        teile.append(f'<span class="chip {art}" title="{html.escape(erklaerung(uri))}">{html.escape(name(uri))}{warn}</span>')
    return '<div class="chips">' + "".join(teile) + "</div>"


def zeige_skill_spalten(result: dict, proof: dict) -> None:
    c1, c2, c3 = st.columns(3)
    for spalte, titel, uris, art, pr in [(c1, "Vorhanden", result["matched"], "ok", proof),
                                         (c2, "Fehlt", result["missing"], "fehlt", None),
                                         (c3, "Zusätzlich", result["extra"], "extra", proof)]:
        with spalte, st.container(border=True):
            st.markdown(f'<div class="spalte-titel">{titel} · {len(uris)}</div>' + chips(uris, art, pr),
                        unsafe_allow_html=True)
    if any(ist_unsicher(proof.get(u, [])) for u in result["matched"] | result["extra"]):
        st.caption("**prüfen** = nur vom Sprachmodell (ESCOX) erkannt, mit geringer Ähnlichkeit (< 0,55) und nicht "
                   "wörtlich im Text gefunden. Bitte im Nachweis kontrollieren und ggf. unten korrigieren.")


def markierter_text(text: str, proof: dict, matched: set) -> str:
    """CV-Text mit markierten Fundstellen (grün = gefordert und vorhanden, grau-blau = zusätzlich)."""
    spans = sorted({(n["start"], n["ende"], uri in matched) for uri, ns in proof.items() for n in ns
                    if n["start"] is not None}, key=lambda s: (s[0], -s[1]))
    out, pos = [], 0
    for start, ende, ist_match in spans:
        if start < pos:
            continue                                    # überlappende Fundstellen nur einmal markieren
        farbe = "#D5E3D2" if ist_match else "#E5E8EA"
        out += [html.escape(text[pos:start]), f'<mark style="background:{farbe}">{html.escape(text[start:ende])}</mark>']
        pos = ende
    out.append(html.escape(text[pos:]))
    return '<div class="cv-text">' + "".join(out) + "</div>"


def zeige_nachweise(proof: dict, uris: set) -> None:
    for uri in sorted(uris, key=anzeige_name):
        for n in proof.get(uri, []):
            sim = f" · Ähnlichkeit {n['aehnlichkeit']:.2f}" if n["aehnlichkeit"] is not None else ""
            st.markdown(f"**{anzeige_name(uri)}** · {n['quelle']}{sim}  \n<small>„{html.escape(n['ausschnitt'])}“</small>",
                        unsafe_allow_html=True)
