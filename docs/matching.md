# MeritMe-Matching

Stand: eingefroren am 26.11.2026 (Commit `54290e5`), Code in `scripts/matching.py`, Scoring in `scripts/score_meritme.py`.

## Idee in einem Satz

Stelle und CV werden beide auf **ESCO-Skills** abgebildet (die europäische Skill-Taxonomie, jeder Skill hat eine
eindeutige URI). Der Score ist der **Anteil der geforderten Skills, die der CV abdeckt**.

Beispiel: Die Stelle fordert {Python, SQL, Docker, Kafka}, der CV enthält {Python, SQL, Git}.
Abgedeckt sind 2 von 4, also Score = 0,5. Fehlend: Docker, Kafka. Zusätzlich: Git (zählt nicht).

## Pipeline

### Überblick

```mermaid
flowchart LR
    J["Stellentext"] --> EJ["extract_skills"]
    C["CV-Text"] --> EC["extract_skills"]
    EJ --> R["geforderte Skills<br/>(Menge von ESCO-URIs)"]
    EC --> O["angebotene Skills<br/>(Menge von ESCO-URIs)"]
    R --> CMP["compare_skills"]
    O --> CMP
    CMP --> S["score = Anzahl abgedeckte / Anzahl geforderte Skills"]
    CMP --> M["matched / missing / extra<br/>(für Erklärung im Dashboard)"]
```

### Skill-Extraktion (`extract_skills`)

Zwei Wege laufen parallel und werden vereinigt (Hybrid). Danach bleiben nur IT-Skills ohne bekannte Fehltreffer übrig.

```mermaid
flowchart TB
    T["Freitext (Stelle oder CV)"]

    subgraph W["Weg 1: Wortsuche (find_skills_by_name)"]
        W1["Regex über alle Namen und Synonyme<br/>der IT-Skills, längste zuerst"]
        W2["nur ganze Wörter<br/>('c' trifft nicht in 'c++')"]
        W1 --> W2
    end

    subgraph E["Weg 2: Bedeutung (find_skills_by_meaning, ESCOX)"]
        E1["Text in Phrasen zerlegen<br/>(Zeilenumbruch, Satzende, Komma, Schrägstrich, 'and', 'or' ...)"]
        E2["jede Phrase einbetten<br/>(Sentence-Transformer all-MiniLM-L6-v2)"]
        E3["ähnlichster ESCO-Skill pro Phrase,<br/>wenn Kosinus-Ähnlichkeit ≥ 0,5"]
        E1 --> E2 --> E3
    end

    T --> W1
    T --> E1
    W2 --> U["Vereinigung"]
    E3 --> U
    U --> F["∩ IT-Skills  − Rausch-Skills"]
    F --> OUT["Skill-Menge (ESCO-URIs)"]
```

### Einmalige Vorbereitung beim Laden

```mermaid
flowchart LR
    ESCO["ESCO-CSVs<br/>(Skills, Berufe, Beruf-Skill-Relationen,<br/>Digital-Skills-Collection)"]
    ESCO --> IT["IT-Skills =<br/>Skills von IT-Berufen (ISCO 25)<br/>∩ digitale Skills"]
    ESCO --> N["Rausch-Skills<br/>(Handliste, z.B. SPARK, Scratch)"]
    IT --> P["Suchbegriffe aus Namen + Synonymen<br/>ohne Klammerzusatz, ohne Rausch-Wörter<br/>('it', 'less', 'io', ...)"]
    N --> P
    P --> RX["ein Regex über alle Suchbegriffe"]
```

### Scoring-Lauf für Stufe 2 (`score_meritme.py`)

```mermaid
flowchart LR
    D["scoring_docs.parquet<br/>780 Dokumente"] --> X["extract_skills<br/>einmal pro Text"]
    JB["scoring_jobs.parquet<br/>20 Stellen"] --> X
    X --> ALL["jedes Dokument × jede Stelle<br/>compare_skills"]
    ALL --> OUT["scores_meritme.parquet<br/>15.600 Zeilen: score, matched, missing, extra"]
    ALL --> MF["Manifest: Versionen,<br/>Modell, Schwelle, SHA-256 der Eingaben"]
```

## Wichtigste Entscheidungen

**1. ESCO als gemeinsames Vokabular.**
Verglichen werden Skill-Konzepte (URIs), nicht Wörter. „PostgreSQL“ und „Postgres“ landen auf demselben Skill, und das
Ergebnis lässt sich als Liste erfüllter und fehlender Skills erklären. Das ist der Kern des Ansatzes: Bewertet wird nur,
was jemand kann, nicht wie der Text klingt.

**2. Hybrid aus Wortsuche und Bedeutung.**
Die Wortsuche ist präzise, solange der Skill-Name im Text steht. ESCOX erkennt zusätzlich Umschreibungen, liefert aber
auch Fehltreffer. Zusammen sind sie stabiler als ESCOX allein: Bei reinen Formatänderungen am selben CV (Zeilen
zusammenziehen) liegt der Jaccard der Skill-Mengen bei 0,91 statt 0,78.

**3. Eigene Textzerlegung für ESCOX (Bugfix).**
`esco-skill-extractor` 0.1.18 trennt Text auch mitten in Wörtern („Information“ wird zu „Inf“ + „mation“, weil „or“ als
Trenner gilt). Wir ersetzen die Zerlegung durch Regeln mit Wortgrenzen; „Node.js“ und „self-taught“ bleiben ganz.

**4. Nur IT-Skills.**
Behalten werden digitale ESCO-Skills, die mindestens einem IT-Beruf (ISCO-Gruppe 25) zugeordnet sind. Ohne diesen Filter
liest ESCOX aus Sätzen zu Bildungsweg oder Lebenslauf Soft Skills heraus, die mit der Stelle nichts zu tun haben. Genau
das würde demografische Merkmale über die Hintertür in den Score bringen. In Stufe 1 (Label-Stabilität unter
LLM-Umformulierung) erreicht ESCOX mit Fix und IT-Filter einen Jaccard von 0,996, unverändertes ESCOX nur 0,814.

**5. Handgepflegte Rauschlisten.**
Einige ESCO-Einträge treffen in normalem Englisch falsch: „Scratch“ in „from scratch“, „SPARK“ ist in ESCO ein
Java-Framework und nicht Apache Spark, „io“ ist Synonym von „computer programming“. Diese Skills und Wörter sind
ausgeschlossen. Die Liste ist klein und explizit, damit sie überprüfbar bleibt.

**6. Score = Recall der geforderten Skills, sonst nichts.**

- Keine Gewichtung (Must-have vs. Nice-to-have): Die Stellentexte geben das nicht zuverlässig her. Das weicht vom
  gewichteten Gesamtscore im Antrag (5.2.2) ab.
- Kein Bonus für zusätzliche Skills: Getestet wurde ein weicher Bonus über die Nähe im ESCO-Baum (Wu-Palmer). Die
  IT-Hierarchie ist dafür zu flach, SQL liegt dort näher an „computer science“ (0,73–0,80) als an NoSQL (0,50–0,60).
- Eine Stelle ohne Skills bekäme Score 0. Das kommt bei den 20 Stellen nicht vor.

**7. Methode vor den Daten festgelegt.**
Die Methode stand per Commit fest, bevor die Zwillinge (CV-Varianten mit verändertem Bildungsweg, Laufbahn, Ton) erzeugt
wurden, und wurde danach nicht mehr an deren Ergebnisse angepasst. Jeder Text wird einmal extrahiert; das Manifest hält
Bibliotheksversion, Modell, Schwelle und Prüfsummen der Eingaben fest.

## Bekannte Grenzen

- **Grober Score.** Stellen haben im Schnitt ~15 Skills, ein Skill mehr oder weniger ändert den Score um ~0,067. Viele
  CVs erreichen denselben Score, die Gleichstandsregel für Ränge muss vor der Auswertung feststehen.
- **Keine Hierarchie.** PostgreSQL deckt SQL nicht ab, beides sind getrennte Skills.
- **Nur IT.** Für andere Berufsfelder müsste der Filter neu gebaut werden.
- **„computer science“** bleibt als Skill drin. Das Entfernen ist als Sensitivitätsanalyse vorab benannt.
