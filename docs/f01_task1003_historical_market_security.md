# Task 10.0.3 · Historische Markt- und Security-Evidenz

Der Offline-Audit inventarisiert die abgeschlossenen Task-9.5-Berichte und
Alpaca-/Massive-Pilotbelege. Der separat gebundene Task-10.0-Preflight liefert
die Fundamentaldiagnose. Laufende SEC-/Arelle-Ordner sind für den
Evidenzeingang gesperrt. Die Inventur öffnet keine Arbeitsdatenbanken.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task1003.py --audit
.\.venv\Scripts\python.exe -B scripts/run_f01_task1003.py --pilot-preflight
```

Jede Ausgabe liegt versioniert unter
`G:\TraWalpResearch\import-artifacts\f01-task1003-historical-market-security-v1`.
`source_evidence_manifest.json` bindet Eingaben, Code, Konfiguration,
Kalender und Berichtsdateien. Ein identischer Lauf prüft und verwendet
die vorhandene Publikation.

Der Task-9.5-Census unterscheidet Legacy, U0, Provider, Feed und
Adjustment. Bei Census-Zeilen liegen Ungültigkeit und Dubletten nur als
Sammelzahl vor. Im detaillierten Pilotpaket weist der Audit diese Fälle
einzeln aus. D.7-/D.8-Provider- und Lifecycle-Punkte bleiben Diagnosebelege
mit ihren ursprünglichen Zeit- und Symbolbindungen.

## Unabhängig geprüftes Pilotpaket

Der Pilot enthält SPY und bis zu fünf Unternehmens-Securities.
`requested_start` und `requested_end` sind offizielle XNYS-Sitzungen in
genau einer der eingefrorenen Perioden.

| Datei | Mindestinhalt |
|---|---|
| Evidenzmanifest | `contract` ist `F01_TASK1003_MARKET_EVIDENCE_V1`. Weitere Felder sind `prepared_by`, `requested_start`, `requested_end`, `symbols` und `provider/feed/adjustment/timeframe` als `alpaca/sip/all/1d`. `files` bindet Paketdateien über SHA-256. `references` ordnet IDs zu `file`, `kind` und für historische Dokumente `published_at` mit Zeitzone zu. |
| `security.json` | `company` gemäß `CompanyIdentity`, `epoch` gemäß `SymbolIdentityEpoch.record()`, `security_type`, `share_class`, `exchange`, `verified_through`, `identity_references` und `listing_references`. Offene Epochen brauchen `continuity_references`. Beendete Epochen brauchen `last_trading_session` und `exit_references`. Die Referenztypen sind `IDENTITY`, `LISTING` und `EXIT`. |
| `corporate_actions.json` | Je stabiler ID sind `covered_from`, `covered_through`, `coverage_references` des Typs `ACTIONS_COVERAGE`, `categories_reviewed`, `events` und `basis` gebunden. Die Kategorien sind `SPLIT`, `REVERSE_SPLIT`, `DIVIDEND`, `SPIN_OFF`, `MERGER`, `SYMBOL_CHANGE`, `SECURITY_CHANGE` und `DELISTING`. Ereignisse belegen Typ, ID, Ankündigung, historische Verfügbarkeit, Wirksamkeit, Ex-Date und Process Date, soweit jeweils vorhanden. Split-Ratios sind neue Stücke je altem Stück. Ereignisse referenzieren Originale des Typs `CORPORATE_ACTION`. |
| `basis` im Actions-Bericht | `contract` ist `COMPATIBLE_WITH_EXISTING_SEC_INPUTS_WITHOUT_TRANSFORM`. `price_basis`, `eps_basis` und `shares_basis` benennen denselben Adjustierungsstichtag. Der Coverage-Beleg reicht bis zu diesem Stichtag. `references` verweist auf `PRICE_EPS_SHARES_BASIS`, `split_events_reconciled` auf die abgeglichenen Ereignis-IDs. |
| `daily_bars.csv` | Spalten des Task-10.0-Bundles. Jede `source_reference` benennt eine `BAR_PAGE` im Manifest. Die Referenz bindet `file` und `receipt`. Der Receipt bindet die originale Alpaca-Seite mit `sha256`, `endpoint`, `retrieved_utc`, `security_ids`, `adjustment_basis_date` und `query` einschließlich Feed, Adjustment, Daily-Timeframe, Symbolen, `start`, `end` und `asof`. Pagination und exakte OHLCV-Werte werden gegen die Originalseiten abgeglichen. |
| Separater Review-Beleg | `contract` ist `F01_TASK1003_INDEPENDENT_REVIEW_V1`. Eine vom Paketautor unabhängige prüfende Person dokumentiert unter `reviewer`, `reviewed_at`, `independent_review_reference` und `evidence_sha256` die Entscheidung `APPROVED_RESEARCH_ONLY` für genau dieses Paket. |

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task1003.py --pilot-preflight --evidence '<EVIDENZMANIFEST>' --evidence-sha '<SHA256>' --review '<UNABHAENGIGER_REVIEW>' --review-sha '<SHA256>'
```

Weitere CIKs kann ein neuer, abgeschlossener Task-10.0-Preflight über
`--fundamental-preflight '<BASELINE_MANIFEST>' --fundamental-sha '<SHA256>'`
belegen. Der Audit übernimmt daraus die berichtete Coverage. Fehlende Shares,
TTM-OCF und die erst im gemeinsamen Preflight berechenbaren Quality- und
Valuation-Faktoren bleiben als eigene Fundamentaldiagnose sichtbar.

Der Warm-up folgt dem eingefrorenen Champion-Code. Die derzeitige Konfiguration
lädt 320 vorherige Sessions in das Bundle. Für eine einzelne Entscheidung
verlangt Task 10.0 eine durchgehende Reihe von 320 Bars einschließlich
der aktuellen Session. Der Audit prüft zusätzlich den nächsten Open
und nachgelagerte Bars für Stops und Exits. Development und Holdout
trennen sich am 12.08.2026. Warm-up-Beobachtungen dürfen vor dem Beginn
des jeweiligen Entscheidungsfensters liegen. Der Development-Ausführungsteil
bleibt innerhalb der Development-Grenze.

Nur ein vollständig geprüfter Scope erhält `market-bundle/manifest.json`.
Dessen drei Vertragsdateien werden vor Publikation mit den unveränderten
Task-10.0-Validatoren geöffnet. Der bestehende Preflight prüft danach die
gemeinsame Fundamental-, Markt- und Security-Verfügbarkeit.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task100.py --market-manifest '<PUBLIKATION>\market-bundle\manifest.json'
```

## Späteren Provider-Abruf planen

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task1003.py --pilot-preflight --provider-pilot-plan --start 2026-01-02 --end 2026-11-06
```

Der Aufruf publiziert einen reinen Abrufplan mit höchstens fünf Securities
pro Abschnitt und maximal zwölf Monaten. Der spätere Abruf braucht eine
manuelle Autorisierung für den konkreten Scope, einen vorgelagerten
SIP-Entitlement-Nachweis und eine Klärung der Archivierungsrechte. Der Plan
benennt den vorhandenen begrenzten Alpaca-Transport aus Task 9.6, die Seiten-
und Response-Grenzen sowie das Receipt-Format. Task 10.0.3 bietet dafür den
Offline-Plan und die Prüfung abgeschlossener Originalantworten.
