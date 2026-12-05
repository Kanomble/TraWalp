# TraWalp · Living Project State

## 1. Executive Summary

TraWalp ist ein lokales Python-/SQLite-System für Aktie-Screening, Point-in-Time-Fundamentaldaten, Strategieforschung, portfolioorientierte Simulation und isolierte Forward-Beobachtung. Die eingefrorene Strategiereferenz ist **F/configured/C1**. Seit Task 10.0 dienen die bisherigen Champion-Backtests nur als historische Implementierungs- und Reproduktionsbelege. Der neue Profitabilitätsnachweis erfordert eine unabhängige SEC-Research-Baseline. Eine operative Champion-, Broker- oder Canonical-Cutover-Freigabe liegt in den geprüften Quellen nicht vor.

Der neue Canonical-A-V1-Pfad funktioniert für einen real verifizierten Sieben-Emittenten-Research-Bestand. E.13 rekonstruiert fachlich freigegebene Fundamentalwerte aus exakt gebundenen Original-Filings und bewertet ihre damalige Verfügbarkeit. Für 50 Emittenten liegt ein separater historischer Fundamental-Research-Bestand vor. Ein Symbol- und Markt-PIT-Join für Trading steht aus. Champion F konsumiert weiterhin Legacy-Fundamentalfeatures des Screeners. Offline-Proben zeigen, dass der Filing-Tagesfilter vorzeitige Signale und die bestehende Faktor-Gewichtsumverteilung andere Rangfolgen ermöglichen. [Architekturindex](f01_research_architecture_index.md) · [E.5 PIT-Audit](../reports/f01_historical_pit_qualification_audit.md) · [Champion-Audit](</G:/TraWalpResearch/import-artifacts/f01-task982-champion-missingness-v1>)

## 2. Current Status

**Aktualisiert am 05.12.2026 · Task 10.0.2.3.** Branch `SEC-integration`, sauberer Ausgangs-HEAD `bbac7916406f45ab93440b64041b4c02b80ed22a`, Implementierung im uncommitteten Arbeitsstand. Alle 14 lokal reparierbaren DTS-Filings wurden im isolierten Bestand vollständig mit Arelle extrahiert. Der schreibgeschützte Übergabecheck ist erfolgreich. Die aktive Verarbeitung wurde nicht umgestellt. [Recovery-Runbook](f01_task10023_historical_dts_reintegration.md)

| Gegenstand | Implementierung | Belegte Validierung | Freigabe oder Grenze |
| --- | --- | --- | --- |
| Core, A–F, F/configured/C1 | `IMPLEMENTED` | `VALIDATED_REAL_DATA` in gebundenen historischen Läufen | `RESEARCH_ONLY`; keine neue aktuelle qualifizierte Forward-Rangliste |
| Shadow und Observation | `IMPLEMENTED` | `TESTED_OFFLINE`, reale Readiness-Abfragen historisch dokumentiert | `BLOCKED`; der verlinkte reale Observation-Gate meldet `OBSERVATION_BLOCKED` |
| SEC-Bulk und Arelle | `IMPLEMENTED` | `VALIDATED_REAL_DATA` auf veröffentlichtem Bulk und 339 Filings | `RESEARCH_ONLY`; durchgehende fachliche und PIT-Abdeckung `PARTIAL` |
| Canonical E.11 und E.13 | `IMPLEMENTED` | `VALIDATED_REAL_DATA`, `PARITY_VERIFIED`, 77 Anker, drei freigegebene Regeln | `RESEARCH_ONLY` in exakter Daten- und Reader-Bindung |
| Historischer Fundamental-PIT | `IMPLEMENTED` | `VALIDATED_REAL_DATA` für sieben fest gebundene Issuer | `PARTIAL`; Marktdaten und historisches Trading-Universe separat |
| Copy-Rehearsal G0–G6 | `F01_LEGACY_MIGRATION_RETIRED` | Historisch G3 `G3_COMPLETE`, G6 `PASS`, V2-A für gebundenen Snapshot | Aktiver Rehearsal-Pfad entfernt. Original-Rehearsal-Bytes lokal nicht verfügbar. |
| G4 und V2-Scopes | `IMPLEMENTED` | `VALIDATED_REAL_DATA`; Scope A für gebundenen Snapshot belegt | Historisches G4 bleibt `INSUFFICIENT_EVIDENCE`. Scopes B/C offen, D `NOT_RELEASED` |
| G5-Integration | `IMPLEMENTED` | `TESTED_OFFLINE` | `BLOCKED`; keine unabhängige reale G5-Abnahme in der gültigen Belegkette |
| Historische Security und SIP | `IMPLEMENTED` für Adapter, Referenzen und Diagnose | `VALIDATED_REAL_DATA` für begrenzte lokale Stichproben | `PARTIAL`; Handelbarkeit, Vollständigkeit, Lizenz und Warm-up separat |
| 50-Issuer-Preflight | `F01_HISTORICAL_50_BATCH_PREPARATION_READY` | Offline-Regressionen, 50 CIKs und erster Review-Batch mit 20 Accessions | Acquisition und Import separat gesperrt. 0/50 historisch trading-qualifiziert. |
| Task 9 Filing-Pipeline | `TASK9_MANUAL_EXECUTION_READY` im V1-Scope | 85 gezielte Offline-Tests, inklusive synthetischer Arelle-, Import-/Replay-, Recovery- und E.13-Proben | `REAL_DATA_ACQUISITION_AND_INGESTION_PENDING_MANUAL_EXECUTION`. Ein NKE-Filing als erster Vorschlag. |
| NKE-DTS-Reparatur | Tatsächlich geladene DTS-URIs aus gebundener Quarantäne fließen in die lokale Closure ein. | Vier gezielte Offline-Tests und lesender Realabgleich von 22 auf 23 externe Abhängigkeiten. | Neue Selection im bestehenden Job. Reale Extraktion, Zulassungen und Import stehen aus. |
| Auto-Admission V1 | Separate Maschinenentscheidung mit Evidence-Digest, erneuter Prüfung und unabhängigem Importgate. | NKE-Originale, Closure und Shard lesend geprüft. Zwei Facts gleichen dem manuellen Review. | Historische NKE-Selection dient nur dem Preflight. DB-Inhalt und nutzerberichtete Receipt-/Reader-Ergebnisse bleiben unabhängig unverifiziert. |
| Zweites NKE-Filing | Job f01-task9-nke-02 mit lokaler Source-, DTS- und Extraction-Evidenz. | Task 9.5 bestätigte vier Facts, vier Occurrences, zwei Receipts und die höchste Dataset-Version 3. | Reales Replay und E.13-Erfolg für das Folgefiling stammen aus der Nutzerbaseline. Task 9.5 prüfte den Storage lesend. |
| Companyfacts Bulk-Staging | F01_D6_COMPANYFACTS_STAGING_V1 veröffentlicht. | SQLite-SHA-256 und 120.477 retrospektive Kandidaten bestätigt. | UNVERIFIED_COMPANYFACTS_RESEARCH_STAGING. Original-PIT und Canonical separat. |
| Historische Readiness | AUDIT_COMPLETE_PLAN_ONLY | D.6 und SPY lesend inventarisiert. | Vollständiger technischer oder PIT-qualifizierter D.6-Start unbelegt. [Task-9.5-Audit](f01_task95_historical_data_readiness.md) |
| Historische Beschaffung | Task 9.7 real `PARTIAL_BLOCKED` | 2.918 verifizierte Originalsets aus 2.952 erwarteten Filings. 2.334 vollständige Extraktionen einschließlich der Pilotfälle, 339 archivierte Reuses und 3.920.481 Rohbeobachtungen in den ausgewiesenen neuen Shards. | 245 verifizierte Filings ohne vollständige Extraktion und 34 fehlende Originalsets. [Task-9.7-Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task97-historical-sec-backfill-v1/reports/39ac8e390aa373f9129cf5db/manifest.json>) |
| Historische SEC-Recovery | Task 9.7.1 real `COMPLETE_WITH_ACCEPTED_GAPS` | 2.924 verifizierte Originalsets und 2.915 Filings mit Extraktionsevidenz aus 2.952 erwarteten Filings. Darunter 242 Reparaturen und 339 archivierte Reuses. | 37 zurückgestellte Fälle, davon 14 potenziell materielle Periodenlücken. [Recovery-Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task971-recovery-v1/239f492fa819eb3b/manifest.json>) |
| Historische Fundamentalqualität | Task 9.8 real `COMPLETE_WITH_QUALITY_GAPS` | 50 CIKs, 2.911 gebundene Berichtsslots, 1.922 Filings mit qualifizierter eigener Periodenbeobachtung. 5.171 Accounting- und 4.734 strikte Originalversionsbeobachtungen. | Der Sechs-Metriken-Benchmark erreicht höchstens ein Unternehmen gleichzeitig. SEC-Horizont 01.01.2010 bis 20.11.2026. [Task-9.8-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task98-fundamental-quality-v1/e549746276de34a3/manifest.json>) |
| Konservative Accounting-Erweiterung | Task 9.8.1 real `COMPLETE_WITH_ACCOUNTING_GAPS` | 7.126 neue Research-Regelbeobachtungen, davon 7.075 mit strikter Originalversionsevidenz. Gleichzeitige Sechs-Metriken-Abdeckung für höchstens fünf Firmen, bei gleicher Definitionssignatur für höchstens vier. | Bisheriger strikter Benchmark weiterhin höchstens eine Firma. Freigabestatus weiter Research. [Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task981-accounting-qualification-v1/287f0851ceb6ca6f/manifest.json>) |
| Champion F Missingness | Task 9.8.2 `COMPLETE_WITH_MATERIAL_FINDINGS` | 77 Offline-Tests. Gewichtsumverteilung wechselte die simulierte Einzelslot-Position. Filed-Tag kann vor der Acceptance einen OCF-Gate-Pass liefern. | `PIT_RISK` und wirtschaftliche Befunde bleiben als Änderungsvorschläge separat. [Audit-Bericht](</G:/TraWalpResearch/import-artifacts/f01-task982-champion-missingness-v1/f850ef9b33b55f7d/champion_f_missing_data_audit.md>) |
| Champion F PIT-Vergleich | Task 9.8.3 `COMPLETE_WITH_PIT_DIFFERENCES` | 42 von 130 gebundenen Filing-Zeilen liegen nach dem ersten vom Filed-Tag erreichbaren Handelsschluss. Eine Änderung der Scores im historischen Timing-Vergleich. | Auf 21 fokussierten Entscheidungszeilen keine belastbare strikte Trade-Aussage. Separate U0- und Aktivierungsfreigabe. [Abschlussbericht](</G:/TraWalpResearch/import-artifacts/f01-task983-champion-pit-hardening-v1/280578d69f241f75/final_report.md>) |
| Neue SEC-Baseline für Champion F | Task 10.0 `COMPLETE_WITH_DATA_GAPS` | Strikt 4.072 Originalintervall-Beobachtungen aus 47 CIKs. Erweitert 9.825 aus 50 CIKs. | Backtest `NOT_EXECUTED`. Fehlende qualifizierte Issuer-Shares und kein gebundener historischer Security-/Markt-Join. [Preflight](</G:/TraWalpResearch/import-artifacts/f01-task100-champion-sec-rebaseline-v1/09519799d8eb01c3a062/final_report.md>) |
| SEC-Research-Erweiterung | Task 9.9 `IMPLEMENTED` | Zweimal reproduzierter Dry-Run mit 40 CIKs und 2.628 Originalzielen. 105 Fälle getrennt zur Metadaten-/Amendment-Prüfung. | Erster realer Lauf und spätere Nachtplanung separat. Originalbeschaffung im isolierten Research-Scope. [Runner](../scripts/run_f01_task99.py) |
| SEC-Fundamentaleingänge für Champion F | Task 10.0.1 `IMPLEMENTED` | Historischer Build mit 2.952 gebundenen Filing-Identitäten im 50er-Scope. Die veröffentlichte SQLite-Datei wurde für Task 10.0.4 per SHA-256 verifiziert. | `COMPLETE_WITH_EXTRACTION_GAPS`. Die geprüfte Publikation enthält keine qualifizierten Shares mit Original-/PIT-Evidenz. [Snapshot-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task1001-fundamental-expansion-v1/6e1a5ff33a747b1e391ca7a8/manifest.json>) |
| Automatisch verkettete SEC-Ingestion | Task 10.0.2 `IMPLEMENTED` | Erster realer Batch mit 2.479 verifizierten Originalen, 138 nicht verfügbaren Originalsets und elf lokalen Reviews veröffentlicht. Der gebundene Processing-Bericht weist 543 Extraktionen und 56 DTS-Blocker aus. | Research-Snapshot des ersten Batches im gebundenen Ingestion-Bericht noch nicht veröffentlicht. [Acquisition-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task99-sec-expansion-v1/batches/5a2a98e7acd853ed/manifest.json>) |
| Recovery temporärer SEC-Fehler | Task 10.0.2.1 `IMPLEMENTED` | Offline getestete HTTP-Recovery und 404-Diagnose. Reale Diagnose am Ingestion-Lock gestoppt. | Realer Recovery-Aufruf ausstehend. Nach dem gemeldeten Stand sind 17 HTTP-502- und 13 HTTP-504-Fälle Kandidaten. [Runbook](f01_task99_sec_expansion.md) |
| Historische DTS-Ursachen | Task 10.0.2.2 `COMPLETE_DTS_DIAGNOSIS` | 56 Originalsets und Closure-Bindungen offline nachgeprüft, 17 fehlende Original-URIs. | Lokale Recovery für 14 Filings belegbar. IFRS-Quellen und die Behandlung der 33 HTML-Filings stehen separat aus. [Runbook](f01_task99_sec_expansion.md) |
| Historische DTS-Recovery | Task 10.0.2.3 `COMPLETE_LOCAL_DTS_RECOVERY` | 14 verifizierte Offline-Arelle-Shards mit 10.894 Rohbeobachtungen. Cache-Übergabe für alle 14 lesend geprüft. | Übergabe und Accounting-Prüfung ausstehend. Neun IFRS- und 33 HTML-Fälle bleiben außerhalb des Recovery-Scope. [Recovery-Manifest](</G:/TraWalpResearch/f01-dts23/f25d5817aee5067fc2bb8538/manifest.json>) |
| Historischer Markt-/Security-Pilot | Task 10.0.3 `IMPLEMENTED` | Realer Offline-Audit und deterministischer Wiederaufruf. Der synthetisch geprüfte Bundle-Pfad besteht den vorhandenen Task-10.0-Validator. | Reale qualifizierte Epochen und Development-/Holdout-Fenster fehlen. Kein Markt-Bundle veröffentlicht. [Abschlussbericht](</G:/TraWalpResearch/import-artifacts/f01-task1003-historical-market-security-v1/511a9c70e7cbd03cbe5a308f/final_report.md>) |
| Historische Issuer-Shares | Task 10.0.4 `COMPLETE_RESEARCH_AUDIT` | Sechs gezielt geprüfte Filings, davon fünf mit gebundenem Shard. Zwei abweichende DEI-/GAAP-Stichtage und drei Emittenten mit mehreren dokumentierten Common-Klassen. | Null neu qualifizierte Shares und null belegte Market-Cap-Zeitpunkte. [Abschlussbericht](</G:/TraWalpResearch/import-artifacts/f01-task1004-issuer-shares-evidence-v1/62367d0b9dbbcb7f61279604/final_report.md>) |
| Kapitalstruktur- und Markt-Pilot | Task 10.0.5 `COMPLETE_EVALUATION_WITH_EVIDENCE_GAPS` | MSFT und SPY vom 18.01.2022 bis 11.05.2023, je 331 XNYS-Sitzungen. Originales Microsoft-Filing aus dem abgeschlossenen Bestand lesend nachgeprüft. | Unabhängige Common-Klassen-, Security- und Adjustierungsevidenz offen. Je null qualifizierte SIP/all-Originalsessions. Abruf ist geplant und wurde nicht ausgeführt. [Abschlussbericht](</G:/TraWalpResearch/import-artifacts/f01-task1005-targeted-capital-market-evidence-v1/5077d2725c8fd29f760e5b30/final_report.md>) |
| Produktiver Cutover | `PLANNED` als gesonderte Entscheidung | `UNKNOWN` | `BLOCKED`; V2-D `NOT_RELEASED` |

Die letzten vorhandenen Real-Gates wurden für diese Baseline nicht erneut gestartet. Der aktuelle Betriebszustand eines eventuell extern betriebenen Journals oder Brokerkontos ist `UNKNOWN`. [Freigabematrix](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/status_matrix.csv>) · [Acceptance V2](f01_acceptance_v2.md) · [Observation-Gate](../reports/shadow_pre_inception_final_audit.md)

## 3. Project Goals & Scope

Ziel ist ein reproduzierbarer lokaler Research-Bestand, in dem Fundamentalwerte, Kurse und handelbare Wertpapiere zum damaligen Entscheidungszeitpunkt zusammenpassen. Die erste erweiterte Kohorte umfasst 50 Emittenten und den separat behandelten Benchmark SPY. Kostenlose Quellen und lokale Datenhaltung sind Projektvorgaben. Dokumentierter Tarif, erfolgreiche Datenantwort, Lizenz zur Aufbewahrung und fachliche Zulassung sind eigenständige Nachweise.

Historische Strategieaussagen setzen geprüfte Inputs und einen dokumentierten Universe-Scope voraus. Produktionsausführung, Live-/Paper-Brokerfreigabe, Portfolioerweiterung und App-Betrieb bleiben getrennte spätere Entscheidungen. [D.6 Zulassung und Datenbedarf](../reports/f01_historical_security_50_issuer_preflight_audit.md) · [D.8 Marktvertrag](f01_alpaca_historical_sip_coverage.md)

## 4. System Architecture

| Ebene | Tatsächliche Komponenten | Datenfluss und Grenzen |
| --- | --- | --- |
| CLI und Konfiguration | [`cli.py`](../src/trading_system/cli.py), [`config.py`](../src/trading_system/config.py), [`strategy.yaml`](../config/strategy.yaml), [Packaging](../pyproject.toml) | `trading-system` lädt Settings und expliziten Workflow. Strategie-, Risiko-, Filter-, Kosten- und Speicherparameter sind zentral. Secrets bleiben außerhalb dieses Dokuments. |
| Operativer Dateneingang | [`alpaca_client.py`](../src/trading_system/data/alpaca_client.py), [`sec_client.py`](../src/trading_system/data/sec_client.py), [`sync.py`](../src/trading_system/data/sync.py), [`database.py`](../src/trading_system/data/database.py) | Asset-Scope und SEC-Beobachtungen speisen Firmen/Facts. Alpaca liefert Daily- und Intraday-Bars. Legacy speichert den Bars-Key `(symbol, timeframe, timestamp)`. |
| Screening und Ranking | [`screener.py`](../src/trading_system/strategy/screener.py), [`scoring.py`](../src/trading_system/strategy/scoring.py), [`screen_strategies.py`](../src/trading_system/backtest/screen_strategies.py) | Lokale Marktbelege und Legacy-Filing-Daten → Universum, Peers und Kennzahlen → F-Quality/Valuation, Hard-Filters und technische Gates → Ranking. Die verfügbare Faktorzahl bestimmt die Score-Gewichte. Weiterhin rangrelevante ungelöste Eingänge können den Forward-Rang sperren. |
| Isolierter Champion-PIT-Vergleich | [Adapter](../scripts/f01_task983_pit.py), [Runner](../scripts/run_f01_task983.py) | Bestehende Filed-Tag-Reader → E.13-Verfügbarkeitsprädikat, exakte qualifizierte Originale und Versionsbindung → unveränderte Champion-Arithmetik. Die begrenzte historische Prüfung verwendet einen gepinnten U0-Ausschnitt mit gebundenen Archiv-Peers. |
| SEC-only Champion-Research | [Adapter](../src/trading_system/research/sec_champion_inputs.py), [Runner](../scripts/run_f01_task100.py) | Task 9.8 und optional Task 9.8.1 → strikte Originalintervalle am XNYS-Schluss → unabhängiger historischer Security-/SIP-All-Join → bestehender Screener und eingefrorene Daily-C1-Engine. Der Standardlauf publiziert Coverage und Status. `--run` braucht ein qualifiziertes Fenster. |
| Portfolio und simulierte Execution | [`engine.py`](../src/trading_system/backtest/engine.py), [Research-Registry](../src/trading_system/backtest/research_registry.py), [Positionsregeln](position-management.md) | Historischer Replay verwendet zeitgebundene Features plus Preise, Risiko, Positionsgröße, Holds, Kosten und Fill-Modell. F-Signale aus abgeschlossenen Sessions setzen nicht rückwirkend Fills. |
| Forward und Shadow | [`forward_market.py`](../src/trading_system/data/forward_market.py), [Readiness](../src/trading_system/shadow/readiness.py), [Admission](../src/trading_system/shadow/admission.py), [Runner](../src/trading_system/shadow/runner.py), [Journal](../src/trading_system/shadow/journal.py) | Separates Alpaca SIP/all/1d-Archiv → STRICT und Inception-Admission → lokales Journal. Observation und Economic haben unterschiedliche Readiness. Shadow erzeugt interne Beobachtungen bzw. modellierte Intents/Fills innerhalb seiner Verträge. |
| Research-Fundamentals | [Bulk-Runbook](f01_sec_bulk_download.md), [Filing Evidence](f01_original_filing_evidence.md), [`canonical_facts.py`](../src/trading_system/data/canonical_facts.py), [`canonical_research.py`](../src/trading_system/fundamentals/canonical_research.py) | Originale / Companyfacts → Parser/Arelle und geprüfte Semantik → isolierter Canonical-Writer/Receipts → beleggebundener E.13-Reader. Legacy ist weiterhin ein eigener, kompatibler Laufzeitpfad. |
| Historische Identitäten | [`security_identity.py`](../src/trading_system/data/security_identity.py), [`security_lifecycle.py`](../src/trading_system/data/security_lifecycle.py), [Security Reference](security-reference.md) | CIK ist die Reporting-Entity. Handelbare Klassen/Security-IDs werden über zeitgebundene Belege, Symbole und Corporate Actions zugeordnet. Punktbeobachtungen bleiben Punkte. |
| 50er-Erweiterung | [Offline-Preflight und Ziel-Lineage](f01_historical_50_research_preparation.md), [Task-9-Architektur](f01_historical_50_ingestion_architecture.md) | D.6/D.11-Bindung → SEC-/DTS-/Arelle-Phasen → manuelle oder evidenzbasierte Admission → separat autorisierter Canonical-Append → Duplicate Assurance und E.13-Grenzprobe. Der zweite NKE-Fall nutzt den vorhandenen Bootstrap. |
| Companyfacts-Staging | [Task-9.4-Vertrag](f01_task94_historical50_bulk_staging.md) | Gebundene D.6-Member → Rohbeobachtungen und konservative Metrikzuordnung → eigener SQLite-Zielordner mit `retrospective_fundamentals` und Coverage pro CIK, Jahr und Metrik. Historische Originale und PIT bleiben eigene Evidenz. |
| Historische Readiness | [Task-9.5-Audit](f01_task95_historical_data_readiness.md) | Gebundene Quellen → Offline-Coverage und Gap-Katalog → separat autorisierbare Beschaffungsblöcke. |
| Beschaffung und Reuse | [Runner](../scripts/run_f01_historical_acquisition.py) | Gebundener 9.5-Plan → Offline-Evidence, Coverage und neuer Preflight je Block → separat autorisierte SEC-/SPY-Operation mit Checkpoint → lokale Original-/DTS-/Accounting-Evidenz. Canonical-Import folgt einem eigenen Vertrag. |
| Wiederverwendbare SEC-Kohorten | [Runner](../scripts/run_f01_task99.py), [Auswahl](../scripts/f01_task99_plan.py) | Publiziertes und hashgeprüftes Submissions-Archiv → CIK-Register und eingefrorener Plan bis zum Quellenstichtag → bestehender SEC-Client mit gemeinsamem persistenten Rate-Limiter → Original-Receipts und atomare Filing-Checkpoints. Das Research-Register speist keinen bestehenden Screen. |
| Historische SEC-Recovery | [One-Shot](../scripts/run_f01_task971.py), [Quellen](../scripts/f01_task971_sources.py), [Coverage](../scripts/f01_task971_coverage.py) | Task-9.7-Reports und Original-Receipts → Lückenplan → lokaler Cache plus exakte Release-Bindungen → selektiver Arelle-Worker und versionsgebundene Checkpoints → Coverage für 50 CIKs nach Periodenjahr mit Filing-Jahr, DEI-Geschäftsjahr und Acceptance. Der erste Audit liest die vorhandenen Shards einschließlich der archivierten Reuses. Ein abgeschlossener Resume prüft das Berichtsmanifest. |
| Historische Fundamentalqualität | [One-Shot](../scripts/run_f01_task98.py), [Evidenz](../scripts/f01_task98_evidence.py), [Klassifikation](../scripts/f01_task98_quality.py), [Berichte](../scripts/f01_task98_reports.py) | Recovery-/Filing-Manifeste plus exakte Accounting-Entscheidungen → ein Shard pro Verarbeitungseinheit → SQLite-Transaktion je Filing → versionierter SQLite-Export und Coverage-Berichte. Vorhandene E.13-Sessionproben werden im historisch gebundenen Scope übernommen. |
| Research-Accounting-Erweiterung | [One-Shot](../scripts/run_f01_task981.py), [Regeln](../scripts/f01_task981_rules.py), [Auswertung](../scripts/f01_task981_reports.py) | Hashgebundener Task-9.8-Export → Ursachenanalyse und selektive Original-Linkbase-Prüfung → atomarer Checkpoint je Filing und Kennzahl → isolierte SQLite-Sichten. Die Originalversionsintervalle verwenden die gebundenen Acceptance-, Filing- und Revisionsdaten aus Task 9.8. |
| Fortlaufende SEC-Fundamentalverarbeitung | [Historischer Runner](../scripts/run_f01_task1001.py), [Batch-Runner](../scripts/run_f01_task99_process.py), [Regeln](../scripts/f01_task1001_rules.py) | Gebundene Archivshards oder verifizierte Task-9.9-Originale → bestehender lokaler DTS-/Arelle-Worker bei tatsächlichem Extraktionsbedarf → transaktionale Klassifikation aller 20 Eingänge → eigener SQLite-Snapshot mit getrennten Qualitätssichten. Task 10.0 kann den Snapshot explizit per Manifest schreibgeschützt einlesen. |
| Automatische SEC-Ingestion | [Task-9.9-CLI](../scripts/run_f01_task99.py), [Orchestrierung](../scripts/f01_task1002_ingestion.py) | Registry-Reihenfolge → verifiziertes Download-Manifest → separater Offline-Worker mit exakter Batch-ID → Task-10.0.1-Checkpoints und versionierte Research-Snapshots → hashgebundener Ingestion-Bericht. |
| SEC-Fehler-Recovery | [Recovery](../scripts/f01_task10021_recovery.py), [Task-9.9-CLI](../scripts/run_f01_task99.py) | Gepinnter offener Batch und vorhandene Locks → zwei persistente Versuche je zurückgestelltem HTTP-500/502/503/504-Filing → bestehender SEC-Client und geprüfter Cache → regulärer Manifest- und Arelle-Pfad. Separate lesende 404-Diagnose. |
| Historische DTS-Diagnose | [Runner](../scripts/run_f01_task10022.py) | Gepinnter Ingestion-Blockerbericht und Acquisition-Manifest → geprüfte Originale, Einstiegspunkte und Closure-Hashes → Vergleich des Arbeitsresolvers mit versiegelten 9.7.1-Bindungen → Offline-Recovery-Plan. |
| Selektive DTS-Reintegration | [Recovery](../scripts/run_f01_task10023.py), [Übergabe](../scripts/run_f01_task10023_activate.py) | Versiegelte Originalarchive und Closure → separater Cache mit exakten URI-Bindungen → isolierter nativer Arelle-Worker → manuell aktivierbare Extraction-Cache-Übergabe für alte Blocker → bestehender Accounting-Resume. |
| Historische Marktqualifikation | [Task-10.0.3-Runner](../scripts/run_f01_task1003.py), [Runbook](f01_task1003_historical_market_security.md) | Abgeschlossener Census und Review-Belege → getrennte OHLCV-, XNYS-, Security-, Action- und Basisprüfungen → Marktdiagnose und unabhängige Fundamentaldiagnose. Ein vollständig geprüftes Paket wird über die bestehenden Task-10.0-Validatoren als Research-Bundle veröffentlicht. |
| Issuer-Shares-Evidenz | [Task-10.0.4-Runner](../scripts/run_f01_task1004.py), [Runbook](f01_task1004_issuer_shares_evidence.md) | Explizit gehashtes Task-10.0.1-Manifest → unveränderlicher SQLite-Snapshot und gebundene Arelle-Shards → Klassen-, Stichtags- und PIT-Diagnose. Der Market-Cap-Check verlangt zusätzlich unabhängige Klassenevidenz und ein qualifiziertes Task-10.0.3-Marktfenster. |
| Begrenzter Market-Cap-Pilot | [Task-10.0.5-Runner](../scripts/run_f01_task1005.py), [Runbook](f01_task1005_targeted_capital_market_pilot.md) | Gebundene Tasks 10.0.3 und 10.0.4 → Kandidat und exakter XNYS-Scope → Nachweisliste und separat autorisierbarer Alpaca-Plan mit Originalreceipts. Bewertung erfordert den vorhandenen Markt- und Kapitalstrukturvertrag. |

Der aktive produktive Pfad und das E.11-Research-Paket teilen Teile der Fachlogik. Die operative Readiness und Provenienz jeder Datenquelle bleiben separate Verträge. [Code-Inventar mit SHA-256](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/architecture_inventory.json>)

## 5. Historical Development Timeline

| Zeitraum | Belegte Entwicklung | Verbleibende Grenze |
| --- | --- | --- |
| 09.–24.08.2026 | Commits initialisieren Sync/Screening, SEC-Normalisierung und SQLite, inkrementellen Screen, historische Daily-Daten, Intraday-Varianten und Strategievergleich. | Frühe Meilensteine sind Codegeschichte. Ein Commit allein belegt keine Daten- oder Betriebsfreigabe. |
| Ende August bis Mitte September | F-Intraday, Robustheit, Kapazität und Lifecycle untersucht. September-Konsolidierung friert F/configured/C1. ORB V1, Intraday Reversal V1 und Market Intraday Momentum V1 bleiben historische abgelehnte bzw. reproduzierbare Research-Artefakte. | Kein automatischer Champion-Wechsel oder Forward-OOS-Beweis. |
| Oktober | Massive-Free-Reference und dauerhafte Rate-Limits, SEC-/Nasdaq-/CIK-Identitätsprüfung, Quarantäne und Pairs-Research. Der 2022-Universe-Audit legt Survivorship-Risiken offen. Rekonstruierter U0-Snapshot erhält eigene Replay-Autorität. | U0 bleibt heutiger Source-Scope. Exaktes U1 ist wegen Intervalllücken geparkt. |
| Ende Oktober bis 13.11. | Shadow-Infrastruktur, Forward-SIP, STRICT-Sharing und Inception-Admission. Task 11A beschreibt Evidence-Schema, 11B atomare Economic-Management-Policy B. | Die reale Evidence-Kette meldet keine zulässige Inception. Kein belegter Brokerbetrieb. |
| 12.–20.11. | Deduplikationsproblem und Champion-Auswirkung untersucht. F01 bewahrt sämtliche Occurrences und historische Projektionen. Kopierprobe G0–G3, G4, getrennte V2-Scopes und G6-Recovery. | Keine pauschale Bereinigung von Alt-Facts. G5, B/C/D und Cutover bleiben getrennt. |
| 21.11. | SEC-Persistence und isolierte DataSynchronizer-Anbindung; kontrollierter Bulk- und Canonical-Bootstrap. Report- und Import-Scope getrennt, BAC und JSM ausgeschlossen. | Offline-Integration belegt, reale G5-Abnahme offen. |
| 22.11. | Offline-Arelle-Verarbeitung lokaler Filings, Taxonomie-/EDGAR-Transformationsregeln, Accounting-Evidenz, E.11 Handoff, E.12 und E.13. | Accounting-Fact-Abdeckung bleibt ungleichmäßig; nur sieben zugelassene Issuer. |
| 22.–23.11. | E.5 rekonstruiert Filed-/Acceptance- und Ablaufereignisse. D.6 bindet 50 historisch begründete Kandidaten, D.7/Zusätze untersuchen kostenlose Provider und Limiter, D.8 zählt SIP- und Warm-up-Gaps getrennt. | 0/50 qualifizierte Trading-Historien. Providerzugriff und Lizenz lassen sich aus Stichproben nicht ableiten. |
| 23.11. | Unter ID 8F.3D.9 wurde der frühere Markt-Runner-Auftrag abgebrochen. Der nachfolgende Codebase-/Storage-Audit unter derselben ID wurde abgeschlossen. D.10 fror die startende Living-State-Baseline ein. | Keine erkennbare Runner-Implementierung aus dem Abbruch. |
| 24.11. | D.11 legt den aktiven Copy-Rehearsal-Pfad still, sichert gleichschlüsselige Canonical-Konflikte ab und erstellt den ersten Offline-Batch für die 50er-Erweiterung. | Neue Source-Gates, Datenbank und Trading bleiben offen. |
| 24.11. | Task 9 übernimmt den zuvor als 8F.3D.12 geplanten Ausbau und implementiert die manuelle Filing-Pipeline. | Erstes NKE-Filing vorgeschlagen. Reale Downloads, Extraktion und Import bleiben manuell. |
| 25.11. | Task 9.5 verifiziert das veröffentlichte Staging und quantifiziert Markt-, Security- und SEC-Lücken sowie die Eingangsanforderungen von C1. | Keine Download- oder Trading-Freigabe. |
| 25.11. | Task 9.6 prüft vorhandene Originalbytes und Arelle-Shards, erweitert die retrospektive Shares-Sicht und bereitet SEC-/SPY-Piloten mit Resume vor. | Erste Providerläufe warten auf Scope-Freigaben. |

[Vollständige Git-Chronologie](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/git_chronology.csv>) · [Quellengebundene Task-Timeline](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/task_timeline.csv>)

## 6. Implemented Components

- **Core:** Workflow-CLI, SQLite-Schema, Sync-Stages, Qualität/Value/Opportunity/Timing, technisches Screening und Ranking, Portfolio- und Fill-Modell. Belegte historische Regressionen und Drawdown-/Kostenanalysen gehören zum jeweiligen Freeze. [Champion-Konsolidierung](../reports/champion_consolidation_audit.md)
- **Market und Security:** Alpaca-Daily/Intraday, explizites Forward-SIP, XNYS-Kalender, Vergleichs- und Gap-Prüfungen, CIK/FIGI-/Lifecycle-Recherche, streng begrenzte Massive-Tools. Ein manueller reboot-aware Recovery-Pfad für den bestehenden Massive-Limiter ist vorhanden und offline getestet; ein erfolgreicher Dry-run ist keine automatische Zustandsänderung. [Daily-Runbook](historical-daily-backfill.md) · [Reboot-Recovery](f01_massive_reboot_recovery_audit.md)
- **SEC-Capture und Canonical:** Retrieval und lokale Bulk-Integrität, Source-Membership-Admission, Original-Filing-Evidenz, versionierte Arelle-Taxonomien/Transformationen, verlustfreie Occurrences, Current/Revision-/Dataset-Versionen, Receipt und Request-Archiv. Canonical-Anbindung des DataSynchronizer im isolierten Pfad ist realisiert und offline getestet. [Integrationsaudit](../reports/f01_data_synchronizer_integration_audit.md)
- **Replay und Zeitsemantik:** E.13 prüft Accepted-/Filed-Zeitpunkte und Periodenkontext, starke Supersession-Bindung für widersprüchliche Amendments und freigegebene E.12-Fallbacks. Nicht belegte Angaben erscheinen mit konkretem Missing-Status. Die Freigabe bindet Regel-, Source-, Schema-, Daten- und Code-Stand. [E.13 Audit](../reports/f01_canonical_research_reader_audit.md)
- **Canonical Deduplication:** Der A-V1-Key und seine partiellen Unique-Indizes gelten weiter. Widersprüchliche Inhalte für denselben Key innerhalb eines Requests werden atomar abgewiesen. Die isolierte Duplicate Assurance prüft Storage und optionale PIT-Zeugen. [Canonical-Vertrag](f01_canonical_deduplication_contract.md)
- **Historische Filing-Aufnahme:** Die Task-9-CLI verbindet manuellen Erwerb und Byteverifikation, DTS, resümierbare Arelle-Shards, zwei typisierte Reviews und einen atomaren Filing-Receipt. Der erste Adapter lässt geprüfte konsolidierte USD-Instant-Facts für Assets und Cash zu. [Runbook](f01_historical_50_manual_ingestion_runbook.md)
- **Historische Daten-Readiness:** Die CLI inventarisiert 50 CIKs und SPY schreibgeschützt und veröffentlicht Coverage, Fundamental-Gaps, C1-Readiness und den priorisierten Backfill-Plan. [Task-9.5-Audit](f01_task95_historical_data_readiness.md)
- **Historisches Reuse und Backfill:** Der neue Runner trennt Datei-, XBRL-, Accounting- und Reader-Nachweise. Er sichert rohe SPY-Seiten und SEC-Dokumente separat. Nur der ausgewählte autorisierte Block kann schreiben. [Task-9.6-Runbook](f01_task96_historical_acquisition_runbook.md)
- **Historische Taxonomien:** `process` löst exakte URIs rekursiv gegen die vorhandene Arelle-Bindung und einen SHA-256-adressierten Cache auf. Native Kataloge und geprüfte Zuordnungen für herkömmliche ZIPs liefern Paketprovenienz. Der separat autorisierte Beschaffungsschritt nutzt Response-Receipts und atomare Checkpoints. Arelle 2.47.5 lädt die geprüften Bytes aus einer isolierten Offline-Cache-Ansicht. [Task-9.6.1-Runbook](f01_task961_taxonomy_resolution_runbook.md)
- **One-Shot für COST/ORCL:** Der Task-9.6.2-Aufruf bindet die Original-Receipts und den Task-9.6.1-Belegsatz. Er prüft offizielle 2012er-Quellen per HTTPS, speichert Antworten und Request-Journale und übergibt den vollständigen DTS an die bestehende Offline-Verarbeitung. Die Task-9.6-Berichtssicht liest die neuen Processing-Reports aus dem separaten Output. [One-Shot-Einstieg](../scripts/run_f01_task962.py)
- **Historischer 50er-Backfill:** Task 9.7 pinnt 2.583 beschaffbare Filings und verarbeitet zunächst 24 Pilotfälle über unterschiedliche Emittenten und Filing-Jahre. Der Scheduler nutzt aktuelle Speicherwerte, Filing-Receipts, gemeinsame Taxonomieobjekte und die vorhandene Offline-Pipeline. Das reale Abschlussmanifest bindet 50.000 HTTP-Versuche und 24 GiB Payload bei maximal 60 Requests pro Minute als Limits seines Laufs. Task 9.7.1 verwendet begrenzte Versuche je URL, die bestehenden SEC-Pausen und eine Speicherreserve. [Backfill-Einstieg](../scripts/run_f01_task97.py) · [Recovery-Einstieg](../scripts/run_f01_task971.py)
- **Wartung:** D.9 erstellte Repository-/Storage-Inventar, Dependency-Graph und Cleanup-Manifest. D.11 entfernte den ausschließlich migrationsbezogenen Rehearsal-Code und verlagerte gemeinsame Research-Fingerprints. [D.9 Abschluss](</G:/TraWalpResearch/import-artifacts/f01-comprehensive-audit-20261123-v1/final_audit.md>) · [Retirement](f01_legacy_migration_retirement.md)

## 7. SEC, Arelle & Fundamental Research

**Task 10.0.4.** In den fünf geprüften Archivshards sind 10 DEI- und 50 GAAP-Instanzbeobachtungen zu ausstehenden Aktien sowie 39 gewichtete Basic- und 30 gewichtete Diluted-Beobachtungen nachweisbar. Bei Apple und Microsoft fallen DEI-Cover-Stichtag und Bilanzstichtag auseinander. Die Kontexte von Nike, Alphabet und Fox belegen mehrere Common-Klassen. Ein Oracle-Amendment bleibt ohne gebundenen Archivshard separat offen. Die zwei hypothetischen DEI-Regelfälle benötigen noch einen unabhängigen Nachweis des gesamten wirtschaftlichen Common-Stock-Umfangs sowie passende historische Kurs-, Security- und Kapitalmaßnahmenevidenz. [Shares-Audit](</G:/TraWalpResearch/import-artifacts/f01-task1004-issuer-shares-evidence-v1/62367d0b9dbbcb7f61279604/final_report.md>)

**Task 10.0.1.** Der Rohdaten-Audit unterscheidet Ausfälle in der Extraktion von nicht gemappten oder fachlich zurückgestellten Beobachtungen. Verwässertes EPS erfordert belegte Einzelquartale und USD je Aktie. Aktienanzahlen benötigen eindeutige Klassenevidenz und zwei übereinstimmende, gleich datierte Originalwerte. Schulden- und Abschreibungspaare benötigen vollständige, disjunkte Original-Rechenbelege. Der Snapshot dokumentiert Acceptance und Versionsgrenzen und bindet Beobachtungen an Originalquelle, Receipt, Shard und Regelstand. TTM, FCF, EBITDA und ROIC stammen aus der bestehenden Fundamental-Engine. [Qualifikationsregeln](../scripts/f01_task1001_rules.py) · [Runbook](f01_task100_sec_rebaseline.md)

**Task 9.8.1.** Die neuen Research-Regeln verlangen dimensionslosen CIK-Kontext, exakte USD-Einheit, passende Originalperioden und gebundene Präsentation im Konzernabschluss. Revenue bleibt je Originalkonzept vergleichbar. Als Teilumsatz eingehängte Konzepte werden ausgeschlossen. Parent-Gewinn und konsolidierter Gewinn sind eigene Definitionen. PPE-Auszahlungen benötigen die belegte negative Verknüpfung zum Investitions-Cashflow und behalten den Originalwert. FCF, EBITDA, ROIC, Total Debt und Shares bleiben im neuen Regelumfang zurückgestellt. Vorhandene E.11/E.13-Evidenz und ihre historischen Sessionproben behalten ihre ursprüngliche Bindung. [Research-Regeln](../scripts/f01_task981_rules.py)

**Task 9.8.** Der neue Offline-Export behält numerische Kandidaten, fehlende Werte und Kontextkonflikte mit Originalreferenz und exaktem Dezimaltext. Eine Accounting-Qualifikation erfordert eine gebundene V1-Entscheidung, einen archivierten Review oder die exakte Übereinstimmung von Shard-Beleg, E.10-Referenz und E.11-Research-Bestand. Der E.13-Import der publizierten Sessionproben bleibt auf deren gebundenen Scope beschränkt. Für FCF, Debt, EBITDA und ROIC gibt es keine neuen Syntheseregeln. Companyfacts-Staging enthält retrospektive Vergleichsevidenz und dient hier nicht als Quelle für historische Werte. [Quality-Einstieg](../scripts/run_f01_task98.py)

**Tasks 9.7 und 9.7.1.** Vom gebundenen realen Abschluss sind 279 Fälle offen. 229 benötigen 16 verschiedene XBRL-US-URIs der Ausgabe vom 31.01.2009, sieben zwei FASB-Supplement-Schemas von 2022 Q3 und sechs einen begrenzten SEC-Retry. Acht weitere Filings melden fehlende Inline-XBRL-Referenzziele und eines fehlende `ix:resources`. 28 gebundene Amendments, davon 15 10-K/A und 13 10-Q/A, bleiben in der manuellen Review-Liste. Für NKE, COST und ORCL sind elf Originalsets mit Periodenende 2010 erneut gegen ihre Receipts geprüft. ORCL hat außerdem ein separates 10-Q/A zum 31.08.2010. [Task-9.7-Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task97-historical-sec-backfill-v1/reports/39ac8e390aa373f9129cf5db/manifest.json>) · [XBRL US 2009](https://xbrl.us/xbrl-taxonomy/2009-us-gaap/) · [SEC-Referenz für FASB 2022 Q3](https://www.sec.gov/data-research/standard-taxonomies/security-based-swap-data-repositories)

**Task 9.6.** 2.664 Dokumente aus 339 Originalsets stimmen mit den gebundenen Dateihashes überein. 337 waren im Task-9.5-Stand als lokal und byteunverifiziert ausgewiesen. 339 bestehende Arelle-Shards und ihre lokalen DTS-Bindungen wurden abgeglichen. 4.234 exakte Facts in 321 Filings sind an die vorhandene E.11/E.13-Evidenz gebunden. Vier NKE-Facts behalten die archivierten Zulassungen. Keine neuen Canonical- oder Original-PIT-Werte. [Lokaler Reuse](</G:/TraWalpResearch/import-artifacts/f01-task96-historical-acquisition-v1/81950c9139bb87880983c70bd1f89e6d2260ed7880c6583191b0209d6c90fa7e/local_reuse_report.json>)

**Task 9.5.** Das reale Staging ist veröffentlicht und hashverifiziert. 2.613 der erwarteten 2.952 CIK-/Accession-Paare fehlen in den geprüften Caches. 337 lokale Einträge sind byteunverifiziert, zwei NKE-Originalsätze gegen ihre publizierten Hashes geprüft. [Task-9.5-Audit](f01_task95_historical_data_readiness.md)

**Task 9.4 Bulk-Preflight.** Alle 50 Companyfacts- und Submissions-Member wurden gegen die D.6-Bindungen geprüft. 1.189.487 Beobachtungen gelesen, davon 1.140.816 im Zeitraum oder undatierbar. 4.591 mehrdeutige Beobachtungen sind aus der normalisierten Sicht ausgeschlossen. Alle 120.477 retrospektiven Kandidaten haben eine Submissions-Acceptance-Bindung. Der Bulk-Pfad qualifiziert keine historischen Originalwerte. Bei 2.613 periodischen Filing-Paaren fehlte ein Verzeichnis im geprüften Cache. 2.585 Accessions erfüllen die Kriterien für 130 offline erstellte Beschaffungsgruppen. [Coverage und Filing-Plan](f01_task94_historical50_bulk_staging.md)

**Task 9.3 Folgefiling.** NKE `0000320187-16-000264` ist der nächste Original-10-Q mit derselben Reporting-CIK. Companyfacts liefert für den 29.02.2016 passende Hinweise auf Assets und Cash. Originale fehlen in den geprüften Caches. Die 23 externen Abhängigkeiten des Referenzfilings wurden erneut lokal gebunden. Die neue Closure erfordert die eigenen Originale. [PowerShell-Runbook](f01_task93_nke_append_runbook.md)

**Task 9 Erstfall.** NKE `0000320187-16-000242` liegt mit `SOURCE_VERIFIED`, 23 externen DTS-Abhängigkeiten, `EXTRACTION_COMPLETE` und veröffentlichten manuellen Reviews vor. Task 9.2 verifizierte die Original-/DTS- und Artefaktbindungen lesend. Assets 22.583.000.000 USD und Cash 3.851.000.000 USD samt Observation-IDs stimmen exakt mit dem manuellen Review überein. Der Nutzer meldete Import in Dataset `f01-research-d2a3d4ecbe8947b8a3be4a15dbbac08b` Version 2, erfolgreichen identischen Replay und E.13 mit zwei Treffern. Die Datenbank blieb in Task 9.2 geschlossen. [Offline-Preflight](f01_historical_50_manual_ingestion_runbook.md)

**Bulk.** Das real vorhandene finalisierte Source-Manifest bindet `pilot01-20261121-175840` und die Originalarchive. Der historische Strukturcensus nennt 20.609 Companyfacts-Members, davon 18.136 strukturell gültig und 2.473 kontrolliert ausgeschlossen. Submissions enthält 999.458 geprüfte Members einschließlich des explizit nicht importierbaren Platzhalters. Die Archive sind aktuelle Provider-Rekonstruktionen; ihre Strukturfreigabe belegt keine historischen Provider-Wertversionen oder fachliche Admission. [Bulk-Finalisierung](../reports/f01_sec_bulk_finalization_audit.md) · [Finales Source-Manifest](</G:/TraWalpResearch/sec-originals/pilot01-20261121-175840/f01_sec_bulk_source_manifest.json>)

**Original-Filings und Arelle.** Aus Companyfacts-Ankern werden Accessions und Originale bestimmt. Der gebundene Arelle-Stand 2.47.5 verarbeitet offline XBRL/Inline-XBRL oder geeignete separate XML-Instanzen. DTS, SEC-Transformationen, QNames, Units, Contexts, Dimensionen, Decimals, Acceptances und Source-Hashes sind getrennt belegbar. Der erweiterte Lauf vom 22.11.2026 erfasste 339 Filings, 476.282 ausgewählte Originalbeobachtungen und 141.449 Zuordnungen. 139.734 waren technisch verifiziert und 1.715 offen. Der Audit berichtete 889 Filing-Issues unterschiedlicher Schwere. Drei alte CAT-Instanzen bleiben wegen DTS unaufgelöst. EdgarTools 6.3.0 ergänzt die Review-Ansicht und lieferte keine zusätzlich qualifizierten Total-Debt-/ROIC-Werte. [Arelle-Runbook](f01_original_filing_evidence.md) · [Erweiterte Evidenz](../reports/f01_extended_accounting_evidence_qualification_audit.md) · [EdgarTools](../reports/f01_edgartools_accounting_standardization_audit.md)

**Semantik.** Raw-Tags, Taxonomie, Provenienz und Abstimmungsregeln bleiben erhalten. Parent-/Consolidated-Income, Total-/Continuing-OCF, Total Debt, Finance Leases und CapEx brauchen passenden ökonomischen Scope. Der E.10-Term-Debt-Teilbetrag ist eine separate versionierte Kennzahl. E.12 ergänzt drei geprüfte Fallback-Regeln ohne Überschreiben belegter Werte oder Vermischen inkompatibler Inputs. ROIC- und EBITDA-Definitionen von TraWalp gelten weiter. [Mapping](../reports/f01_sec_fundamental_mapping_correction_audit.md) · [Semantische Auswahl](../reports/f01_semantic_fact_selection_audit.md) · [E.12](../reports/f01_accounting_fallback_resolver_audit.md)

**Zulassung und nachgewiesene Daten.** Der erste Sieben-Emittenten-Pilot auf `f01-research-adb7d5d14b5b4cf889c8a8e5e63fa185` hat 26.102 Facts/Occurrences. Das getrennte E.11 auf `f01-research-051f55358e844dd0b752ad0c10fa2e84` hat Version 8, sieben Receipts und 26.184 Facts. Beide behalten ihren Scope. AAPL, ACN, CAT, COST, LLY, MSFT und NVDA sind zugelassen. BAC bleibt wegen des Reporting-Entity-Konflikts, JSM wegen Identity-Konflikts ausgeschlossen. Der E.13-Report meldet 77 Paritätsanker, 4.234 gebundene Originalreferenzen, 31 verwendete Fallback-Proofs und null Findings. [Scope V2](../reports/f01_pilot_scope_reduction_audit.md) · [E.11 Handoff](../reports/f01_canonical_accounting_handoff_audit.md) · [E.13 Ergebnis](</G:/TraWalpResearch/import-artifacts/f01-e13-reader-validation-20261122-211700.json>)

**Filing-Lücken.** D.6 maß 2.352 unterschiedliche fehlende periodische Original-Accessions für die erweiterte Kohorte. D.11 fand für diese 2.352 Paare kein Originalverzeichnis im geprüften Cache. Für weitere 336 periodische Paare waren Index- und Dokumentnamen gelistet und die Arelle-Shard-Größen abgleichbar. Originalbytes und neue fachliche Zulassung bleiben unverifiziert. Offene Fachfälle umfassen ACN Issuer Shares, CAT/COST Warm-up-OCF, NVDA PPE-only-CapEx, vollständige konsolidierte Debt-Komponenten und ROIC. E.13-Paritätsanker lieferten Total Debt 4/77, Operating Income 65/77, EBITDA 47/77, CapEx 54/77, OCF 65/77, FCF 46/77 und ROIC 0/77. [D.11 Preflight](f01_historical_50_research_preparation.md) · [D.6 Inventar](../reports/f01_historical_50_preflight.json) · [E.5 Findings](../reports/f01_historical_pit_qualification_audit.md)

## 8. Market Data & Historical Coverage

**Task 10.0.5.** Das erste Pilotfenster bindet Microsoft und SPY vom 18.01.2022 bis 11.05.2023 mit 320 Sessions bis einschließlich Bewertung und 11 nachfolgenden Ausführungssessions. Je 331 Legacy-/U0-Sessions dienen der Diagnose. Für den gewählten Bereich enthält der gebundene Census null qualifizierte SIP/all-Originalsessions. Vier eng eingegrenzte Markt-Datenabschnitte sind geplant. [Offline-Plan](</G:/TraWalpResearch/import-artifacts/f01-task1005-targeted-capital-market-evidence-v1/943aa891453bbf82ad01f7c3/provider_request_plan.json>)

**Task 10.0.3.** Der Offline-Audit behält die Legacy-/U0-Provenienz als unbekannt. Die frühesten technischen Fenster mit SPY und der erforderlichen Ausführungsfolge liegen für AAPL ab 29.10.2021 im Development und ab 13.08.2026 im Holdout. Beide stammen aus Legacy. Keine Quelle trägt im gebundenen Prüfstand ein qualifiziertes Markt-/Security-Fenster. Die Action-Prüfung führt unter anderem die Split-Basis bei AAPL, die Klasse und Shares bei ACN, den letzten Handel und Exit bei TWTR sowie die Ticker-Reuse-Punkte JATT/ZURA. [Audit](</G:/TraWalpResearch/import-artifacts/f01-task1003-historical-market-security-v1/511a9c70e7cbd03cbe5a308f/final_report.md>) · [Action-Evidenz](</G:/TraWalpResearch/import-artifacts/f01-task1003-historical-market-security-v1/511a9c70e7cbd03cbe5a308f/corporate_actions_review.csv>)

**Task 9.6.** SEC- und SPY-Piloten sind ausführbar nach getrennter Autorisierung. Der erste SPY-Block bindet 252 SIP/all-Daily-Sessions vom 04.01.–30.12.2016. Insgesamt fehlen weiter 4.238 SPY-Sessions. Zehn Fenster warten auf Alpaca-Berechtigung, sieben auf eine geeignete Vor-2016-Quelle. 51 Security-/Action-Blöcke und 913 Issuer-Daily-Blöcke bleiben an historische Epochen gebunden. [Task-9.6-Runbook](f01_task96_historical_acquisition_runbook.md)

**Task 9.5.** Ab 2010 umfasst der XNYS-Horizont 4.238 Sessions bis 06.11.2026. Der SIP/all-Plan enthält 217.076 Emittenten-Symbolsessions als Obergrenze und 4.238 fehlende SPY-Sessions einschließlich 320 exakter Vorlaufsessions. Historische Listing- und Exit-Grenzen bestimmen die Bestellmengen. [Task-9.5-Audit](f01_task95_historical_data_readiness.md)

Der D.11 Fundamental-Batch plant ohne vorausgesetzte Trading-Freigabe. Feed, Adjustment, Corporate Actions, Security-Epochen und SPY-Warm-up bleiben eigenständige PIT-Evidence-Gates. [50er-Vorbereitung](f01_historical_50_research_preparation.md)

**Speicherverträge.** Legacy/U0 zählen historisch sichtbare Bars, aber Legacy bindet Feed und Adjustment nicht je Zeile. Der explizite Forward-Vertrag `SIP_DAILY_ALL_FAIL_CLOSED_V1` bindet Alpaca/SIP/all/1d, UTC-Retrieval und Session. Das Archiv dient dem operativen Lookback. Raw, Split und All sind getrennte Preisbasen; IEX ersetzt keine fehlenden SIP-Sessions. Intraday-Replay hat eigenständige Coverage-, Session- und Ausführungsverträge. [Forward SIP](../reports/f_forward_sip_shadow_contract_audit.md) · [Execution Fidelity](../reports/market_execution_fidelity_audit.md) · [Intraday-Runbook](intraday-market-data.md)

**Lokale Belege D.6/D.8.** Im gebundenen Bestand lag Forward bei 1.806.028 Zeilen und 5.892 Labels zwischen 01.08.2025 und 06.11.2026. SPY hat separat im Forward-Bestand 320/1.732 nutzbare Sessions für 2020–20.11.2026, im Legacy-Bestand 1.570/1.732 ab 27.07.2020. Für 2016–2019 fehlen in diesen beiden Beständen die 1.006 SPY-Sessions. D.8 zählt Proben getrennt und lieferte 864 Matrixzeilen und 807 Lückenblöcke für die acht Kontrollen. Die 300 Sessions vor dem Start 2016 vom 23.10.2014 bis 31.12.2015 fehlen lokal. [D.8 Ergebnis](</G:/TraWalpResearch/import-artifacts/f01-alpaca-sip-coverage-2016-2026-v1/f01-alpaca-sip-coverage-2016-2026-v1_summary.json>)

**Provider.** Die protokollierte Alpaca-Probe vom 23.11.2026 weist 25 HTTP-Antworten und kleine historische SIP-Fenster aus 2016/2018/2019/2025 aus. Der historische Basic-Rahmen mit verzögertem SIP ist dokumentiert. Die Tarifzuordnung dieses Laufes und dauerhafte Archivierungsrechte sind in den Probe-Artefakten `UNVERIFIED`. Massive wies Bars aus 2018 und 2022 mit HTTP 403 ab und lieferte neuere Bars sowie einzelne ältere Referenzpunkte. Das ist kein Ersatz für eine lückenlose SIP-Reihe oder einen Security-Master. Die D.8-Schätzung von 73–146 Antwortseiten gilt nur für acht Kontrollsymbole. Der 50er-Download-Runner wurde im abgebrochenen Auftrag nicht erkennbar implementiert. [D.7 Audit](../reports/f01_historical_market_feasibility_audit.md) · [D.8 Vertragsauswertung](f01_alpaca_historical_sip_coverage.md)

## 9. Databases, Migration & Storage

**Task 9.6.** Staging, drei Canonical-Lineages und der Forward-SPY-Eingang wurden gepinnt und lesend geprüft. Veröffentlichte Bestände bleiben unverändert. Neue Reports sind hashgebunden. Für spätere Downloads und Arelle-Evidence existieren separate Verzeichnisse und Budgets. [Task-9.6-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task96-historical-acquisition-v1/81950c9139bb87880983c70bd1f89e6d2260ed7880c6583191b0209d6c90fa7e/manifest.json>)

**Task 9.5.** Legacy-/Forward-Bars, U0, das Task-9.4-Staging und drei Canonical-Bestände wurden schreibgeschützt geöffnet. Der Backfill ist auf rund 104 GiB inklusive Reserve und rund 80 GiB Backup geschätzt. Freier Platz beim Audit mindestens 177 GiB auf G: und 118 GiB auf F:. Backup-Trennung und Restore separat belegen. [Task-9.5-Audit](f01_task95_historical_data_readiness.md)

| Bestand | Befund und Schutzstatus |
| --- | --- |
| Produktive Originaldatenbank `data/trading_system.sqlite3` | Physisch vorhanden. Metadaten am 23.11.2026: 10.501.169.152 Bytes. WAL/SHM gehören zum geschützten Bestand. In diesem Task kein SQLite-Zugriff. |
| Legacy-Projektionen und U0-Snapshot | Alte Bars-/Fact-Verträge und der historisch rekonstruierte U0-Baseline-Snapshot bleiben separate Referenzen. U0 ist maßgeblich für seine eingefrorene Replay-Abnahme. Historische Altberichte bleiben Zeitzeugen und enthalten nicht zwangsläufig reproduzierbare Candidate-Lineage. |
| G0–G6 Copy-Rehearsal | Original-Jobpfad `reports/f01_copy_rehearsal/20261115_8f2a` nach manueller Vorab-Löschung abwesend. D.11 entfernte 393 weitere eindeutig zugeordnete Dateien mit 39.909.268 logischen Dateibytes. [Retirement](f01_legacy_migration_retirement.md) |
| Sieben-Emittenten-Piloten | Unter `G:\TraWalpResearch\research-databases`. E.11 SQLite am 23.11.2026 per Metadaten 16.842.752 Bytes. D.9 maß 67.380.056 Bytes für den gesamten E.11-Ordner inkl. Requests/Metadaten. E.13 öffnet den gebundenen Bestand als Reader. |
| Zukünftige 50er-Lineage | Task 9 bindet den späteren Bootstrap an exakt dieses neue Research-Ziel, die geprüfte Startauswahl und den aktuellen Code. Canonical-Writer, Receipt-Replay und native Journal-Recovery wurden synthetisch geprüft. Der reale Zielpfad ist abwesend. [Kapazitätsplan](</G:/TraWalpResearch/import-artifacts/f01-task9-ingestion-preparation-v1/capacity_plan.json>) |

**Historische Abnahme.** Das alte Problem war eine mögliche fachliche Wirkung identisch wiederholter Facts auf Auswahl und Scores. Der Migrationspfad bewahrt 18.698.090 Occurrences bei 8.329.908 eindeutigen Canonical-Facts. G3 ist vollständig. Historisches V1-G4 und Supplements behalten `INSUFFICIENT_EVIDENCE`. V2 akzeptiert A (Storage-/Semantikparität) für den gebundenen Snapshot, hält B (qualifiziertes Forward-Ranking) mit je 334 offenen Kandidaten offen und C (historische Identity) unbelegt. D (operative Champion-Readiness) bleibt `NOT_RELEASED`. G6-PASS belegt Restore- und Crash-/Resume-Verhalten. G5 braucht eine unabhängige reale Integrationsevidenz und hat weiterhin keinen belegten PASS. [V2](f01_acceptance_v2.md) · [G5-Input](../reports/f01_g5_input_evidence_preparation_audit.md)

Der gebundene V2-Bericht nennt 2.618 PIT-/Accounting-Vergleiche, zwölf unveränderte Nicht-Fact-Tabellen, 5.913 verglichene Unternehmen und 6.483 Symbole im Identity-Census. Der synthetische Reuse-Test zählt für A. Diese Zahlen enthalten keine autoritativ qualifizierten historischen Identity-Epochen für C. [V2-Bridge-Audit](../reports/f01_acceptance_bridge_audit.md)

**Kapazität.** D.9 berichtete am 23.11.2026 **90,020 GiB** frei, **2,037 GiB** bedingt rückgewinnbar und **0 Bytes** zur Löschung freigegeben. Der neue Quellenlauf maß davon getrennt **96.656.535.552 freie Bytes** auf G: (rund 90,018 GiB). Eine erneute Speicherinventur des gesamten Datenträgers fand nicht statt. **75,37 GiB** zusätzlicher SEC-Arbeitsbedarf und **128,75 GiB** mit vollständiger neuer Kopie auf G: bleiben D.9-Schätzungen auf Basis des 339-Filing-Pilots, 2.352 Lücken und Reserve. Ein zweites physisches Laufwerk ist nach Projektvorgabe eine geplante Option; Buchstabe, Kapazität, Archivpfad, Dateisystem und geprüfte Restore-Strategie sind `UNKNOWN`. Pfadgebundene alte Verifikation kann eine reine Verschiebung verweigern. [D.9 Speicher](</G:/TraWalpResearch/import-artifacts/f01-comprehensive-audit-20261123-v1/final_audit.md>) · [Freigabeplan](</G:/TraWalpResearch/import-artifacts/f01-comprehensive-audit-20261123-v1/cleanup_authorization_plan.md>)

## 10. Historical Security & PIT Correctness

**Task 9.8.** Die Sicht `pit_as_filed` verlangt Accounting-Qualifikation, die eigene Originalberichtsperiode und gebundene Acceptance. Für eine Abfrage muss der UTC-Stichtag mit Mikrosekunden im SEC-Quellenhorizont und im Intervall `visible_from <= decision_at < visible_until` liegen. Eine offene Obergrenze gilt bis zum gebundenen Quellenende. Neue Filing-Versionen oder widersprechende, später veröffentlichte Vergleichswerte begrenzen das Intervall. Veröffentlichte Werte aus späteren Filings behalten ihren eigenen Zeitstempel. Markt-, Security- und Trading-Eignung liegen außerhalb dieses Nachweises. [Quality-Einstieg](../scripts/run_f01_task98.py)

**Task 9.6.** Die neue Sicht findet 2.555 DEI-Cover-Shares-Kandidaten in 659 Emittenten-Jahren. Share-Class- und Reporting-Scope bleiben zu prüfen. Die Diagnose findet keine hinreichende Folge von vier direkten, zeitlich zusammenpassenden OCF-Quartalen unter ihren Regeln. Staging-TTM, Debt-Synthesen, Quality/Valuation-Zusammensetzung und Handelbarkeit bleiben von Original- und PIT-Nachweisen abhängig.

**Task 9.5.** Für die D.6-Erweiterung ist kein vollständiger technischer oder PIT-qualifizierter C1-Start belegt. Die 92 datierten Security-Zeugen tragen keine durchgehende Epoch- oder Corporate-Action-Freigabe. Die U0-Rekonstruktion 2022–2026 bleibt separat gebunden. [Task-9.5-Audit](f01_task95_historical_data_readiness.md)

Task 9 prüft den E.13-Übergang direkt vor und an der Filing-Acceptance mit exakt zugelassenen Originalwerten und der Receipt-Version. Der neue V1-Pfad sperrt Amendments und bietet keine E.12-Fallbacks. Spätere Supersession, dynamisches Reporting-Entity-Mapping und die Zuordnung zur handelbaren Security brauchen eigene Evidenz. [Task-9-Architektur](f01_historical_50_ingestion_architecture.md)

D.11 bindet die ausgewählten Filings an die historischen D.6-CIKs und Accessions. Die dazugehörigen D.6-Security-Blocker stehen pro ausgewähltem Filing im Batch. Markt- und Trading-Qualifikation folgen erst nach Audit zu Security, Zeit und Scope. [Batch-Entwurf](f01_historical_50_research_preparation.md)

CIK, handelsfähige Security-ID, Share Class, Symbol, Börse, effektives Intervall, Beobachtungszeit und Corporate Action sind unterschiedliche Felder. Ein heutiger Typ wird nicht rückdatiert. Eine geschlossene Epoche braucht belastbare Grenzen und die Abgrenzung zu Name-Change, Fusion, Delisting, Austausch oder Wiederverwendung. Bei JATT sind unterschiedliche CIK-Punkte 2023 und 2026 belegt, ZURA liefert zusätzliche Transition-Evidenz. Vollständige Epochen und historische Exits bleiben separate Prüfungen. ACN-Class-A-Belege schließen den wirtschaftlichen Issuer-Shares-Scope nicht. AAPL-Split- und TWTR-Merger-Stichproben zeigen, welche zusätzliche Action-/Exit-Provenienz benötigt wird. [D.6 Security-Audit](../reports/f01_historical_security_50_issuer_preflight_audit.md) · [D.8 Action-Belege](f01_alpaca_historical_sip_coverage.md)

Der U0→U1-Scope untersuchte 710 Identitäten und 305.537 Identity-Sessions. v3 erfasste 1.957, v4 im separaten U0-gebundenen Nachweis 12.472, rund 4,08 %. Fünfzig ausgewählte CIKs sind damit nicht pauschal abgedeckt. Der 2022-Universe-Audit fand 76 lokale Daily-Symbole außerhalb der heutigen Source-Auswahl. U1 ist geparkt, U0 bleibt der gebundene Forward-/Research-Kontext. [U1-Status](../reports/f_u1_research_parked_status.md) · [2022 Universe Audit](../reports/f_2022_historical_universe_audit_v1_audit.md)

E.5 behandelt für 2016–2019 268 und für 2020–20.11.2026 466 Issuer-Ereignisse. Eine Originalbeobachtung wirkt erst bei nachgewiesenem Filing, Acceptance und Periodenverfügbarkeit. Spätere Vergleichszahlen und Amendments dürfen die früher sichtbare Version nicht rückwirkend verändern. E.11 enthält im Audit keine Markt-, Asset-, Action- oder Security-Historienzeilen in den sechs geprüften Tabellen. Die rekonstruierte Fundamentals-Verfügbarkeit macht weder den historischen Anbieter-Snapshot noch Trading-PIT vollständig. [E.5](../reports/f01_historical_pit_qualification_audit.md)

## 11. Trading Strategies & Validation

| Familie | Belegte Rolle |
| --- | --- |
| A, B, C | Quality+Value, zusätzlich Opportunity, bzw. zusätzlich Timing. Etablierte Recovery-Vergleichsfamilie und Legacy-Kompatibilität. |
| D und E | Loss-aware Recovery mit zusätzlichem Veto bzw. Quality/Value mit Trend-Pullback. Opt-in Research. |
| F | Quality/Value plus Momentum-Gates. Frozen F/configured/C1 bindet Capacity 1, dokumentierte ATR-/Target-/Hold-/Reentry- und Kostenannahmen. Der eingefrorene Entwicklungscutoff ist 12.08.2026. |
| Intraday-Hybrid und Dynamic Execution | C-Auswahl mit eingefrorenem F0-Control, Intraday-Management-/Entry-Varianten und eine getrennte F-Intraday-Research-Linie. F1/F2/F4-Evidenz bleibt archiviert. Kein Austausch des Daily-Champions. |
| Robustheit, Regime, Kapazität, Lifecycle | Bestehende Sensitivitäten und Capacity 1/2/3/5, SPY-Regimevarianten, Holds/Exits, Slippage und Kosten. Varianten bleiben Hypothesen mit eigener Entwicklungs- und Forward-/OOS-Abgrenzung. |
| Shadow Observation und Economic | Observation ist mode-spezifisch. Economic Policy B erlaubt bei ausschließlich Ranking-Unvollständigkeit kontrolliertes Management bzw. alte Pending-Intents und sperrt neue Signal-Intents. STRICT und andere Fehler lösen weiterhin Fail-closed aus. |

Die originalen Development-Perioden, Kostenannahmen und Feed-Caveats sind maßgeblich. Der eingefrorene U0-Doppelreplay meldet zwei deterministische wirtschaftliche Läufe mit jeweils 3.429 Signal-Candidate-Events und 143 abgeschlossenen Positionen. Das ist Reproduzierbarkeit auf diesem Snapshot. Der spätere Alpha-Audit weist keinen eigenständigen prospektiv validierten Quality-/Value-Beitrag nach. Abweichende SIP-/IEX-, Universe-, Exit- und Ausführungsbasis begrenzt eine Übertragung auf reale Fills. [Strategie-Registry](strategy-research-lifecycle.md) · [Robustheit](f-configured-robustness-validation.md) · [U0-Doppelreplay](../reports/f_reconstructed_u0_double_replay_audit.md) · [Alpha-Audit](../reports/f_champion_strategy_improvement_audit.md) · [Policy B](../reports/shadow_policy_b_implementation_audit.md)

Der Champion-Audit bindet eine Position, 100 % Notional-Obergrenze, 1 % Risikobudget pro Trade, Stop-Distanz `min(2 × ATR14, 10 % des Entry-Fills)`, 12 % Ziel, maximal zehn Sessions, 5 bps modellierten Slippage je Fill und 0 bps Kommission. Reentry bleibt im damaligen Vertrag ohne Cooldown erlaubt. Diese Parameter sind Bestandteil der eingefrorenen Referenz. [Champion-Konsolidierung](../reports/champion_consolidation_audit.md)

## 12. Completed Development Milestones

1. Lokaler Sync, Screening-/Ranking-Engine und A–F-Referenzen sind implementiert; der September-Freeze definiert F/configured/C1.
2. Der rekonstruierte U0-Stand erhielt auf seinem Snapshot exakte Replay-Evidenz. Forward-SIP und Shadow-Admission wurden getrennt vom historischen Legacy-Replay aufgebaut.
3. F01 konservierte alle Occurrences samt Legacy- und Forward-Projektionen. G0–G3 und der später versiegelte G6-PASS belegen Migration bzw. Recovery. V2 trennt die Freigaben in A–D.
4. Finalisierter Bulk, Canonical-Bootstrap, Sieben-Emittenten-Import, Arelle-Originalbelege, E.11-Handoff, E.12-Review und E.13-Parität sind mit vorhandenen Artefakten belegt.
5. D.6 band die historische Kohorte, D.7 prüfte die Machbarkeit kostenloser Quellen, D.8 maß die lokalen SIP-/Warm-up-Gaps. D.9 band Storage-Kandidaten an einen separaten Freigabeprozess.
6. D.11 legte den Copy-Rehearsal-Pfad still und veröffentlichte den Offline-Batch-Vertrag und die synthetisch geprüfte Duplicate Assurance.
7. Task 9 implementierte die einzeln ausführbare Pipeline vom D.11-Teilmanifest bis zum Filing-Receipt und der E.13-Grenzprobe.

Die [Task-Timeline](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/task_timeline.csv>) identifiziert 47 Task-IDs einschließlich dieses Tasks. Git-Implementierungsbelege, validierte Resultate und der unter bereits vergebener D.9-ID erfasste Abbruch werden separat gewertet. Ältere Git-Meilensteine ohne eindeutige Task-ID bleiben datierte Chronologie.

## 13. Outstanding Issues & Blockers

| Prio | Offener Nachweis und Abnahmekriterium |
| --- | --- |
| P0 | **Kapazität der neuen Lineage.** Task 9 erfasste 190.956.511.232 freie Bytes auf G: und 127.081.201.664 auf F:. Physische Trennung und Restore-Fähigkeit von F: brauchen eine eigene Prüfung. |
| Historisch | **G0–G6-Reproduzierbarkeit.** Alte Bindungen und Resultate bleiben dokumentiert. Prüfungen mit entfernten Originaldatenbankbytes sind lokal nicht mehr ausführbar. |
| Historisch | **Reale G5-Abnahme.** Der historische 8F.3C-Gate bleibt unbelegt. Die neue Lineage braucht ihre eigene Receipt-/Resume-Abnahme. |
| P1 | **Zurückgestellte SEC-Fälle.** 28 Amendments brauchen eine eigene Versions- und Sichtbarkeitsprüfung. Neun Inline-XBRL-Fälle bleiben als komplexe technische Lücken dokumentiert. Task 9.8 berücksichtigt die 14 potenziell materiellen Fälle mit den bereits verfügbaren Originalbelegen. [Recovery-Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task971-recovery-v1/239f492fa819eb3b/manifest.json>) |
| P1 | **Historische Fundamentalqualität.** Task 9.8 hat die gesamte Kohorte ausgewertet. Für die eigenen 2010er Perioden der drei Kontrollfirmen gab es keine gebundene Accounting-Qualifikation. Task 9.8.1 verifiziert 14 Oracle-Beobachtungen in der Stichprobe. Die verbesserte gleichzeitige Feature-Coverage muss im vollständigen Research-Lauf gemessen werden. [Research-Einstieg](../scripts/run_f01_task981.py) |
| P1 | **Ersten realen SEC-Batch fachlich abschließen.** 14 verifizierte Recovery-Shards später bei freiem Processing-Lock übernehmen und mit bestehender Policy fachlich prüfen. Exakte IFRS-Originalquellen und Host-Regeln separat qualifizieren. Für 33 Originalsets ohne XBRL-Einstiegspunkt bleibt die terminale Evidenzentscheidung offen. [Runbook](f01_task10023_historical_dts_reintegration.md) |
| P0 | **Qualifiziertes Markt-/Security-Pilotfenster.** Unabhängigen Review für Originalseiten, Listings, Security-Epochen, Corporate Actions und den gemeinsamen Adjustierungsstichtag beibringen. Den Markt-Pilot mit SPY und einem belastbar belegten CIK beginnen. [Task-10.0.3-Runbook](f01_task1003_historical_market_security.md) |
| P0 | **Issuer-Shares für die historische Marktkapitalisierung.** Für Microsoft zum DEI-Stichtag 20.04.2023 die vollständige historische Common-Klassenstruktur und die Equity-/Treasury-Behandlung belegen. Der Kursvergleich am 26.04.2023 hängt zusätzlich an den exakten Epochen von MSFT und SPY und einer kompatiblen Corporate-Action- und Preisbasis. Bei vollständigen Sachbelegen bleibt die formelle Shares-Zulassung separat. [Task-10.0.5-Runbook](f01_task1005_targeted_capital_market_pilot.md) |
| P0 | **Accounting-Lücken.** CAT-DTS und OCF, ACN Issuer Shares, NVDA PPE-only, Debt/ROIC sowie betroffene Filing-Versionen mit passenden Quellen klären. |
| P0 | **Provider- und Speicherrechte.** Kostenfreien Alpaca-Scope, Archive-Rights und konkreten authorized Batch dokumentieren. |
| P0 | **SIP und Warm-up.** SPY, 300 Mindest-/320 Ladevorlaufsessions und nach Security qualifizierte Daily-Lücken schließen. Geeignete Quellen vor 2016 und aktuelle Rechte bleiben unklar. |
| P0 | **Security-Epochen und Exits.** Historische Klassen, Symbolwechsel/Reuse, Listing-/Delisting-Grenzen, Merger-/Exit-Werte und Adjustments qualifizieren. |
| P1 | **50er-Neubestand und PIT-Trading.** Eigenständige Lineage und zeitgebundenen Market-/Fundamental-Join abnehmen; keine Übertragung des Siebener-Passes. |
| P1 | **Champion Readiness/Produktion.** Forward-Ranking, aktuelle STRICT-/Shadow-Admission sowie unabhängige OOS-/Execution-Evidenz separat nachweisen. |
| P1 | **Champion-Fundamental-PIT und Missingness.** Historische Filed-Tag-Auswahl gegen exakte Acceptance und Revisionen abgleichen. Exposure-, Rang- und Handelswirkung einer alternativen Faktorpolicy separat messen. |

[Maschinenlesbare Blockerliste](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/open_blockers.csv>)

## 14. Technical Debt & Known Risks

| Dimension | Reife und Begründung |
| --- | --- |
| Softwarearchitektur | **Klar abgegrenzt.** Writer, Reader, Provider, Replay und Shadow haben getrennte Verträge. Ausbau sollte diese Bindungen wiederverwenden. |
| Codequalität | **Gut prüfbar im Kern.** D.9 fand 153 AST-Gleichheitsgruppen und 11 scheinbar private unreferenzierte Definitionen, aber keinen nachweislich sicheren Löschfall. Alte Gate-/Fixture-Pfade haben Windows-Pfadlängen- und Git-Drift-Grenzen. |
| Datenverfügbarkeit | **Teilweise.** Reales 50er-Staging, Original-Caches und getrennte Marktserien. Vor-2016-SIP-Alternativen, Shares-/OCF-PIT und durchgängige Security-Epochen bleiben offen. |
| Datenqualität | **Heterogen nach Quelle.** Canonical und Originale sind punktuell technisch und fachlich geprüft. Legacy fehlt Feed-Provenienz pro Bar, und Reportingscopes sind oft kontextabhängig. |
| Historische Reproduzierbarkeit | **Scope-gebunden.** G0–G6-Ergebnisse bleiben historische Nachweise. Vollständige Replays der entfernten Datenbanken sind lokal nicht mehr verfügbar. U0 bleibt separat an seinen eigenen Snapshot gebunden. |
| PIT-Korrektheit | **Teilweise belegt.** Historisches E.13 für sieben Issuer. Task 9.8.2 reproduziert vorzeitige Sichtbarkeit und fehlende Revisionsauflösung im aktiven Legacy-Pfad von Champion F. Der E.13-Nachweis gilt für die eigene Reader-Bindung. Historische Markt-Joins fehlen für die Expansion. |
| Strategische Validierung | **Reproduzierbare historische Research-Ergebnisse.** Reine OOS-Aussage, Feed-Wechselwirkung und inkrementelles Alpha sind offen. |
| Trading-Ausführbarkeit | **Gesperrt.** Die vorhandene Modell-Execution und Shadow-Infrastruktur belegen keine Broker-, Inception- oder aktuelle operative Freigabe. |
| Betriebssicherheit | **Konservativ im Scope.** Native Pins, Atomic Receipts, Fail-closed und Guard-Verträge sind implementiert. Bei anderer Dateiidentität greifen Request-/Restore-Bindungen; eine blinde Übernahme alter Pending-Requests ist gesperrt. |
| Dokumentationsqualität | **Reichhaltig, historisch verteilt.** Unterschiedliche Datenstände und Scope-Bezeichnungen können widersprüchlich wirken. Der neue Index kodiert Belegpriorität und offene Lücken. |

## 15. Development Roadmap

| Reihenfolge | Prio und Arbeit | Abhängigkeit und prüfbares Ergebnis | Freigabe / offline |
| --- | --- | --- | --- |
| 0 | P0 **Task 9.6 Offline-Meilenstein** | Quellenabgleich, Shares-Diagnose, SEC- und SPY-Preflights veröffentlicht. [Task-9.6-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task96-historical-acquisition-v1/81950c9139bb87880983c70bd1f89e6d2260ed7880c6583191b0209d6c90fa7e/manifest.json>) | Keine Provideranfrage. |
| 1 | P0 **Erster autorisierter SPY-Block** | Historische SIP/all-Berechtigung, Aufbewahrung und Backup klären. 2016er Block mit Rohseiten und Checkpoints ausführen. [Task-9.6-Runbook](f01_task96_historical_acquisition_runbook.md) | Separate Genehmigung. |
| 2 | P0 **Task 9.6 Security und Issuer-Daily** | Epochen, Actions und Exits klären. Daily-Plan darauf begrenzen. [Task-9.5-Audit](f01_task95_historical_data_readiness.md) | Separate Autorisierung je Datenblock. |
| 2a | P1 **Task 9.9 erster SEC-Research-Batch** | Die 14 geprüften Recovery-Shards in den nativen Extraction-Cache übernehmen und die fachliche Verarbeitung fortsetzen. IFRS-Quellenplan und HTML-Blocker getrennt bearbeiten. | Manuelle Aktivierung bei freiem Lock. |
| 2b | P1 **Erweiterte SEC-Coverage messen** | EPS-, TTM- und ROIC-Coverage am veröffentlichten Task-10.0.1-Manifest auswerten. Abgeschlossene Task-9.9-Batches über denselben Qualifikationspfad ergänzen. | Offline-Verarbeitung mit gepinnten Publikationen. [Runbooks](f01_task100_sec_rebaseline.md) · [Task 9.9](f01_task99_sec_expansion.md) |
| 2c | P0 **Unabhängigen Markt-Pilot qualifizieren** | Task-10.0.3-Abrufplan auf ein belegbares Security-Fenster schneiden. SPY, lokale Originalseiten, Listing-/Exit- und Basisbelege prüfen. | Provider-Abruf erst nach separater Autorisierung und Entitlement-Prüfung. [Pilot-Runbook](f01_task1003_historical_market_security.md) |
| 2d | P0 **Microsoft-Pilot abschließen** | Kapitalstruktur und Security-Epochen unabhängig belegen. Vorhandene Originalseiten prüfen und die verbleibenden MSFT-/SPY-Sessions innerhalb des Task-10.0.5-Plans beschaffen. Beide Evidenzverträge gemeinsam prüfen. | Manueller Alpaca-Pilot nach Entitlement- und Archivnachweis. Regelaktivierung und Freigabe bleiben getrennte Entscheidungen. [Pilot-Runbook](f01_task1005_targeted_capital_market_pilot.md) |
| 3 | P1 **Unabhängige SEC-Performance-Baseline abnehmen** | Issuer-Shares fachlich und zeitlich qualifizieren. Historischen Security-/Markt-Join für eine deterministische Periode binden und den Task-10.0-Preflight erneut prüfen. | Erster realer Backtest erst nach erfolgreichen Eingangsprüfungen. Missing-Factor-Optimierung folgt separat in Task 10.1. [Task-10.0-Bedienung](f01_task100_sec_rebaseline.md) |
| 4 | P1 **Research-Scope und spätere Strategie festlegen** | Aus den 9.8.1-Matrizen vergleichbare Definitionen und Zeiträume für Advanced Statistical Screening wählen. Historische Security, Marktshards und den PIT-Join separat abnehmen. | Strategieentwicklung, erweiterte E.13-Qualifikation und möglicher Canonical-Import folgen eigenen Aufträgen und Freigaben. |
| 5 | P1 **Strategien und operative Entscheidung** | Erforderliche Coverage und Universe/PIT bestanden. Fixierte A–F-/F-Scopes, costs, echtes neues OOS/Robustheit, auf spätere Readiness begrenzter Entscheidungsauftrag. | Kein Replay oder Betrieb ohne separaten Scope und Gates. |

## 16. Decisions & Superseded Approaches

- **F bleibt Frozen Champion.** Intraday-Control und neuere Varianten, Kapazitäts- und Exit-Hypothesen liefern getrennte Research-Evidenz.
- **Parallel Research** ersetzt den stillgelegten Copy-Rehearsal-Pfad. Canonical A-V1, der gemeinsame Writer und verfügbare historische Belege bleiben erhalten. Die 50er-Lineage braucht eine eigene geprüfte Zulassung. [Retirement](f01_legacy_migration_retirement.md) · [Deduplication](f01_canonical_deduplication_contract.md)
- **Scoped V2** folgt dem Vorschlag aus 8F.2D. Alte G4-/Supplement-Status bleiben als historische Resultate sichtbar. G6 ist ein separater PASS.
- **E.13 hat den frühen Pending-Stand überwunden.** Die spätere freigegebene Review-Datei und 77 Read-only-Proben belegen die drei Regeln. Diese Freigabe gilt für die ursprüngliche Reader-/Runtime-Bindung.
- **Source/Scope getrennt.** 26.102 vs. 26.184 Facts sind getrennte Dataset-Lineages. 320 SIP/all vs. 1.570 Legacy-SPY-Sessions und v3 vs. v4 Identity-Sessions sind abweichende Quellen/Versionen und dürfen nicht kombiniert werden.
- **Frühe README-Einstiege** beschreiben teils einen Stand ohne Shadow-CLI. Die tatsächliche Implementierung und neuere Inception-Audits sind für den heutigen technischen Vertrag maßgeblich. Operation bleibt blockiert.
- **D.9 Abbruch versus Abschluss.** Die unvollendete Runner-Aufgabe und der abgeschlossene Storage-Audit tragen dieselbe Text-ID. Die zuletzt vorhandene Coverage-Datei ist kein Download-Runner.

[Entscheidungslog](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/decision_history.csv>) · [Widerspruchsmatrix](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/documentation_conflicts.csv>)

## 17. Task Completion Log

Historische Task-IDs und Commit-/Auditbindungen stehen in der [vollständigen Timeline](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/task_timeline.csv>). Ein Commit ohne explizite Ergebnisprüfung ist dort als Implementierungsbeleg markiert. Das alte D.9-Runner-Vorhaben ist als Abbruch mit offenem Ergebnis getrennt.

#### 8F.3D.10 – Historischer Projektaudit und Living Project State

- **Datum:** 2026-11-23
- **Git-Stand:** `SEC-integration`, Ausgangs-HEAD `4c98ac0e04ba2c6b72402fc96e9e6a94e4e712b9`; Dokumentation uncommittet.
- **Status:** COMPLETED
- **Ziel:** Vorhandene Historie und heutige Evidenz in einem dauerhaft gepflegten Projektstand zusammenführen.
- **Änderungen:** Zentrales Projektdokument, Pflegeanweisung, Root-`AGENTS.md` und ein separater, reproduzierbarer Quellen- und Evidenzsatz. Historische Scopes und abweichende Entscheidungen bleiben getrennt nachvollziehbar.
- **Tests:** Quellen-/Link- und Tabellenkonsistenz, Code-Inventar-Fingerprint, fünf V2-Siegelabgleiche, Ruff für die neuen Offline-Quellenhelfer und `git diff --check`. Kein historischer Replay oder G0–G6-Lauf.
- **Ergebnis:** `TRAWALP_HISTORICAL_PROJECT_AUDIT_COMPLETE` und `LIVING_PROJECT_STATE_INITIALIZED` für den zugänglichen dokumentierten Scope.
- **Neue Blocker:** Keine fachliche Freigabeänderung. 16 ACL-gesperrte alte Fixture-Unterbäume sind als Quellenlücke erfasst.
- **Geschlossene Blocker:** Fehlende zentrale Orientierung und Pflegevorgabe.
- **Nächster Schritt:** Zweites Laufwerk und einen rein lesenden Archiv-/Restore-Vertragsplan für geschützte G0–G6-Evidenz prüfen.
- **Evidenz:** [Baseline-Audit und Manifest](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1>), [Pflegeanweisung](trawalp_project_state_maintenance.md).

#### 8F.3D.11 – Legacy Migration Retirement, Canonical Deduplication Assurance & 50-Issuer Research Preparation

- **Datum:** 2026-11-24
- **Git-Stand:** `SEC-integration`, sauberer Ausgangs-HEAD `1a869020d0f4ef54c1437b5fbfa2becad6c0a5ba`; D.11 uncommittet.
- **Status:** COMPLETED
- **Ziel:** Copy-Rehearsal beenden, Canonical-Deduplikation absichern und die nächste D.6-Expansion offline vorbereiten.
- **Änderungen:** 393 Dateien mit 39.909.268 logischen Dateibytes entfernt. Drei aktive Research-CLIs auf den neutralen Evidence-Helfer umgestellt. Gleichschlüsselige Widersprüche innerhalb eines Requests werden atomar abgewiesen. Versionierter Batch-Preflight und isolierte Duplicate Assurance ergänzt.
- **Tests:** 134 gezielte Offline-Regressionen, Ruff, Import- und CLI-Help-Smoke, `git diff --check`, Linkprüfung der neuen und aktualisierten Quellen, Manifest- und Artefakthashes sowie synthetischer read-only Duplicate-Assurance-Lauf. Vollständiger Helfervergleich im identischen Baum vor der Entfernung.
- **Ergebnis:** `F01_LEGACY_MIGRATION_RETIRED`, `F01_CANONICAL_DEDUPLICATION_ASSURANCE_PASSED` im synthetisch geprüften Umfang und `F01_HISTORICAL_50_BATCH_PREPARATION_READY` als Offline-Plan. 2.352 fehlende Originalverzeichnisse im geprüften Cache. Review-Batch mit 20 Accessions für NKE, BBBY, HEI, ALOT und BG.
- **Neue Blocker:** 336 im Original-Cache gelistete Paare unverifiziert. 254 nicht zur Löschung freigegebene Inventarpositionen mit offenen Bindungen oder Zugriffsfragen blieben erhalten. Import braucht ausdrückliche Autorisierung, Source-/Accounting-Admission und vollständige DTS-Evidenz.
- **Geschlossene Blocker:** Der aktive Copy-Rehearsal-Pfad ist stillgelegt. Offline-Planung für die 50er-Kohorte ist ausführbar.
- **Nächster Schritt:** 8F.3D.12. Ersten autorisierten Teilumfang beschaffen, offline per Arelle prüfen und nach separater Admission in die neue isolierte Lineage schreiben.
- **Evidenz:** [Retirement](f01_legacy_migration_retirement.md), [Canonical-Vertrag](f01_canonical_deduplication_contract.md), [50er-Preflight](f01_historical_50_research_preparation.md).

#### Task 9 – Historical SEC Acquisition & Canonical Research Database Ingestion

- **Datum:** 2026-11-24
- **Git-Stand:** `SEC-integration`, sauberer Ausgangs-HEAD `ec6a8158564bdf864295dea1479f132104d12543`; Task 9 uncommittet.
- **Status:** COMPLETED für den beschriebenen V1-Entwicklungs-Scope.
- **Ziel:** Einen manuell ausführbaren, isolierten Filing-Pfad für den ersten D.6-Teilbatch entwickeln.
- **Änderungen:** Neue phasenbasierte CLI für `select`, `download`, `verify`, `taxonomy`, `extract`, beide Review-Entwürfe, Bootstrap-Manifest, `import` und `reader`. Typisierte Zulassungen, persistente SEC-Pacing-Evidenz, atomare Receipts, Journal-Recovery und PowerShell-Runbook ergänzt.
- **Tests:** 85 gezielte Offline-Tests, darunter 11 Task-9-Tests. Die vorhandene Arelle-2.47.5-Runtime wurde für synthetische Filings lesend verwendet. Ruff, CLI-/Import-Smoke, PowerShell-Parser, Artefakt- und Schemaabgleich, Links und `git diff --check` geprüft. Kein realer Abruf, historischer Arelle-Lauf, realer Bootstrap/Import, Markt-Backfill, Backup oder Strategiereplay.
- **Ergebnis:** `TASK9_HISTORICAL_50_INGESTION_PIPELINE_IMPLEMENTED` und `TASK9_MANUAL_EXECUTION_READY` für den V1-Scope. Der erste NKE-Teilumfang bleibt `REAL_DATA_ACQUISITION_AND_INGESTION_PENDING_MANUAL_EXECUTION`.
- **Neue Blocker:** Neue Datei- und DTS-Evidenz, getrennte Source-/Accounting-Reviews und manuelle Autorisierungen fehlen. Amendments und komplexere Metriken bleiben vorerst außerhalb der V1-Zulassung.
- **Geschlossene Blocker:** Manuell steuerbarer und synthetisch geprüfter Ablauf vom gebundenen Teilbatch bis zum Filing-Receipt und zur Acceptance-Grenze liegt vor.
- **Nächster Schritt:** Read-only `scripts/run_f01_historical_50_manual.py select --accession 0000320187-16-000242` ausführen. Danach die Auswahl für den separat genehmigten ersten Abruf prüfen.
- **Evidenz:** [Runbook](f01_historical_50_manual_ingestion_runbook.md) · [Task-9-Belegsatz](</G:/TraWalpResearch/import-artifacts/f01-task9-ingestion-preparation-v1/task9_final_report.md>).

#### Task 9.1 – Repair Actual DTS Dependency Closure (NKE)

- **Datum:** 2026-11-24
- **Git-Stand:** `SEC-integration`, Basis-HEAD `7c984f46f6859b17a952a00a2b6de90f0002b3bd`, sauberer Ausgangsbaum, Reparatur uncommittet.
- **Status:** COMPLETED für die DTS-Korrektur.
- **Ziel:** Den NKE-Blocker beheben und die vollständig gebundene DTS-Closure wiederholbar machen.
- **Änderungen:** Passende, hashbenannte Quarantäne liefert die tatsächlichen DTS-URIs zur lokalen Byteprüfung. Extraktion verlangt URI und SHA-256 gemeinsam. Eine neue Selection kann im selben Job einen eigenen Verifikationsbericht erhalten.
- **Tests:** Vier gezielte Offline-Tests, Ruff, `git diff --check`, lesender Abgleich der NKE-Closure und bestehender Report-Hashes. Kein erneuter realer Arelle-Lauf, Download oder Datenbankzugriff.
- **Ergebnis:** 23 externe Abhängigkeiten mit lokalem Hash-Nachweis. Die 22 gemeinsamen Hashes und die drei geprüften historischen Reports blieben gleich.
- **Neue Blocker:** Der Candidate-Fingerprint erfordert eine neue Selection. Erneute reale Extraktion sowie Source-/Accounting-Admission stehen aus.
- **Geschlossene Blocker:** Der Preflight kann die zuvor übersehene Abhängigkeit `xbrldi-2006.xsd` aus dem vorhandenen Quarantänebericht ableiten.
- **Nächster Schritt:** Offline-Wiederanlauf mit neuer Selection und demselben NKE-Job.
- **Evidenz:** [Runbook](f01_historical_50_manual_ingestion_runbook.md) · [Pipeline](../scripts/run_f01_historical_50_manual.py) · [Regressionen](../tests/test_f01_task9_manual_ingestion.py).

#### Task 9.2 – Automated Evidence-Based Admission

- **Datum:** 2026-11-24
- **Git-Stand:** `SEC-integration`, Basis-HEAD `20fc366dcffb3cdfb3cd95ae3cba4104d58e82db`, sauberer Ausgangsbaum, Änderungen uncommittet.
- **Status:** COMPLETED im V1-Scope, neuer realer Auto-Import ausstehend.
- **Ziel:** Einen separaten deterministischen Admission-Pfad mit belegbarer Original-Provenienz schaffen.
- **Änderungen:** `F01_AUTOMATED_ADMISSION_V1` bindet Original-, DTS- und Extraction-Evidenz, Code und Ruleset. Der Preflight publiziert auf Wunsch einen unveränderlichen Batchbericht. Auto-Import und Reader nutzen denselben Canonical-Pfad und erfordern eine aktuelle Auswahl sowie ein separates Importgate.
- **Tests:** 24 gezielte Offline-Tests, Ruff und `git diff --check`. Lesender NKE-Abgleich mit zwei identischen Observation-IDs und Fact-Modellen. Zwölf Altdateien blieben hashgleich. Kein Netzwerk, Bootstrap, Import oder Datenbankzugriff.
- **Ergebnis:** Ein NKE-Filing und zwei von zehn V1-Kandidaten auto-qualifiziert. Acht historische oder dimensionierte Alternativen ausgeschlossen. Der NKE-Beleg ist wegen der historischen Auswahl nur für Read-only-Audit geeignet.
- **Neue Blocker:** Ein neuer disjunkter Batch benötigt neue aktuelle Selection/Extraktion und eine separate Importfreigabe. DB-Receipt, Version und Reader-PASS des manuellen Laufs bleiben nutzerberichtete Baseline.
- **Geschlossene Blocker:** Evidence-Based Admission als eigenständige, maschinell nachvollziehbare Entscheidung vorhanden.
- **Nächster Schritt:** Einen neuen D.11-Teilbatch offline prüfen, Quarantäne bewerten und erst nach separater Freigabe den isolierten Append und E.13 prüfen.
- **Evidenz:** [Runbook](f01_historical_50_manual_ingestion_runbook.md) · [Ruleset](../scripts/f01_task9_auto_admission.py) · [Tests](../tests/test_f01_task9_auto_admission.py).

#### Task 9.3 – Next Real Filing Auto-Admission & Append Preparation

- **Datum:** 2026-11-25
- **Git-Stand:** `SEC-integration`, Basis-HEAD `15d02c5b9d1ae31f1ad8363839d6eb66ac2a8097`, sauberer Ausgangsbaum. Dokumentation uncommittet.
- **Status:** COMPLETED für die Vorbereitung.
- **Ziel:** Einen zweiten, disjunkten D.11-Originalfall und seine sichere spätere Aufnahme vorbereiten.
- **Änderungen:** NKE `0000320187-16-000264` ausgewählt. Neue Selection und hashbenannter Beleg im eigenen Job `f01-task9-nke-02`. Keine Codeänderung.
- **Tests:** Vier gezielte Offline-Tests, Ruff, `git diff --check`, Hashvergleich und read-only CLI-Preflights. Isolierte Lineage mit Dateisperre, `mode=ro&immutable=1` und `query_only` geprüft.
- **Ergebnis:** Bootstrap-SHA, initialer Receipt, Version 2, zwei Facts, zwei Occurrences, null Storage-Verletzungen und fehlende neue Accession bestätigt. Keine Mutation. E.13 bleibt nutzerberichtete Baseline.
- **Neue Blocker:** Originale fehlen. Exact DTS, Source- und Accounting-Evidenz für das neue Filing stehen aus. Kein Abruf, Bootstrap, Import oder Replay ausgeführt.
- **Geschlossene Blocker:** Konkreter zweiter Scope, gebundene Selection und überprüfte strukturelle Append-Voraussetzungen liegen vor.
- **Nächster Schritt:** Abruffreigabe separat einholen. Danach Verification, Offline-DTS, Arelle und Auto-Admission ausführen.
- **Evidenz:** [Task-9.3-Runbook](f01_task93_nke_append_runbook.md) · [Job und Belege](</G:/TraWalpResearch/import-artifacts/f01-task9-ingestion-preparation-v1/f01-task9-nke-02>).

#### Task 9.4 – Historical 50 Bulk Fundamentals Ingestion

- **Datum:** 2026-11-25
- **Git-Stand:** `SEC-integration`, sauberer Ausgangs-HEAD `b58e717677d44ccd8f378411a13bda8e4a9a6a53`. Task 9.4 uncommittet.
- **Status:** PARTIAL. Vollständiger realer Offline-Preflight und synthetische Veröffentlichung abgeschlossen. Reale Staging-Veröffentlichung braucht separate Importfreigabe.
- **Ziel:** Historische Companyfacts für alle 50 D.6-Emittenten ab 2010 für statistische Forschung isoliert bereitstellen.
- **Änderungen:** CLI und Regeln für Rohbeleg, strikte Normalisierung, Periodenprüfung, Deduplikation, Quality/Coverage und Issuer-Resume implementiert. Separates Staging-Ziel und reine Beschaffungsplanung für fehlende Originale dokumentiert.
- **Tests:** Vier gezielte Offline-Tests einschließlich synthetischer 50er-Veröffentlichung und Resume. Ruff und `git diff --check`. Vollständiger lesender 50er-Preflight auf lokalen Archiven und Berichtshash-/Coverage-Abgleich.
- **Ergebnis:** 120.477 retrospektive Kandidaten, 17.000 Coverage-Zeilen und 130 Beschaffungsgruppen. Keine reale SQLite-Erstellung, Downloads oder Canonical-Schreiboperationen.
- **Neue Blocker:** Separate Staging-Importfreigabe fehlt. Originale, PIT und breiterer Download-Vertrag bleiben separate Gates.
- **Geschlossene Blocker:** D.6-gebundene Bulk-Auswertung und Staging-Resume im synthetischen Scope nachgewiesen.
- **Nächster Schritt:** Wenn autorisiert, den gebundenen Bulk-Staging-Import gemäß Runbook ausführen.
- **Evidenz:** [Bulk-Staging-Runbook](f01_task94_historical50_bulk_staging.md) · [Coverage](</G:/TraWalpResearch/import-artifacts/f01-task94-historical50-preflight-v1/coverage.csv>).

#### Task 9.5 – Historical Data Completeness, Champion Readiness & Acquisition Planning

- **Datum und Git** 2026-11-25, SEC-integration, sauberer Ausgangs-HEAD b3a1944d0c64925f2cee6f2cdf7defcdd12932cf.
  Arbeitsänderungen uncommittet.
- **Änderung** Offline-CLI für Quelleninventur, C1-Anforderungsmatrix, Coverage und priorisierten Task-9.6-Plan.
- **Tests** Neun gezielte Offline-Regressionen, Ruff, git diff --check, CLI-Help und SHA-256-Abgleich
  für alle elf im Real-Audit publizierten Ausgabedateien.
- **Ergebnis** 50 Emittenten und SPY geprüft. 2.613 Originale fehlen. 2.585 sind in SEC-Planblöcken.
  217.076 referenzielle Emittenten-Daily-Lücken und 4.238 SPY-Lücken. v2 erfasst 320 exakt
  vorherige Sessions und erhält v1 als Vorgängerbeleg. Keine Datenbankänderung, Backtests oder Netzwerkanfragen.
- **Blocker** Kein belegter vollständiger technischer oder PIT-Start für D.6. Historische Epochen,
  Kapitalmaßnahmen, Original-Fundamentals, Vor-2016-Quellen und Providerrechte offen.
- **Folgetask** Task 9.6 mit lokalem Reuse und separat autorisiertem SPY-/Warm-up-Block beginnen.
  [Task-9.5-Audit](f01_task95_historical_data_readiness.md)

#### Task 9.6 – Historical Data Acquisition, SEC Evidence Reuse & Automated Backfill

- **Datum und Git** 2026-11-25, SEC-integration, sauberer Ausgangs-HEAD 5a7dd2b61a41b8306fdee8d144cd0a3065ab47c1.
  Arbeitsänderungen uncommittet.
- **Änderung** Hashgebundene Offline-Inventur aller 17 Reuse-Blöcke, konservative Shares-Normalisierung,
  Arelle-/Accounting-Evidence-Adapter und getrennt autorisierbare SEC-/SPY-Runner mit Budgets und Resume.
- **Tests** 15 neue fokussierte Offline-Fälle und gezielte Task-9-Regressionen. Ruff, git diff --check,
  CLI- und Manifestprüfung. Realer Offline-Blocklauf mit 20 wiederverwendeten Shards.
- **Ergebnis** 339 byteverifizierte Originalsets, 339 gebundene Shards, 4.234 historische E.11/E.13-Fact-Zeugen
  in 321 Filings und 2.555 neue retrospektive Shares-Kandidaten. 2.613 Originale fehlen weiterhin, darunter
  2.585 beschaffbare Plan-Accessions nach Freigabe. Kein Providerabruf, keine Datenbank- oder Strategiemutation.
- **Blocker** 4.238 SPY-Sessions offen. Vor-2016-Quelle, Entitlements und Aufbewahrung, Security-Epochen,
  OCF-TTM, Reporting-Scope und vollständige PIT-Evidence bleiben zu qualifizieren.
- **Nächster Schritt** Pilot-Scope einzeln autorisieren, erst SPY 2016 und SEC für COST/ORCL prüfen. [Task-9.6-Runbook](f01_task96_historical_acquisition_runbook.md) · [Task-9.6-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task96-historical-acquisition-v1/81950c9139bb87880983c70bd1f89e6d2260ed7880c6583191b0209d6c90fa7e/manifest.json>)

#### Task 9.6.1 – Historical XBRL Taxonomy Resolution & Arelle Recovery

- **Datum:** 2026-11-26
- **Git-Stand:** `SEC-integration` bei `406a7aa04d05b099b8359a537b6d6a69afa32fdc`, uncommitteter Arbeitsstand.
- **Status:** COMPLETED nach Abnahmevariante B im Offline-Scope. Reale Arelle-Extraktion ausstehend.
- **Ziel:** Die DTS-Lücken der zwei archivierten Filings bestimmen und versionierte Taxonomien für weitere Offline-Läufe wiederverwenden.
- **Änderungen:** Der Task-9.6-Runner bindet SHA-256-geprüfte Paketmitglieder an exakte URIs, verfolgt externe Abhängigkeiten und weist fehlende Quellen aus. `taxonomy-acquire` prüft die eigenständige SHA-gebundene Taxonomie-Freigabe und kann unter derselben Freigabe fortsetzen. `taxonomy-register` registriert lokal geprüfte Archive.
- **Tests:** 61 fokussierte Offline-Tests mit Arelle 2.47.5 bestanden, einschließlich Paket-, Closure-, Resume-, Offline-Worker- und Unveränderlichkeitsprüfungen. Ruff und `git diff --check` bestanden. Alle 15 im Manifest gebundenen Dateien wurden per SHA-256 revalidiert. Der Wiederholungslauf lieferte denselben Manifest-Hash.
- **Ergebnis:** Beide Originalsets und ihre Import-Namespaces revalidiert. 17 lokale ZIPs und die gebundenen älteren DTS-Berichte ergaben keinen Treffer für die fünf URIs. Je acht XBRL-Basisdateien erneut gebunden. Beide Filings melden `DTS_INCOMPLETE`. Keine Netzwerkanfragen im Taxonomie-Lauf. Canonical-Import und PIT-Trading gesperrt.
- **Neue Blocker:** Separate Genehmigungen und Quellprüfung für die fehlenden FASB-/SEC-Taxonomien. Paketverfügbarkeit, tatsächliche Downloadgrößen und weitere externe Abhängigkeiten sind offen.
- **Geschlossene Blocker:** Konkrete URI-Lücken und der Offline-Recovery-Pfad sind belegt.
- **Nächster Schritt:** FASB- und SEC-Beschaffungsblöcke separat prüfen und genehmigen oder geprüfte lokale Pakete registrieren. Danach `taxonomy-report` erneut ausführen.
- **Evidenz:** [Runbook](f01_task961_taxonomy_resolution_runbook.md) · [Manifest und SHA-256-Bindungen](</G:/TraWalpResearch/import-artifacts/f01-task961-taxonomy-resolution-v1/095e37465b3727a96a3080063c04cb5452a2565cde9fb502ddf320c6a880bbe9/manifest.json>)

#### Task 9.6.2 – One-Shot Taxonomy Acquisition & COST/ORCL Arelle Completion

- **Datum:** 2026-11-26
- **Git-Stand:** `SEC-integration` bei `1cb7638fa0c9edb382f16afdedc6c608824281f8`, uncommitteter Arbeitsstand.
- **Status:** COMPLETED im Implementierungs- und Offline-Testscope. Realer Taxonomieabruf und Extraktion ausstehend.
- **Ziel:** Wiederholbarer Ein-Befehl-Ablauf für die 2012er-Taxonomien und die vorhandenen COST-/ORCL-Filings.
- **Änderungen:** Der neue Einstieg bindet Task-9.6.1-Evidenz, beide Originalsets und einen eigenen Ausführungsvertrag. Er teilt 30 Requests, 128 MiB Payload und 30 Requests pro Minute über die offiziellen Quellen und persistiert Limiter, Resume-Belege und einen Status je Lauf. Er nutzt den vorhandenen Resolver, Cache, Arelle 2.47.5 und die bestehenden Accounting-Regeln. Neue Processing-Reports sind für die Task-9.6-Berichtssicht lesbar.
- **Tests:** 72 fokussierte Offline-Tests mit Arelle 2.47.5 bestanden. Der Offline-Smoke-Test revalidierte die echten Originalsets mit 16 Dokumenten und erzeugte bei zehn gemockten HEAD-404-Antworten `PARTIAL_BLOCKED` für beide Filings. Ruff und `git diff --check` bestanden.
- **Ergebnis:** Der One-Shot-Pfad ist einsatzbereit. Der Smoke-Test belegt den blockierten Pfad auf den echten Eingaben. Der vollständige Pfad ist mit synthetischen Taxonomie- und Extraktionsbelegen geprüft. Canonical-Import und PIT-Trading sind gesperrt.
- **Neue Blocker:** Verfügbarkeit und Bytes der historischen Quellen sowie die tatsächliche DTS-Closure sind bis zum autorisierten Lauf offen.
- **Geschlossene Blocker:** Der One-Shot-Aufruf übernimmt die begrenzte Taxonomie-Autorisierung und das Resume.
- **Nächster Schritt:** `.\.venv\Scripts\python.exe -B scripts/run_f01_task962.py` einmal bewusst ausführen und den erzeugten Status je Filing abnehmen.
- **Evidenz:** [One-Shot-Einstieg](../scripts/run_f01_task962.py) · [Offline-Tests](../tests/test_f01_task962.py). Das Laufmanifest entsteht unter `G:/TraWalpResearch/import-artifacts/f01-task962-taxonomy-completion-v1`.

#### Task 9.7 – Automated Historical SEC Backfill & Fundamental Evidence Pipeline

- **Datum:** 2026-11-26
- **Git-Stand:** `SEC-integration` bei `2adc61d87aac88f35bb4f6293dee718c83566d7c`, uncommitteter Arbeitsstand.
- **Status:** COMPLETED im Implementierungs- und Offline-Testscope. Reale Backfill-Abnahme ausstehend.
- **Ziel:** Wiederaufnehmbarer Ein-Befehl-Backfill für den gebundenen 50er-SEC-Research-Scope.
- **Änderungen:** Task 9.7 orchestriert SEC-Download, Taxonomie-Resolver, den bestehenden Arelle-2.47.5-Worker und Accounting V1. Der 24er-Pilot steuert die automatische Bulk-Fortsetzung. Einzelne Receipts, Closure- und Shard-Bindungen, Request-Journale und Coverage-Snapshots spiegeln den Fortschritt. Neue Originale und Reports liegen unter dem isolierten Task-9.7-Research-Pfad. Die Shared-Taxonomieobjekte sind SHA-256-adressiert.
- **Tests:** 86 fokussierte Offline-Tests mit Arelle 2.47.5 bestanden. Ein Offline-Smoke-Test mit gesperrten Sockets revalidierte 341 Originalsets, band 339 ältere Shards und beide erfolgreichen Task-9.6.2-Shards und prüfte die Hashes der zehn Testberichte. Ruff und `git diff --check` bestanden.
- **Ergebnis:** Gebundener Plan mit 2.952 Filing-Paaren, davon 2.583 im automatischen Downloadscope und 28 separate Prüffälle. Die gepinnten COST-/ORCL-Closure-Berichte und 1.458 Rohfacts wurden lesend verifiziert. Der Task-9.7-Netzwerklauf wurde während der Implementierung nicht gestartet.
- **Neue Blocker:** Reale Pilotquoten, aktuelle Provider-Verfügbarkeit und Storage-Verbrauch des Massenscopes sind erst im Nutzerlauf messbar.
- **Geschlossene Blocker:** Der reale COST-/ORCL-Pilot ist abgeschlossen. Der Backfill kann automatisch aus Pilot, Batches und Filing-Checkpoints fortsetzen.
- **Nächster Schritt:** `.\.venv\Scripts\python.exe -B scripts/run_f01_task97.py` bewusst aufrufen. Status und Scope-Fingerprint im erzeugten Laufmanifest abnehmen.
- **Evidenz:** [Backfill-Einstieg](../scripts/run_f01_task97.py) · [Tests](../tests/test_f01_task97.py) · [Reales Pilotmanifest](</G:/TraWalpResearch/import-artifacts/f01-task962-taxonomy-completion-v1/run-620e8607919d4e66/manifest.json>)

#### Task 9.7.1 – Pragmatic Historical SEC Gap Recovery & Coverage Assessment

- **Datum:** 2026-12-01
- **Git-Stand:** `SEC-integration` bei `45617a1a2c592951ddb067eb69c0c7eea5eec1e8`, uncommitteter Arbeitsstand mit vorbestehendem Task-9.7-Budgetdiff.
- **Status:** COMPLETED im Implementierungs- und Offline-Testscope. Die reale Recovery folgt im expliziten Nutzerlauf.
- **Ziel:** Die reparierbaren Lücken des realen 50er-Backfills mit begrenztem Aufwand schließen und die historische Abdeckung samt Restlücken ausweisen.
- **Änderungen:** Der ergänzende One-Shot übernimmt das reale Abschlussmanifest und persistiert Fortschritt pro Familie, URL und Filing im isolierten Recovery-Verzeichnis. Das archivierte Reuse zählt als Extraktion. Die Coverage bindet Accounting-Entscheidungen an die jeweilige Filing-Periode und hält die Original-, DTS-, Accounting-, PIT- und Security-Evidenz getrennt.
- **Tests:** 30 fokussierte Offline-Tests mit Arelle 2.47.5 bestanden. Sie prüfen die exakten Taxonomiepfade, ZIP-/Hash-Prüfung, begrenzte HTTP-Retries, Filing-Reuse, Resume und Freigabegrenzen. Der vollständige lesende Baseline-Audit verarbeitete 50 CIKs, 2.952 Filing-Zeilen und 26.730 Kennzahl-Filing-Zeilen aus 41.943.578.273 logischen Shard-Bytes. Die Probe im Speicher dauerte 777 Sekunden und führte keine neue Extraktion aus. Offizielle Taxonomiebytes im Speicher geprüft. Ruff und `git diff --check` bestanden.
- **Ergebnis:** Die 2009er-ZIP liefert alle 16 direkt fehlenden URI-Members. Die daraus ermittelte gemeinsame Closure ist vollständig. Die FASB-ZIP enthält das GAAP-Supplement und das SRT-Supplement ist separat veröffentlicht. Das Task-9.7-Manifest und die vier archivierten NKE-Accounting-Zeugen wurden an ihre vorhandenen Belege gebunden.
- **Neue Blocker:** Reale Arelle-Recovery-Ergebnisse und HTTP-502-/504-Retry-Outcomes fehlen bis zum Nutzerlauf. Die neun übrigen Inline-Fälle und 28 Amendments brauchen zusätzliche Review-Evidenz. Materialität bleibt je Perioden- und Research-Scope zu beurteilen.
- **Geschlossene Blocker:** Die exakten offiziellen Quelldateien für die zwei gemeinsamen Taxonomiefamilien sind identifiziert. Der alte Resolverpfad akzeptiert jetzt die exakten 2009er-Releasereferenzen.
- **Nächster Schritt:** `.\.venv\Scripts\python.exe -B scripts/run_f01_task971.py` ausführen und die erzeugte Coverage für den nächsten Research-Scope abnehmen.
- **Evidenz:** [Runner](../scripts/run_f01_task971.py) · [Tests](../tests/test_f01_task971.py) · [Gebundenes Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task97-historical-sec-backfill-v1/reports/39ac8e390aa373f9129cf5db/manifest.json>). Der Recovery-Lauf publiziert unter `G:/TraWalpResearch/import-artifacts/f01-task971-recovery-v1`.

#### Task 9.8 – Historical Fundamental Quality Qualification & Research Readiness

- **Datum:** 2026-12-01
- **Git-Stand:** `SEC-integration` bei `6739830acb7fbaaea5f875d22888570d8da6a6b8`, sauberer Ausgangsstand. Implementierung uncommittet.
- **Status:** COMPLETED im Implementierungs- und Stichprobenscope. Der reale vollständige Qualitätslauf steht aus.
- **Ziel:** Originalfundamentals nach Accounting-Semantik und historischer Sichtbarkeit beurteilen und einen isolierten Research-Export vorbereiten.
- **Änderungen:** Task 9.8 bindet den Task‑9.7.1‑Abschluss sowie bestehende V1-, E.11- und E.13-Evidenz. Der Runner persistiert atomar pro Filing und publiziert SQLite, Coverage, Missingness, Konflikte, PIT-Intervalle und Readiness im versionierten Research-Pfad. Für historische Sichtbarkeit zählen originale Acceptance-Bindungen und der Prüfzeitpunkt. Für die fachliche Auswahl zählen die bestehenden gebundenen Zulassungen.
- **Tests:** 27 fokussierte Offline-Tests mit synthetischem Ende-zu-Ende-Lauf, Zeitgrenzen, Abbruch-/Resume und gezielter Quellinvalidierung bestanden. Reale Stichprobe im Speicher mit gesperrten Sockets und SQLite-Konsistenzprüfung. Ruff und `git diff --check` bestanden.
- **Ergebnis:** Recovery-Manifest `7333336577cb4c9ae1ee2d7e8a00ee892d113185a5215f8d1d7c10f9621603cc` mit 2.915 Extraktionen, 37 akzeptierten und 14 potenziell materiellen Lücken bestätigt. Das höchste gebundene Filing-Datum ist der 20.11.2026. In elf 2010er Kontrollfilings wurden 227 relevante Beobachtungen ihrer eigenen Periode erfasst. Davon haben 184 einen belegten historischen Veröffentlichungszeitpunkt und keine eine gebundene Accounting-Qualifikation. Das Oracle-Amendment vom 31.08.2010 bleibt offen. Zwei manuelle und zwei automatisiert archivierte NKE-Zulassungen sowie zehn E.11-Qualifikationen wurden in zusätzlichen Stichproben erkannt.
- **Neue Blocker:** Die Kennzahlen und Serien mit hinreichender Evidenz für konkrete statistische Analysen lassen sich erst nach dem vollständigen Qualitätslauf abnehmen. Historische Security-, Markt- und Trading-Eignung brauchen separate Belege.
- **Geschlossene Blocker:** Der reale technische Recovery-Abschluss ist gebunden. Der Offline-Export und seine getrennten Accounting- und PIT-Sichten sind implementiert und fokussiert geprüft.
- **Nächster Schritt:** `.\.venv\Scripts\python.exe -B scripts/run_f01_task98.py` ausführen und Readiness nach Kennzahl, Definition, Periode und verfügbarem Kohortenumfang prüfen.
- **Evidenz:** [Runner](../scripts/run_f01_task98.py) · [Tests](../tests/test_f01_task98.py) · [Recovery-Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task971-recovery-v1/239f492fa819eb3b/manifest.json>). Der vollständige Lauf publiziert unter `G:/TraWalpResearch/import-artifacts/f01-task98-fundamental-quality-v1`.

#### Task 9.8.1 – Conservative Accounting Qualification Expansion & Historical Research Readiness

- **Datum:** 2026-12-04
- **Git-Stand:** `SEC-integration` bei `6c6c7e4b23e8f946c869598489ad397a4c1d24c6`, sauberer Ausgangsstand. Implementierung uncommittet.
- **Status:** COMPLETED im Implementierungs- und Stichprobenscope. Realer Kohortenlauf ausstehend.
- **Ziel:** Die fachlich belegte Research-Abdeckung mit wenigen überprüfbaren Regeln erweitern und mit dem realen Task-9.8-Benchmark vergleichen.
- **Änderungen:** Der Runner liest den bestehenden SQLite-Export und prüft bei passenden Kandidaten die gebundenen Original-Linkbases im Arelle-Shard. Exakte Regelentscheidungen und Ursachen werden pro Kennzahl und Filing gesichert. Der neue Export enthält getrennte bestehende Qualifikationen, Research-Regel-Evidenz, Diagnostik und strikte Research-PIT-Intervalle.
- **Tests:** 28 fokussierte Offline-Tests einschließlich Ende-zu-Ende, Hashbindung, Originalversion, isolierter Freigaben und kennzahlbezogenem Resume. Lesende reale Stichprobe mit deaktivierten Sockets. Ruff und `git diff --check` bestanden.
- **Ergebnis:** Baseline-Manifest `d870f6f881348142e2417134c4544522b2ca45ceda42f7781b31eb2f23868c87` mit 2.911 Berichtsslots und maximal einem Unternehmen im strikten Sechs-Metriken-Benchmark bestätigt. Vor der Regelerweiterung hatten 2.543 Revenue- und 2.616 OCF-Slots numerische Evidenz ohne Accounting-Qualifikation. Die Stichprobe verifiziert 14 zusätzliche Oracle-Beobachtungen von 2010 und je sechs bei Abbott und Walmart 2018, jeweils mit strikter Originalversionsevidenz. Für Nike, Costco und Microsoft fehlte in den geprüften Filings der positive Konzernabschluss-Nachweis der Regel. Das Oracle-Amendment bleibt offen.
- **Neue Blocker:** Neue Readiness-Zahlen für die gesamten 50 Unternehmen fehlen bis zum Nutzerlauf. Die 37 SEC-Restlücken, ungeklärte Schulden-/Aktienklassenscopes und fehlende Eingangsbelege für Ableitungen bleiben sichtbar.
- **Geschlossene Blocker:** Der veröffentlichte 9.8-Benchmark, Regeln und Checkpoint-Pfad sind im geprüften Scope gebunden.
- **Nächster Schritt:** `.\.venv\Scripts\python.exe -B scripts/run_f01_task981.py` ausführen und die gleichzeitige Abdeckung je Definition, Periode und Entscheidungszeitpunkt abnehmen.
- **Evidenz:** [Runner](../scripts/run_f01_task981.py) · [Tests](../tests/test_f01_task981.py) · [Task-9.8-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task98-fundamental-quality-v1/e549746276de34a3/manifest.json>).

**Nachtrag 04.12.2026.** Task 9.8.2 prüfte das anschließend publizierte 9.8.1-Abschlussmanifest und den gebundenen Coverage-Bericht per SHA-256. Der frühere offene Kohortenlauf ist mit `COMPLETE_WITH_ACCOUNTING_GAPS` abgeschlossen. Der neue Research-Bestand trägt keine Canonical-, Strategie- oder PIT-Trading-Freigabe. [Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task981-accounting-qualification-v1/287f0851ceb6ca6f/manifest.json>)

#### Task 9.8.2 – Champion F Missing-Data Robustness, Compatibility Audit & Regression Validation

- **Datum** 2026-12-04.
- **Git-Stand** `SEC-integration` bei `7e435540ba344787272c49eaa4c6b8af452af09b`. Sauberer Ausgangsstand. Auditerweiterung im uncommitteten Arbeitsstand.
- **Status** COMPLETED im Auditscope mit `COMPLETE_WITH_MATERIAL_FINDINGS`.
- **Ziel** Datenpfad und wirtschaftliche Folgen fehlender, inkonsistenter oder historisch unzureichend belegter Fundamentalevidenz mit begrenzten Offline-Fixtures prüfen.
- **Änderungen** Der Runner publiziert neun versionierte Audit-Artefakte und ein Manifest. Er bindet Code, Config, die lokalen Test-Fixtures, die vorhandenen E.13- und Task-9.8.1-Belege und die archivierte U0-Regression. Die Änderungen betreffen den Auditpfad.
- **Tests** 77 fokussierte Offline-Tests, darunter eingefrorene Champion-Entscheidungen, CC-01, Observation, Shadow, Journal-Verifikation, E.11/E.12/E.13 und die neuen synthetischen Proben. Der zweite Runner-Aufruf hat den Abschluss ohne Reprocessing wiederverwendet. Alle neun Report-Hashes stimmen. Ruff-Check, Ruff-Formatprüfung und `git diff --check` bestanden.
- **Ergebnis** Champion F erhält Q/V-Scores, OCF-Hard-Filter und Marktkapitalisierung mittelbar aus SEC-Fundamentals. Fehlender ROIC hob Quality von 75 auf 100 und wechselte die simulierte Position von BBB zu AAA. Beide Reader ließen eine nach Marktschluss akzeptierte Meldung bereits über den Filed-Tag in die Auswahl. Eine OCF-Probe belegte die Wirkung auf den Hard-Filter. Fehlende OCF bleibt von einem belegten Nullwert unterschieden.
- **Neue Blocker** Weitere PIT- oder Missingness-Änderungen brauchen einen gebundenen Wirtschaftsvergleich. Historische Inzidenz und Auswirkung über den Gesamtbestand sind offen. Die Eingangsartefakte des U0-Doppelreplays sind vorhanden. Dessen 5-GB-Snapshot wurde über Archivbindung und Größe zugeordnet, ohne neuen Vollhash oder Replay.
- **Geschlossene Blocker** Fehlender ROIC und der Filing-Tagesfilter haben im synthetischen Test eine reproduzierbare Wirkung. Der Audit übernimmt daraus keine neue Canonical- oder Trading-Freigabe.
- **Nächster Schritt** Die historischen Decision-Cutoffs und Originalversionen in einer begrenzten, gebundenen Signalauswertung vergleichen. Faktor- und Peer-Policy danach separat validieren.
- **Evidenz** Manifest-SHA-256 `cc6a4525673b65cb99ce3a247ffdf884a31dc35402a6a15081cd7712c3bf5611`. [Runner](../scripts/run_f01_task982.py) · [Audit-Tests](../tests/test_f01_task982.py) · [U0-Doppelreplay](../reports/f_reconstructed_u0_double_replay_audit.md) · [Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task982-champion-missingness-v1/f850ef9b33b55f7d/manifest.json>).

#### Task 9.8.3 – Champion F Point-in-Time Hardening & Economic Impact Validation

- **Datum** 2026-12-04.
- **Git-Stand** `SEC-integration` bei `401990cd6f5b11cb3beae0fab24732dc515eb44e`. Sauberer Ausgangsstand. Vergleichspfad im uncommitteten Arbeitsstand.
- **Status** COMPLETED im Auditscope mit `COMPLETE_WITH_PIT_DIFFERENCES`.
- **Ziel** Filed-Tag-Sichtbarkeit und strikte Acceptance-/Versionssichtbarkeit unter derselben Champion-Ökonomie vergleichen.
- **Änderungen** Der Adapter begrenzt beide Reader auf Aussagen, die am tatsächlichen regulären XNYS-Schluss historisch sichtbar und fachlich gebunden sind. Er behält übergebene Facts und ihre Reihenfolge für die bestehende Strategiearithmetik bei. Der Offline-Runner bindet Task 9.8.2, E.11/E.12/E.13, den Task-9.8-Export und den archivierten U0-Bestand. Ein zusätzlicher Timing-Vergleich auf Legacy-Facts misst die Sensitivität gegenüber belegten Filing-Cutoffs.
- **Tests** 22 fokussierte Offline-Tests einschließlich Kalender, beide Reader, Originale, Revisionen, Filed-Tag-Differenz, eingefrorene Champion-Entscheidungen, Observation, Journal und CC-01. Elf Output-Hashes geprüft. Der zweite Runner-Aufruf hat den Abschluss wiederverwendet. Ruff und `git diff --check` bestanden.
- **Ergebnis** Die synthetische Probe weist vor Acceptance OCF 40 nur im Filed-Tag-Pfad aus. Der strikte Pfad hält den Wert zurück und wechselt die simulierte T+1-Position von AAA zu BBB. Bei belegter Acceptance vor Handelsschluss stimmen Positionen, simulierte Trades und Equity exakt überein. Im realen Siebener-Scope 03.01.2022 bis 12.08.2026 lagen 42 von 130 verbundenen Filing-Zeilen nach dem ersten vom Filed-Tag erreichbaren Handelsschluss. Alle 42 enthalten Legacy-OCF-Facts. In drei Sessions mit jeweils 57 bis 68 archivierten Universumsmitgliedern änderte der isolierte Timing-Abgleich eine von 21 fokussierten Zeilen. MSFT-TTM-OCF sank am 25.01.2022 von 83,909 auf 81,945 Mrd. USD. Der Kandidat scheiterte in beiden Varianten am 52-Wochen-Hoch-Gate.
- **Neue Blocker** Für alle 21 strikten Vergleichszeilen fehlt vollständige Original- oder Peer-Evidenz. Im realen Ausschnitt gab es keine verbundenen Amendment-, Nicht-Handelstag- oder fehlenden Acceptance-Fälle. Dafür liegen synthetische Tests vor. Ein vollständiger neuer U0-Replay und eine Aktivierungsfreigabe fehlen.
- **Geschlossene Blocker** Akzeptanz-Cutoff, kalendarische Grenzfälle, Versionskonflikte, bestehende OCF-Semantik und synthetische Champion-Wirtschaftlichkeit sind isoliert reproduzierbar.
- **Nächster Schritt** Einen eigenständig freizugebenden Scope mit ausreichender Accounting-, Security- und Peer-Evidenz für den paarweisen historischen Wirtschaftsreplay festlegen. Missing-Factor-Gewichte bleiben bei Task 9.8.4.
- **Evidenz** Manifest-SHA-256 `dd268b9d14b7db8b87aed3ec61ebc578f6dee593b79b8e1ca3256fbef89593b6`. [Runner](../scripts/run_f01_task983.py) · [PIT-Adapter](../scripts/f01_task983_pit.py) · [Offline-Tests](../tests/test_f01_task983.py) · [Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task983-champion-pit-hardening-v1/280578d69f241f75/manifest.json>).

#### Task 9.9 – Wiederverwendbare SEC-Beschaffung und Unternehmensregister

- **Datum** 2026-12-04.
- **Git-Stand** `SEC-integration` bei `fed8fb8faf3bf37148eb960b4ec32b30ce708bcc`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** COMPLETED im Implementierungs- und Offline-Scope. Der reale Lauf steht aus.
- **Ziel** Eine wiederverwendbare Originalbeschaffung für weitere SEC-Reporting-Entities mit automatischer Kohortenbildung und persistentem Resume.
- **Änderungen** Der Runner registriert die vorhandenen 50 CIKs als Baseline. Aus dem lokalen Submissions-Archiv wählt er bis zu 40 weitere CIKs in stabiler Reihenfolge, mit US-Börsenlabel im Archiv und mindestens einem eindeutig gebundenen Jahresfiling. Die Labels beschreiben den Archivstand. Akzeptierte Originale und Metadaten-Review-Fälle sind getrennt. Für reale Abrufe verwendet der Runner den bestehenden Originalcache, die Dokument-Receipts, den SEC-Client und dessen gemeinsamen Rate-Limiter. Register und Checkpoints liegen unter `G:/TraWalpResearch/import-artifacts/f01-task99-sec-expansion-v1`. Das Register enthält die Ansicht `company_registry`.
- **Tests** Neun fokussierte Offline-Tests bestanden. Die Fälle prüfen Auswahl, Quellenbindung, Resume innerhalb eines Filings, Folgekohorten, lokale Reuse-Receipts und persistente SEC-Pausen. Ruff und `git diff --check` bestanden.
- **Ergebnis** Zweimal derselbe Dry-Run-Plan `5a2a98e7acd853edabe8493a7c073a3875f9b6cfeddcb963633e2bd8550202e0`. Quelle durch `d0392ebbba463b4da8485e786c9986d163e02a57532197fb84c33491b27dbc20` gebunden. 40 neue CIKs mit 2.628 Originalzielen ab 2010 bis zum Quellenstand 21.11.2026, darunter 635 10-K, 1.977 10-Q, drei 20-F und 13 40-F. Weitere 105 Fälle bleiben im Review. Null Netzwerkanfragen und keine persistente Registry im Dry-Run.
- **Neue Blocker** Reale SEC-Verfügbarkeit und tatsächlich verifizierte Originalsets stehen bis zum manuellen Lauf aus. Originale bleiben isolierte technische Evidenz. Accounting-, Security- und Trading-Freigaben folgen separaten Verträgen.
- **Geschlossene Blocker** Automatische Kohortenbildung, lokaler Dokument-Reuse und Fortsetzung des gebundenen Plans sind offline geprüft.
- **Nächster Schritt** Ersten Batch manuell mit `--execute` starten. Ein laufender Batch hat beim Wiederaufruf Vorrang. Nach seinem Abschluss plant `--execute --next-batch` die nächste Kohorte.
- **Evidenz** [Runner](../scripts/run_f01_task99.py) · [Planer](../scripts/f01_task99_plan.py) · [Tests](../tests/test_f01_task99.py) · [SEC-Quellenmanifest](</G:/TraWalpResearch/sec-originals/pilot01-20261121-175840/f01_sec_bulk_source_manifest.json>).

#### Task 10.0 – Champion F Rebaseline on New SEC Fundamentals

- **Datum** 2026-12-04.
- **Git-Stand** `SEC-integration` bei `042f70f11f7f8625cd216398d01b0ac063974357`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** COMPLETED im Implementierungs- und Preflight-Scope mit `COMPLETE_WITH_DATA_GAPS`. Historischer Backtest `NOT_EXECUTED`.
- **Ziel** Eine eigenständige Champion-F-Baseline aus der neuen SEC-Research-Datenbasis bei unveränderter Strategiearithmetik vorbereiten.
- **Änderungen** Der read-only Adapter verwendet ausschließlich streng versionierte Task-9.8-Originale und im erweiterten Modus zusätzlich geeignete Task-9.8.1-Regelwerte. Der Veröffentlichungs-Cutoff ist der reguläre XNYS-Schluss. Der Preflight unterscheidet den SEC-Quellenhorizont, das bis 12.08.2026 definierte Entwicklungsfenster und den späteren Holdout. Ein expliziter `--run` verwendet bei vorhandenem Fenster die eingefrorene Champion-Engine und ihre vorhandene Strict-Daily-Ausführungsprüfung.
- **Tests** 15 fokussierte Offline-Tests bestanden. Der neue CLI-Pfad wurde mit einer synthetisch gebundenen Markt- und SEC-Kohorte bis zur Publikation von Kandidaten, Positionen, Ausführungslegs, Equity und Kennzahlen geprüft. Die bestehenden Champion-, E.13- und Daily-Integritätsregressionen bestanden. Ruff und `git diff --check` bestanden. Im realen Preflight stimmen elf Artefakt-Hashes und der Wiederaufruf hat denselben Abschluss verwendet.
- **Ergebnis** Der SEC-Horizont reicht vom 01.01.2010 bis zum Quellenstand 20.11.2026. Der strikte Modus enthält 4.072 verwendbare Eingangsbeobachtungen mit Originalintervall für 47 CIKs. Der erweiterte Research-Modus enthält 9.825 für 50 CIKs. An 850 festen Unternehmens-Jahresendproben je Modus war TTM-OCF in 57 beziehungsweise 350 Fällen berechenbar. ROIC war an diesen Proben nicht berechenbar. Beide Modi haben null zugelassene Issuer-Shares. Die gebundene Forward-Inventur zeigt 11.459 technisch nutzbare Symbol-Sessions und keine historisch gemeinsam qualifizierte Security-/Marktgrundlage. Development und Holdout haben damit kein freigabefähiges Ausführungsfenster.
- **Neue Blocker** Belegte Issuer-Aggregat-Shares für die Marktkapitalisierung sowie ein gemeinsamer historisch qualifizierter Security-, Markt- und Kalenderzeitraum fehlen. Weitere für die Score-Vollständigkeit relevante Komponenten wie EPS und D&A sind in den gebundenen Exporten nicht als Champion-Inputs nachgewiesen. Das ist keine Aussage über Rendite.
- **Geschlossene Blocker** Der SEC-only Screener-/Engine-Pfad ist implementiert. Die synthetische Probe dokumentiert Peer-Scores, T+1, 5 bps Slippage, Portfolio-C1 und reproduzierbare Outputs.
- **Nächster Schritt** Die genannten Source-/Markt-/Security-Lücken für einen konkreten historischen Scope schließen und mit dem Preflight belegen. Der erste reale Backtest bleibt ein separater Lauf. Task 10.1 und Advanced Statistical Screening erhalten keine automatische Aktivierung.
- **Evidenz** Preflight `F_CHAMPION_SEC_REBASELINE_V1/09519799d8eb01c3a062`, Manifest-SHA-256 `fa098609b87f186c07d368d519a24502921d0bad778281f2bc26355b0d2b297c`. [Manifest](</G:/TraWalpResearch/import-artifacts/f01-task100-champion-sec-rebaseline-v1/09519799d8eb01c3a062/baseline_manifest.json>) · [Bedienung](f01_task100_sec_rebaseline.md) · [Runner](../scripts/run_f01_task100.py) · [Tests](../tests/test_f01_task100.py).

#### Task 10.0.1 – Complete Champion F Fundamental Coverage & Continuous SEC Ingestion

- **Datum** 2026-12-04.
- **Git-Stand** `SEC-integration` bei `271fc7dca761ee261059f54dbd242ae05ec4fc53`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** Implementierung abgeschlossen. Reale Stichprobe `COMPLETE_WITH_ACCOUNTING_GAPS`. Vollständige historische Qualifikation ausstehend.
- **Änderungen** Der Offline-Audit und der versionierte SQLite-Export verarbeiten die 20 direkten Champion-F-Kennzahlen. Task 9.9 erhält einen separaten Processing-Runner mit bestehendem DTS-/Arelle-Reuse und SQLite-Checkpoints je Filing. Task 10.0 kann fertige Manifeste im strikten oder erweiterten Research-Modus einlesen. Die alte Standard-Quellenbindung gilt weiter.
- **Tests** 40 fokussierte Offline-Tests für den neuen Export, Task-9.9-Processing, die Task-10.0-Integration und die wiederverwendeten Task-9.8.1-Regeln bestanden. Dazu neun ausgewählte PIT- und Fundamentalregressionen. Ruff und `git diff --check` bestanden. Reale Stichprobe und Wiederaufruf auf denselben Microsoft- und Nike-Shards geprüft.
- **Ergebnis** 431 gemappte Rohvorkommen innerhalb der zwei Shards. Sechs zusätzliche Research-Beobachtungen mit Original-/PIT-Evidenz, davon je zwei für verwässertes EPS und Steueraufwand sowie je eine für kurzfristige Vermögenswerte und Verbindlichkeiten. Bei 18 gemappten Shares-Vorkommen waren null als Issuer-Aggregate qualifizierbar. Der Wiederaufruf verwendet beide Checkpoints und denselben Bericht.
- **Blocker** Die echte 50er-Coverage ist noch zu messen. Am Prüfpfad lag kein abgeschlossenes Task-9.9-Register vor. Ein historischer Backtest benötigt weiterhin unabhängige Security-, Corporate-Action- und Marktevidenz. Canonical- und Trading-Freigaben stehen auf `false`.
- **Nächster Schritt** Die historische Erweiterung mit `--build` veröffentlichen und das neue Manifest im Task-10.0-Preflight prüfen. Künftige abgeschlossene Task-9.9-Batches im separaten Offline-Runner verarbeiten.
- **Evidenz** Manifest-SHA-256 `ca2ab81166c175c53255a8356411efbcc7970a579dc9b46bcf1628bef75c9135`. [Stichprobenmanifest](</G:/TraWalpResearch/import-artifacts/f01-task1001-fundamental-expansion-v1/audits/a504aa092c03003f/c93f30955ee5c342a84c2608/manifest.json>) · [Offline-Tests](../tests/test_f01_task1001.py).

#### Task 10.0.2 – Automatic SEC Acquisition → Arelle → Research Database Pipeline

- **Datum** 2026-12-04.
- **Git-Stand** `SEC-integration` bei `301988787c8c453bfae4c9b2dceb4a703a988e36`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** COMPLETED im Implementierungs- und Offline-Prüfumfang. Erster realer Ingestion-Lauf ausstehend.
- **Änderungen** Der Task-9.9-Ausführungsbefehl priorisiert alte, unvollständig verarbeitete Batches. Er startet Task 10.0.1 mit vollständiger Batch-ID, geprüftem Download-Manifest-Hash und begrenzten Ressourcen als separaten Offline-Prozess. Der gemeinsame Bericht weist Beschaffung, Verarbeitung, Review und Publikation separat aus. Die explizite DTS-Review-Entscheidung ist an den Filing-Checkpoint und ihre Begründung gebunden.
- **Tests** 42 fokussierte Offline-Tests für die neue Verkettung und die bestehenden Task-9.9-, 10.0.1- und Task-10.0-Pfade. Ruff und `git diff --check` bestanden. Reale CLI-Dry-Run-Probe und separater Worker-Start mit nicht vorhandenem Batch geprüft.
- **Ergebnis** Offline belegt sind ältester Batch zuerst, unveränderter Download-Checkpoint beim Processing-Resume, Wiederaufnahme nach Filing-Limit, kumulative Publikation und blockierter Übergang bei Hashfehlern. Der reale Dry-Run plant 40 CIKs und 2.628 Originalziele. Am vorgesehenen Pfad liegt kein Task-9.9-Register vor.
- **Neue Blocker** Reale SEC-Verfügbarkeit und tatsächliche DTS-Gaps des ersten neuen Batches stehen bis zum manuellen Lauf aus. Der historische Build und das Security-/Marktfenster für Champion F folgen ihren separaten Verträgen.
- **Nächster Schritt** Ersten Batch mit `--execute --next-batch` starten und dieselbe CLI bei `PARTIAL_RESUMABLE` erneut aufrufen. Abschluss und gebundenen Research-Snapshot am Ingestion-Manifest prüfen.
- **Evidenz** [Orchestrierung](../scripts/f01_task1002_ingestion.py) · [Offline-Tests](../tests/test_f01_task1002.py) · [SEC-Runbook](f01_task99_sec_expansion.md).

#### Task 10.0.2.1 – SEC Transient Failure Recovery

- **Datum** 2026-12-05.
- **Git-Stand** `SEC-integration` bei `4b07045e4633e78a36a856f0039274b07d7e9892`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** Implementierung offline validiert. Reale Recovery `NOT_EXECUTED`.
- **Ziel und Änderungen** Temporäre HTTP-Fehler im unveröffentlichten Batch gezielt nachbearbeiten. Versuchsreservierung, ursprüngliche Fehlerbelege, einzelne HTTP-Ergebnisse und Filing-Abschluss sind im bestehenden Register gebunden. Der separate 404-Bericht liest nur vorhandene Belege.
- **Tests** 33 Offline-Tests bestanden, davon 15 neue Recovery-Tests und 18 bestehende Task-9.9-/10.0.2-Regressionen. Ruff und `git diff --check` bestanden. Reale 404-Diagnose meldete den belegten `.ingestion.lock` vor dem Registerzugriff.
- **Ergebnis** Limit von zwei zusätzlichen Recovery-Versuchen pro Filing und mindestens 60 Sekunden Abstand. Authentifizierungs- und Rate-Limit-Blocker stoppen die Recovery. Die Offline-Probe ließ erfolgreiche Filings aus und bestätigte die reguläre Übergabe an den bestehenden Arelle-Pfad.
- **Blocker und nächster Schritt** Nach Freigabe des Locks die 404-Diagnose und gezielte Recovery für die bestehende Batch-ID ausführen. Der Nutzer meldete 30 temporäre Fälle, 137 HTTP-404-Fälle und 11 lokale Reviews. Die reale Verteilung der 404-Ressourcen ist noch unbelegt.
- **Evidenz** [Recovery](../scripts/f01_task10021_recovery.py) · [Offline-Tests](../tests/test_f01_task10021.py) · [Task-9.9-Runbook](f01_task99_sec_expansion.md).

#### Task 10.0.2.2 – Historical DTS Root-Cause Analysis & Taxonomy Recovery

- **Datum** 2026-12-05.
- **Git-Stand** `SEC-integration` bei `b33f2f7d817cea47bcd22f40f5246e4285361a9c`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** `COMPLETE_DTS_DIAGNOSIS` für die 56 Filings aus dem veröffentlichten Ingestion-Bericht. Offline-Reparatur und externe Beschaffung stehen aus.
- **Ziel und Änderungen** Originalreceipts, Index, Dokumenttypen, `schemaRef`, Resolver-Seeds und Closure-Hashes anhand der gebundenen Dateien prüfen. Fehlende Original-URIs aggregieren und lokale sowie externe Recovery-Schritte mit Quellenbindung dokumentieren.
- **Tests** 13 fokussierte Offline-Tests bestanden, davon sieben neue und sechs gezielte Regressionen. Ruff und `git diff --check` bestanden. Reale Diagnose aller 56 Filings und Wiederverwendung beim identischen Aufruf ohne Netzwerk und ohne Zugriff auf die Arbeitsdatenbank bestätigt.
- **Ergebnis** 33 HTML-Originalsets ohne separaten XBRL-Anhang oder Inline-Einstiegspunkt. 13 US-GAAP-2009-Fälle und ein FASB-2022-Q3-Fall erreichen eine vollständige Closure mit dem versiegelten 9.7.1-Cache. Neun IFRS-Fälle brauchen exakte Originale und eine separat geprüfte Resolver-Erweiterung. Insgesamt 17 historisch fehlende URIs.
- **Blocker und nächster Schritt** 9.7.1-Originalarchive und Bindungen in einer separaten Resolver-Evidenz bereitstellen. Je eine Offline-Arelle-Probe für US-GAAP 2009 und FASB 2022 Q3 ausführen. IFRS nur nach Freigabe beschaffen. Die 33 HTML-Fälle bleiben außerhalb der Taxonomie-Reparatur.
- **Evidenz** Diagnosemanifest SHA-256 `295ea281ddbac3698a6487e83691e10b4ef9b0998441cbb93912e8552ee8dd58`. [Diagnosemanifest](</G:/TraWalpResearch/import-artifacts/f01-task10022-dts-recovery-plan-v1/662d7731c9a67fcef04c2792/manifest.json>) · [Task-9.9-Runbook](f01_task99_sec_expansion.md) · [Offline-Tests](../tests/test_f01_task10022.py).

#### Task 10.0.2.3 – Historical DTS Recovery & Safe Arelle Reintegration

- **Datum** 2026-12-05.
- **Git-Stand** `SEC-integration` bei `bbac7916406f45ab93440b64041b4c02b80ed22a`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** `COMPLETE_LOCAL_DTS_RECOVERY`. Schreibgeschützter Check `EXTRACTION_CACHE_HANDOFF_READY`. Aktivierung und fachliche Nachqualifikation stehen aus.
- **Ziel und Änderungen** Den versiegelten Taxonomie-Cache pro Filing in eine getrennte, gehashte Resolver-Lineage übernehmen. Bestehende Arelle- und Qualifikationsmodule blieben unverändert. Die zwei Piloten sperren die Ausweitung bis zum beidseitigen Erfolg. Eine unabhängige CLI bereitet die spätere Cache-Übergabe vor.
- **Tests** 19 fokussierte Offline-Tests, Ruff und `git diff --check` bestanden. Reale Pilotextraktion, restliche zwölf Filings, identischer Wiederaufruf und schreibgeschützter Handoff aller 14 verifiziert.
- **Ergebnis** 14 vollständige Shards mit 10.894 Rohbeobachtungen. Der 2009er Pilot enthält 251, der FASB-Pilot 2.016. Der zunächst ungebundene Dimensionsbezug des US-GAAP-Piloten wurde exakt aus dem Arelle-2.47.5-Wheel belegt. Der Policy-Hash `26e127545c3db8ed570b7519d744098ba3d910d2c8c23562894fd96cdb1ad7d6` blieb gleich. Null der 3.628 fachlich abgeschlossenen Checkpoints wurden invalidiert.
- **Blocker und nächster Schritt** Die optionale manuelle Cache-Aktivierung und der reguläre Accounting-Resume bleiben getrennt. Neun IFRS-Filings brauchen einen separaten Quellenauftrag. 33 HTML-Filings benötigen einen eigenen Evidenz- und Statusvertrag.
- **Evidenz** Manifest SHA-256 `00d95549d914d1ae4313cf7be6ef967b3e8754648bf3b4d036905e931ff97a11`. [Recovery-Manifest](</G:/TraWalpResearch/f01-dts23/f25d5817aee5067fc2bb8538/manifest.json>) · [Policy-Impact](</G:/TraWalpResearch/f01-dts23/f25d5817aee5067fc2bb8538/policy_impact.json>) · [Runbook](f01_task10023_historical_dts_reintegration.md).

#### Task 10.0.3 – Historical Market & Security Evidence

- **Datum** 2026-12-05.
- **Git-Stand** `SEC-integration` bei `14af63a77ee37b115bd0f133e508ecc20095fc25`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** COMPLETED im Implementierungs- und Offline-Prüfumfang. Realer Pilot `MARKET_SECURITY_EVIDENCE_INCOMPLETE`. Backtest `NOT_EXECUTED`.
- **Änderungen** Der neue Runner bindet abgeschlossene Marktdaten-, Security-, Action- und Preflight-Berichte. Er verwendet `SymbolIdentityEpoch`, den bestehenden XNYS-Kalender und die unveränderten Task-10.0-Bundle-Validatoren. Der getrennte Provider-Pilot liefert einen begrenzten Offline-Abrufplan. Eine Research-Publikation mit qualifiziertem Markt-Bundle erfordert eigenständige, unabhängig geprüfte Quellen.
- **Tests** 39 fokussierte Offline-Tests einschließlich Markt-Bundle, Security-Konflikten, Split-Basis, fehlendem Warm-up, Shares, Hash-Konflikten und den ausgewählten Task-10.0-Regressionsfällen. Ruff und `git diff --check` bestanden. Reale Audit-Publikation, Wiederaufruf und Offline-Pilotplan ausgeführt.
- **Ergebnis** Im gebundenen Census sind 11.459 Forward-SIP/all-Symbolsessions technisch nutzbar und 92 datierte Security-Witnesses verfügbar. Keine qualifizierte Security-Epoche und kein qualifiziertes Development- oder Holdout-Fenster. Der dokumentarisch und nach lokaler SIP-Verfügbarkeit ausgewählte Pilot umfasst SPY, AAPL, ACN, ABT, ALK und AMD. Die separate Fundamentaldiagnose findet im gebundenen Task-10.0-Preflight in beiden Modi null qualifizierte Issuer-Shares.
- **Neue Blocker** Fehlende durchgehende historische Security-Epochen, offene Corporate-Action- und Adjustierungsnachweise sowie kein unabhängiger Review für einen vollständigen Markt-Pilot. Der spätere Provider-Abruf braucht eine separate Autorisierung und SIP-Entitlement-Prüfung.
- **Nächster Schritt** Für einen begrenzten SPY-/Security-Scope die fehlenden Nachweise und exakten Sessionlücken am Offline-Bericht binden. Erst bei veröffentlichtem Markt-Bundle den bestehenden gemeinsamen SEC-Preflight erneut prüfen.
- **Evidenz** Auditmanifest SHA-256 `d6aa47338706bed3f8fd80490e7f3994c20a81c2faf761a3b8d05cad4b2db770`. [Auditmanifest](</G:/TraWalpResearch/import-artifacts/f01-task1003-historical-market-security-v1/511a9c70e7cbd03cbe5a308f/source_evidence_manifest.json>) · [Offline-Abrufplan](</G:/TraWalpResearch/import-artifacts/f01-task1003-historical-market-security-v1/d1084694d142379d0db31d9e/provider_pilot_plan.json>) · [Runbook](f01_task1003_historical_market_security.md).

#### Task 10.0.4 – Verified Issuer Shares

- **Datum** 2026-12-05.
- **Git-Stand** `SEC-integration` bei `3cf10b830c7f8b0420ec14c834c4b20aceb0dc5e`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** `COMPLETE_RESEARCH_AUDIT` im dokumentierten Stichprobenumfang. Backtest `NOT_EXECUTED`.
- **Ziel und Änderungen** Shares-Ablehnungen aus einem abgeschlossenen, explizit gehashten Task-10.0.1-Snapshot rekonstruieren. Der isolierte Offline-Audit liest gebundene Arelle- und Originalnachweise und prüft DEI-/GAAP-Stichtage, Klassen, Acceptance, Originalversion und Market-Cap-Abhängigkeiten. Zwei hypothetische Research-Regeltypen sind dokumentiert.
- **Tests** 18 neue fokussierte Offline-Tests und vier gezielte Regressionen aus Task 10.0.1 und Task 10.0.3. Ruff und `git diff --check` bestanden. Reale Offline-Stichprobe auf sechs Filing-Identitäten und identischer Wiederaufruf. Kein Vollscan der Archivshards.
- **Ergebnis** Bestehender Snapshot-Bericht mit 13.481 gemappten Shares-Rohvorkommen, davon 13.480 numerisch und null qualifiziert mit Original-/PIT-Evidenz. In der Stichprobe stimmen die DEI-/GAAP-Stichtage bei Apple und Microsoft nicht überein. Nike, Alphabet und Fox haben mehrere dokumentierte Common-Klassen. Kein unabhängig belegter Single-Class-Emittent und kein Market-Cap-fähiger Zeitpunkt in der Stichprobe.
- **Blocker und nächster Schritt** Für einen der zwei hypothetischen DEI-Stichtage die unabhängige Klassenabdeckung und die kompatible historische Kurs- und Kapitalmaßnahmenbasis beschaffen. Task 10.0.3 enthält im gebundenen Prüfstand kein qualifiziertes Marktfenster. Der gemeinsame Champion-F-Preflight setzt beide Nachweise voraus.
- **Evidenz** Auditmanifest SHA-256 `762b8a1f2d1d48605386dd56d81106d7179a30be021d8da2dc921b0e221932c2`. [Auditmanifest](</G:/TraWalpResearch/import-artifacts/f01-task1004-issuer-shares-evidence-v1/62367d0b9dbbcb7f61279604/manifest.json>) · [Snapshot-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task1001-fundamental-expansion-v1/6e1a5ff33a747b1e391ca7a8/manifest.json>) · [Runbook](f01_task1004_issuer_shares_evidence.md).

#### Task 10.0.5 – Targeted Capital Structure & Historical Market Evidence Pilot

- **Datum** 2026-12-05.
- **Git-Stand** `SEC-integration` bei `763fe41ae9b55fe176dda145325c17ada1087d02`. Sauberer Ausgangsstand. Implementierung uncommittet.
- **Status** `COMPLETE_EVALUATION_WITH_EVIDENCE_GAPS`. Provider-Abruf und Backtest `NOT_EXECUTED`.
- **Ziel und Änderungen** Den kleinsten prüfbaren gemeinsamen Shares- und Marktumfang aus den beiden publizierten DEI-Kandidaten ableiten. Runner mit Offline-Plan und Evidenzprüfung, Original- und Marktprüfung über die bestehenden Verträge und separater Alpaca-Modus mit begrenzten, wiederaufnehmbaren Originalrequests.
- **Tests** Elf neue Offline-Tests und sieben gezielte Regressionen aus Task 10.0.3 und 10.0.4. Ruff und `git diff --check` bestanden. Reale Offline-Planung, erneute Prüfung des gebundenen Microsoft-Filings und identischer Wiederaufruf. Kein Netzverkehr.
- **Ergebnis** Microsoft ist der erste Pilot, Apple bleibt Reserve mit zusätzlicher Split-Prüfung im Warm-up. Das SEC-Original belegt den DEI-Stichtag 20.04.2023 und die Acceptance am 25.04.2023 um 20:07:43 UTC. Erster möglicher Bewertungsschluss 26.04.2023. Für MSFT und SPY je 331 Legacy-/U0-Sessions als Diagnose und null wiederverwendbare SIP/all-Originalsessions. Kein qualifizierter Shares-/Kurs-Join.
- **Blocker und nächster Schritt** Vollständige historische Microsoft-Kapitalstruktur, MSFT-/SPY-Epochen und Preis-/Kapitalmaßnahmenbasis belegen. Nur verbleibende SIP/all-Sessions des Fensters vom 18.01.2022 bis 11.05.2023 nach gesonderter Autorisierung beschaffen. Formelle Shares-Zulassung bleibt separat.
- **Evidenz** Planmanifest SHA-256 `085d3c27c2ecfdba24ca09cd608f859b8f326d4c14acfa209390c417e1b2bc4c`. Prüfmanifest SHA-256 `f5945f9db332af89e4eb3f01758c18b6f7bd14db57b55fe9d9c02118b7c1f743`. [Planmanifest](</G:/TraWalpResearch/import-artifacts/f01-task1005-targeted-capital-market-evidence-v1/943aa891453bbf82ad01f7c3/source_evidence_manifest.json>) · [Prüfmanifest](</G:/TraWalpResearch/import-artifacts/f01-task1005-targeted-capital-market-evidence-v1/5077d2725c8fd29f760e5b30/source_evidence_manifest.json>) · [Runbook](f01_task1005_targeted_capital_market_pilot.md).

## 18. Evidence & Source Index

| Thema | Maßgebliche Quellen |
| --- | --- |
| Repository- und historische Arbeitswege | [F01-Architekturindex](f01_research_architecture_index.md), [D.9 Audit](</G:/TraWalpResearch/import-artifacts/f01-comprehensive-audit-20261123-v1/final_audit.md>) |
| Strategy, Portfolio, Kosten und Regime | [Lifecycle](strategy-research-lifecycle.md), [Champion](../reports/champion_consolidation_audit.md), [Capacity](f-configured-capacity-research.md), [Regime](f-regime-capacity-research.md), [Alpha](../reports/f_champion_strategy_improvement_audit.md) |
| Inception, Forward und Economic | [Shadow-Vertrag](f-shadow-execution-v1.md), [Forward](../reports/f_forward_sip_shadow_contract_audit.md), [Reales Observation-Gate](../reports/shadow_pre_inception_final_audit.md), [Policy B](../reports/shadow_policy_b_implementation_audit.md) |
| D.11 Retirement und Expansion | [Retirement](f01_legacy_migration_retirement.md), [Canonical-Vertrag](f01_canonical_deduplication_contract.md), [50er-Vorbereitung](f01_historical_50_research_preparation.md) |
| Task 9 manuelle Aufnahme | [Runbook](f01_historical_50_manual_ingestion_runbook.md), [Architektur](f01_historical_50_ingestion_architecture.md), [Source Review](f01_historical_50_source_admission.md), [Accounting Review](f01_historical_50_accounting_admission.md) |
| Task 9.3 zweites NKE-Filing | [PowerShell-Ablauf](f01_task93_nke_append_runbook.md), [Selection und Read-only-Belege](</G:/TraWalpResearch/import-artifacts/f01-task9-ingestion-preparation-v1/f01-task9-nke-02>) |
| Task 9.4 Bulk Fundamentals | [Staging-Vertrag und PowerShell](f01_task94_historical50_bulk_staging.md), [50er-Preflight](</G:/TraWalpResearch/import-artifacts/f01-task94-historical50-preflight-v1/preflight.json>) |
| Task 9.5 Historische Readiness | [Task-9.5-Audit](f01_task95_historical_data_readiness.md), [v2-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task95-historical-data-readiness-v2/manifest.json>), [Task-9.6-Plan](</G:/TraWalpResearch/import-artifacts/f01-task95-historical-data-readiness-v2/acquisition_plan.json>) |
| Task 9.6 Historische Beschaffung | [Task-9.6-Runbook](f01_task96_historical_acquisition_runbook.md), [Task-9.6-Manifest](</G:/TraWalpResearch/import-artifacts/f01-task96-historical-acquisition-v1/81950c9139bb87880983c70bd1f89e6d2260ed7880c6583191b0209d6c90fa7e/manifest.json>), [Restbedarf](</G:/TraWalpResearch/import-artifacts/f01-task96-historical-acquisition-v1/81950c9139bb87880983c70bd1f89e6d2260ed7880c6583191b0209d6c90fa7e/sec_remaining_downloads.json>) |
| Task 9.6.1 Historische DTS | [Task-9.6.1-Runbook](f01_task961_taxonomy_resolution_runbook.md), [Manifest](</G:/TraWalpResearch/import-artifacts/f01-task961-taxonomy-resolution-v1/095e37465b3727a96a3080063c04cb5452a2565cde9fb502ddf320c6a880bbe9/manifest.json>) |
| Task 9.6.2 One-Shot | [Einstieg](../scripts/run_f01_task962.py), [Tests](../tests/test_f01_task962.py) |
| Task 9.7 SEC-Backfill | [Einstieg](../scripts/run_f01_task97.py), [Tests](../tests/test_f01_task97.py). Laufberichte entstehen unter `G:/TraWalpResearch/import-artifacts/f01-task97-historical-sec-backfill-v1`. |
| Task 9.7.1 SEC-Recovery | [Einstieg](../scripts/run_f01_task971.py), [Tests](../tests/test_f01_task971.py), [XBRL-US-Release](https://xbrl.us/xbrl-taxonomy/2009-us-gaap/), [SEC-Referenz für Q3](https://www.sec.gov/data-research/standard-taxonomies/security-based-swap-data-repositories). |
| Task 9.8 Fundamentalqualität | [Einstieg](../scripts/run_f01_task98.py), [Tests](../tests/test_f01_task98.py), [Recovery-Abschluss](</G:/TraWalpResearch/import-artifacts/f01-task971-recovery-v1/239f492fa819eb3b/manifest.json>). |
| Task 9.8.2 Champion F | [Einstieg](../scripts/run_f01_task982.py), [Tests](../tests/test_f01_task982.py), [Historischer U0-Doppelreplay](../reports/f_reconstructed_u0_double_replay_audit.md), [Abschlussmanifest](</G:/TraWalpResearch/import-artifacts/f01-task982-champion-missingness-v1/f850ef9b33b55f7d/manifest.json>). |
| Task 9.8.3 Champion PIT | [Runner](../scripts/run_f01_task983.py), [PIT-Adapter](../scripts/f01_task983_pit.py), [Historische Stichprobe](../scripts/f01_task983_real.py). |
| Task 9.9 SEC-Research-Erweiterung | [Runner](../scripts/run_f01_task99.py), [CIK-Auswahl](../scripts/f01_task99_plan.py), [Tests](../tests/test_f01_task99.py), [Gemeinsamer SEC-Rate-Limiter](../scripts/run_f01_historical_50_manual.py). |
| Task 10.0 SEC-Champion | [Runbook](f01_task100_sec_rebaseline.md), [Runner](../scripts/run_f01_task100.py), [Read-only-Adapter](../src/trading_system/research/sec_champion_inputs.py). |
| Task 10.0.1 SEC-Fundamentalerweiterung | [Historischer Runner](../scripts/run_f01_task1001.py), [Task-9.9-Runbook](f01_task99_sec_expansion.md), [Research-Export](../scripts/f01_task1001_export.py), [Tests](../tests/test_f01_task1001.py). |
| Task 10.0.2 Automatische Ingestion | [CLI](../scripts/run_f01_task99.py), [Orchestrierung](../scripts/f01_task1002_ingestion.py), [Batch-Checkpoint-Prüfung](../scripts/f01_task1002_state.py), [Tests](../tests/test_f01_task1002.py). |
| Task 10.0.2.1 SEC-Fehler-Recovery | [CLI](../scripts/run_f01_task99.py), [Recovery und 404-Diagnose](../scripts/f01_task10021_recovery.py), [Tests](../tests/test_f01_task10021.py). |
| Task 10.0.2.2 Historische DTS-Diagnose | [Offline-Runner](../scripts/run_f01_task10022.py), [Runbook](f01_task99_sec_expansion.md), [Tests](../tests/test_f01_task10022.py). |
| Task 10.0.2.3 Historische DTS-Recovery | [Offline-Runner](../scripts/run_f01_task10023.py), [Übergabe](../scripts/run_f01_task10023_activate.py), [Tests](../tests/test_f01_task10023.py), [Runbook](f01_task10023_historical_dts_reintegration.md). |
| Task 10.0.3 Historischer Markt-/Security-Pilot | [CLI](../scripts/run_f01_task1003.py), [Evidenz](../scripts/f01_task1003_evidence.py), [Pilotprüfung](../scripts/f01_task1003_market.py), [Tests](../tests/test_f01_task1003.py). |
| Task 10.0.4 Historische Issuer-Shares | [CLI](../scripts/run_f01_task1004.py), [Quellenprüfung](../scripts/f01_task1004_sources.py), [Shares-Evidenz](../scripts/f01_task1004_shares.py), [Tests](../tests/test_f01_task1004.py). |
| Task 10.0.5 Kapitalstruktur- und Markt-Pilot | [CLI](../scripts/run_f01_task1005.py), [Evidenzprüfung](../scripts/f01_task1005_evidence.py), [Alpaca-Pilot](../scripts/f01_task1005_provider.py), [Tests](../tests/test_f01_task1005.py). |
| G0–G6 historisch | [Copy-Preparation](f01_migration_preparation_script.md), [G3](f01_migration_rehearsal_script.md), [G4–G6 V1](f01_migration_acceptance_script.md), [Acceptance V2](f01_acceptance_v2.md), [Approval](f01_acceptance_v2_approval.json) |
| SEC, Arelle, Canonical und E.13 | [Bulk](f01_sec_bulk_download.md), [Filing](f01_original_filing_evidence.md), [Pilotimport](f01_sec_bulk_pilot_import.md), [E.13](../reports/f01_canonical_research_reader_audit.md), [E.5](../reports/f01_historical_pit_qualification_audit.md) |
| Historical Market und Security | [D.6](../reports/f01_historical_security_50_issuer_preflight_audit.md), [D.7](../reports/f01_historical_market_feasibility_audit.md), [D.8](f01_alpaca_historical_sip_coverage.md), [U1](../reports/f_u1_research_parked_status.md) |
| Quellenbestand der Baseline | [Inventar](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/source_inventory.csv>), [Belegmatrix](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/evidence_matrix.csv>), [Baseline-Manifest](</G:/TraWalpResearch/import-artifacts/f01-project-state-baseline-v1/baseline_manifest.json>) |

## 19. Audit Methodology & Limitations

Der Offline-Lauf inventarisierte und las vollständig 169 zugängliche Projekt-Markdowns, 160 im Repository und neun im Research-Baum. Er klassifizierte den Inhalt einschließlich Überschriften, Entscheidungen, Validierungsangaben, Status-/Gap-Aussagen, Querverweisen und ursprünglichen SHA-256-Werten. Der strukturierte Inhalt ist je Quelldokument im Belegsatz erhalten. Die fachliche Synthese gleicht maßgebliche Aussagen mit Git, Code, gebundenen Berichten und nachfolgenden unabhängigen Results ab. Automatisch extrahierte Statuswörter sind keine Freigaben. Primärbelege haben Vorrang vor älteren Audits und Plänen. Unterschiedliche Daten-/Zeit-/Freigabescopes bleiben vergleichbar beschrieben und getrennt.

16 ACL-gesperrte Fixture-Unterbäume unter `reports/` wurden als nicht lesbar protokolliert. Kein einzeln identifizierter Markdown-Pfad war unlesbar. Die Anzahl etwaiger Dokumente in den gesperrten Unterbäumen ist `UNKNOWN`. Installierte Drittanbieterumgebungen, Git-Interna, neue Auditdateien und synthetische/duplizierte Test-Checkouts waren außerhalb des fachlichen Dokumentationsscopes. Zwei D.9-Textdateien enthalten bereits beschädigte Zeichen; numerische Kernaussagen wurden gegen ihre CSV-/JSON-Evidenz abgeglichen. Vollständige nicht lokale Chat-Historien wurden nicht als Quelle vorausgesetzt.

Die D.10-Baseline prüfte die fünf kleinen Originalseals gegen V2. Historische Code- und Runtime-Bindungen bleiben dokumentiert. Bytegebundene Rehearsal-Prüfungen sind mit den lokal entfernten Originalmitgliedern nicht reproduzierbar. D.11 öffnete keine geschützte Datenbank und führte keine Downloads, Provider-Calls, Strategiereplays oder G0–G6-Gates aus.

## 20. Next Recommended Task

**Ersten SEC-Research-Batch fachlich fortsetzen.** Die belegten
14 Recovery-Shards bei freiem Processing-Lock explizit übergeben.
Danach die bestehende fachliche Verarbeitung des Batches fortsetzen.
[Recovery-Runbook](f01_task10023_historical_dts_reintegration.md)

**Ein unabhängiges SEC-Backtestfenster qualifizieren.** Überprüfbare Issuer-Shares,
historische Security-Epochen und passende Daily-Bars für den gewählten Research-Scope
binden. Dann den Task-10.0-Preflight wiederholen und erst bei geeignetem Development-
oder Holdout-Fenster den separaten Backtest starten. [Task-10.0-Bedienung](f01_task100_sec_rebaseline.md)
