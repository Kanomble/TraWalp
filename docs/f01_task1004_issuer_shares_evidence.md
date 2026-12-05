# Task 10.0.4 · Historische Issuer-Shares-Evidenz

Der Offline-Audit liest einen explizit ausgewählten und gehashten
Task-10.0.1-Abschluss. Der Output liegt versioniert unter
`G:\TraWalpResearch\import-artifacts\f01-task1004-issuer-shares-evidence-v1`.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task1004.py --manifest '<TASK1001_MANIFEST>' --sha256 '<MANIFEST_SHA256>'
```

`--filing CIK/ACCESSION` beschränkt die Auswertung auf benannte Filings.
Der Schalter ist wiederholbar. Ohne `--filing` prüft der Runner den
gesamten gebundenen Snapshot. `--snapshot-only` liest die publizierten
Beobachtungen ohne erneut in die referenzierten Archivshards zu schauen.
Schlussfolgerungen über ungemappte Konzepte, Titelnachweise und
tatsächliche Originalbindungen sind in diesem Modus entsprechend
eingeschränkt.

Der Runner verlangt einen abgeschlossenen Research-Snapshot und dessen
Manifest-Hash. Audit-only-Artefakte, Arbeitsdatenbanken und unvollständige
Checkpoints liefern den Status `AWAITING_COMPLETED_FUNDAMENTAL_SNAPSHOT`.
Bei einer expliziten Archivprüfung verwendet er nur die im versiegelten
SQLite-Export pro Filing gebundenen Shard- und Receipt-Pfade. Die SQLite-
Datei wird im schreibgeschützten Immutable-Modus geöffnet. Es findet
keine Neuverarbeitung durch Arelle statt.

## Lesart der Ergebnisse

- `shares_raw_inventory.csv` enthält die gebundenen Originalvorkommen
  samt Wert, Einheit, Messzeitpunkt, SEC-Acceptance, Kontext, Dimensionen
  und bisheriger Zulassung. Ein fehlender XBRL-Treffer schließt eine
  ungetaggte Angabe im Filing nicht aus.
- `dei_gaap_date_comparison.csv` trennt abweichende Stichtage von
  widersprüchlichen Zahlen am selben Stichtag. Der Prüfpfad führt
  gewichtete, genehmigte, ausgegebene, Treasury- und Preferred Shares als
  eigene Kategorien. Aktienklassen werden weder zusammengelegt noch auf
  einen anderen Stichtag übertragen.
- `issuer_share_class_matrix.csv` unterscheidet den beobachteten
  registrierten Titel von einem unabhängigen Nachweis aller gelisteten
  und ungelisteten wirtschaftlichen Common-Klassen.
- `shares_pit_coverage.csv` trennt die veröffentlichten Originalintervalle
  von diagnostischen Intervallen für zurückgestellte Werte. Eine spätere
  Revision darf ein früheres Intervall begrenzen. Sie erhält dadurch
  keine Zulassung für einen früheren Bewertungsstichtag.
- `coverage_improvement_scenarios.json` zählt hypothetische Kandidaten
  separat. Die beiden versionierten Regelvorschläge in
  `shares_rule_candidates.json` erteilen keine neue Accounting-Zulassung.

## Optionale, unabhängig gebundene Nachweise

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task1004.py --manifest '<TASK1001_MANIFEST>' --sha256 '<SHA256>' --filing '0000789019/0000950170-23-014423' --market-audit '<TASK1003_SOURCE_EVIDENCE_MANIFEST>' --market-sha256 '<SHA256>'
```

Ein unvollständiger Markt-Audit liefert diagnostische Action-Beobachtungen.
Erst ein vollständig qualifiziertes Task-10.0.3-Bundle kann Preis-, Zeit-
und Security-Evidenz für die Marktkapitalisierung liefern.

Optional bindet `--class-evidence '<KAPITALSTRUKTUR_REVIEW>'` zusammen
mit `--class-sha256 '<SHA256>'` einen unabhängigen, bereits geprüften
Kapitalstrukturbeleg. Der Vertrag
`F01_TASK1004_CAPITAL_STRUCTURE_REVIEW_V1` verlangt
`decision=REVIEWED_RESEARCH_EVIDENCE`, den
`fundamental_manifest_sha256`, getrennte `prepared_by` und
`reviewed_by`, den Prüfzeitpunkt `reviewed_at` und die gehashten
Quellmitglieder unter `files`. Jeder Eintrag unter `filings` bindet
`filing`, `cik`, `observation_ids`, `security_id`,
`economic_common_class_count`, `listed_and_unlisted_classes_reviewed`,
die Zeitgrenzen `valid_from` und `valid_through`,
`publicly_available_at` und `capital_structure_source`.
Für eine preisgebundene Bewertung müssen zusätzlich
`market_audit_sha256`, `shares_basis_date` und ein gehashter
`price_basis_source` zur konkreten Beobachtung passen.

Die Marktkapitalisierungsprüfung verwendet das vorhandene Champion-F-
Berechnungsmodul nur für bereits zugelassene Shares und eine gebundene
historische Valuation-Session. Splits zwischen Messung und Bewertung
sowie spätere Kapitalmaßnahmen im Preis-Adjustierungsmaßstab werden
explizit ausgewiesen. Der Audit nimmt keine automatische
Split-Umrechnung vor. Der gemeinsame Task-10.0-Preflight bleibt die
Voraussetzung für die Prüfung aller Champion-Eingänge.
