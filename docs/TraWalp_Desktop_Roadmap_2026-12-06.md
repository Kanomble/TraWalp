# TraWalp — Übergabe & Roadmap für ChatGPT Desktop

**Stand:** 06.12.2026 · **Projekt:** TraWalp · **Arbeitszweig:** `SEC-integration` (lokal verifizieren)  
**Geltungsbereich:** Konsolidierung der in diesem Chat behandelten SEC-/DTS-/Arelle-Arbeiten, Entscheidungen, Sicherheitsregeln und noch offenen Schritte.  
**Zweck:** Dieses Dokument in das TraWalp-Projekt der ChatGPT Desktop App übernehmen und als Arbeitskontext für ChatGPT Work und Codex verwenden.

> **Wichtig:** Der hier dokumentierte Zustand ist der letzte **im Chat belegte** Stand, nicht automatisch ein Live-Audit der beiden Windows-Verzeichnisse. Vor jeder schreibenden Aktion den lokalen Ist-Zustand erneut prüfen. Insbesondere wurden die zuletzt empfohlenen `--check-only`-, Aktivierungs- und anschließenden Verifikationsschritte **noch nicht bestätigt**.

## 1. Projekt- und Ordnerkontext

| Gegenstand | Pfad / Identität | Behandlung |
|---|---|---|
| Python-/Git-Repository | `G:\GitHub\TraWalp` | Quellcode, Runbooks, Codex-Änderungen; Branch und Arbeitsbaum vor jeder Aufgabe prüfen |
| Research-Daten und Artefakte | `G:\TraWalpResearch` | Standardmäßig nur lesend; neue Ergebnisse in separate versionierte Verzeichnisse |
| SEC-Import-Artefakte | `G:\TraWalpResearch\import-artifacts` | Verifizierte Quellen, Manifeste, SQLite-Checkpoints und Research-Berichte |
| Originaler SEC-Batch | `5a2a98e7acd853edabe8493a7c073a3875f9b6cfeddcb963633e2bd8550202e0` | Bereits abgeschlossenes Acquisition-Manifest; **unveränderlich** |
| Research-Policy | `26e127545c3db8ed570b7519d744098ba3d910d2c8c23562894fd96cdb1ad7d6` | Vor Wiederaufnahme gegen lokalen Code prüfen |

**Desktop-Zugriff testen:** „Dem Projekt hinzugefügt“ kann hochgeladene/statische Dateiversionen oder echten Zugriff auf den lokalen Rechner bedeuten. ChatGPT/Codex soll zuerst nachweisen, welche Pfade tatsächlich **live** gelesen werden können. Ein ChatGPT-Projekt-Upload ersetzt keinen automatisch aktualisierten Dateisystem-Mount. Keine Secrets aus `.env`, Credentials oder API-Konfigurationen auslesen oder ausgeben.

## 2. Ziele und unveränderliche Grundsätze

1. Aufbau einer historischen SEC-Fundamentaldatenbasis ab 2010 mit Originalfilings, reproduzierbarer DTS-/Arelle-Extraktion und konservativer Accounting-Klassifikation.
2. Jeder Research-Fact bleibt an Original-Receipt, Filing-Identität, Datums-/Acceptance-Semantik, Taxonomie, Arelle-Version, Shard und Policy-Fingerprint gebunden.
3. **Research ≠ Canonical ≠ PIT-/Security-/Marktqualifikation ≠ Trading-Freigabe.** Alle diese Gates bleiben separat geschlossen, solange ihre jeweiligen Nachweise fehlen.
4. Bereits veröffentlichte Acquisition-/Taxonomie-Manifeste bleiben immutable. Keine stillen Downloads, keine neue Kohorte nebenbei, kein Überschreiben bereits erfolgreicher Shards.
5. Fehlende XBRL-Evidenz darf **nicht** als erfolgreicher Datenwert behandelt oder durch erfundene Daten ersetzt werden.
6. Keine gleichzeitigen Schreibzugriffe auf den produktiven Processing-Store; vorhandene Locks respektieren, nicht manuell löschen.
7. Codeänderungen an `f01_task1001_pipeline.py` können den **Accounting-Policy-Fingerprint** ändern; vor jeder Integration Reprocessing-Impact prüfen.

## 3. Belegter Fortschritt bis zur Übergabe

### 3.1 SEC-Acquisition (Task 9.9 / 10.0.2 / 10.0.2.1)

- Erste Kohorte: **40 CIKs**, ursprünglich **2.628** Filing-Ziele; zusätzlich **105** Metadaten-/Amendment-Review-Jobs, somit **2.733** Processing-Jobs.
- Im versiegelten Acquisition-Batch: **2.479** verifizierte Originalsets, **138** nicht verfügbare Originale und **11** lokale Reviews. Hinzu kommen 105 Metadaten-Reviews; die ausgewiesenen **254 Acquisition-Review-Cases** entsprechen 138 + 11 + 105.
- Acquisition-Status: `ACQUISITION_COMPLETE_WITH_GAPS`. Original-Manifest bereits veröffentlicht, **keine In-place-Recovery** auf dem publizierten Batch. Die zuvor implementierte gezielte HTTP-5xx-Recovery war für *offene* Batches vorgesehen, nicht für das versiegelte Original.
- Ursprüngliche 404-/5xx-/lokale Beschaffungslücken müssen später in einer **separaten versionierten Acquisition-/Research-Lineage** behandelt werden; keine stille Veränderung des historischen Manifests.

### 3.2 Reguläre Arelle-/Accounting-Verarbeitung (Task 10.0.1 / 10.0.2)

**Letzter vollständig aufgeschlüsselter Orchestrator-Output:**

| Kennzahl | Bestätigter Wert |
|---|---:|
| `extracted` / `accounting_checked` | 713 |
| `accounting_review_filings` | 713 |
| `blocked_extractions` | 83 |
| `evidence_review_filings` | 4 |
| `pending` | 1.933 |
| `verified_originals` | 2.479 |
| `acquisition_review_cases` | 254 |
| `research_publication` | `null` |
| Status | `PARTIAL_RESUMABLE` / `PROCESSING_IN_PROGRESS` |
| Worker-Exitcode | 3 (hier erwarteter Partial-/Resume-Pfad) |

Die Summe 713 + 83 + 4 + 1.933 = **2.733** bildet den gesamten damaligen Processing-Scope.

**Danach vom Nutzer bereits ausgeführt:**

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99_process.py `
  --batch 5a2a98e7acd853edabe8493a7c073a3875f9b6cfeddcb963633e2bd8550202e0 `
  --max-filings 25 `
  --max-runtime-minutes 120
```

Antwort: `status=PARTIAL_BLOCKED`, `reason=RESUME_PENDING_FILING_CHECKPOINTS`, `updated=25`, `reused=786`, `checkpoint_sha256=e9dbe5ba250192bfa95979f85fb90405cc5de830b1d7e4fd7f6f6a3ef6ae180b`.

**Nicht aus diesem Output ableiten:** Die 14 DTS-Recovery-Shards seien aktiviert oder alle fachlich qualifiziert. `reused=786` ist kein Aktivierungsbeweis. Die aktuelle Zahl `pending`/`blocked_extractions` **nach** diesem Lauf ist noch auszulesen; nicht blind 1.933 − 25 als endgültigen Stand verwenden.

### 3.3 DTS-Ursachenanalyse (Task 10.0.2.2)

Alle **56 damaligen** DTS-Blocker wurden gegen Originalreceipts, SEC-Indizes, XBRL-Einstiegspunkte und Closure-Hashes offline analysiert. **17 eindeutige fehlende Original-URIs**:

| Ursache | Filings | Befund |
|---|---:|---|
| Kein gebundener XBRL-Einstiegspunkt | 33 | Weder separate XBRL-Anhänge im SEC-Index noch Inline-XBRL im Haupt-HTML; aus diesen Originalen nicht extrahierbar |
| US-GAAP 2009 | 13 | Mit versiegeltem Task-9.7.1-Taxonomie-Cache vollständig auflösbar |
| FASB 2022 Q3 | 1 | Mit versiegeltem Cache vollständig auflösbar |
| IFRS 2017–2025 | 9 | Exakte historische IFRS-Originaltaxonomien und separate URI-/Resolver-Evidenz erforderlich |

Diagnoseartefakte:  
`G:\TraWalpResearch\import-artifacts\f01-task10022-dts-recovery-plan-v1\662d7731c9a67fcef04c2792\`  
Wichtig: `filing_diagnosis.json`, `taxonomy_recovery_plan.json`, `missing_taxonomy_uris.csv`, `manifest.json`.

### 3.4 Erfolgreiche isolierte DTS-Reparatur (Task 10.0.2.3)

- **14/14** lokal reparierbare Filings mit **Arelle 2.47.5** vollständig offline extrahiert; **10.894 Rohbeobachtungen**.
- Pilot US-GAAP 2009: `0000001750/0001104659-10-049632` (251 Beobachtungen). Die tatsächlich nachgeladene `xbrldi-2006.xsd` wurde mit Original-URI, Namespace und Arelle-Wheel-Hash gebunden.
- Pilot FASB 2022 Q3: `0000003570/0000003570-23-000042` (2.016 Beobachtungen).
- Technische Hauptursache: Task-10.0.1-Resolver suchte in `f01-task971-recovery-v1\taxonomy`, die versiegelten Bindungen lagen aber unter `f01-task971-recovery-v1\239f492fa819eb3b\taxonomy`.
- Separate, verifizierte Taxonomie-Lineage und Recovery-Shards erstellt; identischer Wiederaufruf hat die Veröffentlichung wiederverwendet.
- Schreibgeschützter Übergabecheck bestätigte **14 Cache-Einträge bereit**; die **aktive Übergabe wurde ausdrücklich noch nicht durchgeführt**.
- Policy-Fingerprint unverändert; gemeldeter Impact: **0 von 3.628** fachlich abgeschlossenen Checkpoints invalidiert (gemäß Task-10.0.2.3-Policy-Bericht).
- Keine Netzwerkanfragen, keine Freigaben. Laut Codex-Abschluss bestanden **19 fokussierte Offline-Tests**, Ruff und `git diff --check`; die beiden Piloten wurden vor der Verarbeitung der übrigen zwölf Filings geprüft.

**Verifizierte Recovery-Publikation:**

`G:\TraWalpResearch\f01-dts23\f25d5817aee5067fc2bb8538\manifest.json`

**Manifest-SHA-256 (laut Runbook):**

`00d95549d914d1ae4313cf7be6ef967b3e8754648bf3b4d036905e931ff97a11`

**Runbook:** `G:\GitHub\TraWalp\docs\f01_task10023_historical_dts_reintegration.md`.

**Offen:** **Handoff in die aktive Extraction-Cache-Datenbank** und anschließende Accounting-Requalifikation der 14 Filings. Technische Rohbeobachtungen sind keine automatisch zugelassenen Fundamental-Facts.

### 3.5 Zusätzliche DTS-Blocker

Zwischen den vorherigen Arelle-Outputs stieg die Blockerzahl von **56 auf 83**: **27 zusätzliche Fälle**. Die Diagnose von Task 10.0.2.2 galt ausdrücklich für die ursprünglichen 56. Die 27 neu entdeckten Fälle sind **noch nicht systematisch klassifiziert**; nicht unterstellen, dass sie dieselbe Ursache haben.

## 4. Priorisierte Roadmap

### P0 — Desktop- und Livezustand verifizieren (sofort, nur lesen)

- Tatsächlichen Zugriff auf beide lokalen Ordner nachweisen, nicht nur auf Projekt-Uploads.
- Lokalen Branch, Commit und Working Tree prüfen, inklusive uncommitteter Änderungen. Repository-Version muss zu den Recovery-Skripten passen.
- Existenz/Hash der Task-10.0.2.3-Publikation und des Runbooks prüfen.
- Laufende Python-/Arelle-Worker und Lockzustand prüfen. Kein Lock-Löschen.
- Letzten tatsächlichen Accounting-Checkpoint ermitteln. Die Zahlen von Abschnitt 3 sind nur der letzte bestätigte Chat-Stand.
- Ergebnis als **schreibgeschütztes Statusprotokoll** erstellen.

**Abnahme:** Beide Pfade verifiziert; keine aktiven Schreiber; aktueller Git- und Research-Stand dokumentiert.

### P1 — 14 Recovery-Shards kontrolliert aktivieren und fachlich nachverarbeiten (höchste Priorität)

1. Ausschließlich lesende Übergabeprüfung **jetzt ausführen** (in diesem Chat noch nicht nachgewiesen).
2. Nur wenn `EXTRACTION_CACHE_HANDOFF_READY` mit 14 berechtigten/wiederverwendbaren Fällen und unveränderter Policy geliefert wird: separate explizite Entscheidung zur Aktivierung.
3. Aktivierung mit dokumentierter CLI ausführen und `EXTRACTION_CACHE_ACTIVATED` sowie die exakten Filing-IDs protokollieren.
4. Accounting-Resume im **Offline-Batch-Runner** starten, zunächst max. 25 Filings.
5. Per-Filing-Bericht nachziehen: Welche 14 ehemaligen DTS-Blocker sind jetzt `RESEARCH_QUALIFIED` oder `RESEARCH_COMPLETE_WITH_GAPS`, welche sind noch blockiert, welche Facts erfüllen welche Regeln? Keine pauschale PIT-/Trading-Freigabe.

**Abnahme:** Geprüfte Übergabe, unveränderter Policy-Fingerprint, 14 einzeln nachvollziehbare Resultate, kein neuer Download.

### P2 — Die 27 neu hinzugekommenen DTS-Blocker diagnostizieren

- Neue read-only Diagnose auf einen **neu gepinnten** Checkpoint- und Ingestion-Stand anwenden; alte Publikation der 56 unverändert lassen.
- Ursachenklassen: kein XBRL-Einstiegspunkt, fehlende historische Taxonomie, Resolver-/Cache-Lücke, Runtime-/Arelle-Fehler, fehlende Originale, unklare Evidenz.
- Wiederverwendbare reparierte URI-Familien und Taxonomien identifizieren, ohne unzulässige Annahmen.
- Offline-fähige Einzelfälle als neue, versionierte Recovery-Menge vorbereiten.

**Abnahme:** Alle neu blockierten Fälle mit Original- und Closure-Belegen, eindeutiger Recovery-Readiness.

### P3 — Statusvertrag für nicht strukturierte Originalfilings

- Für die 33 belegten HTML-/Nicht-XBRL-Fälle den **vorgeschlagenen**, noch nicht implementierten Status `NO_STRUCTURED_XBRL_IN_BOUND_ORIGINALS` fachlich und technisch evaluieren.
- Im `batch_state`, `publication_scope`, Resume und den Reports als eigenständige **Datenlücke** führen.
- Nicht durch `--review-dts` freigeben: Dieser Pfad setzt nachgewiesene, nichtleere URI-Lücken voraus.
- Status durch Originalreceipt, SEC-Index, Dokumentinventar und Nachweisversion binden; bei neuer Evidenz revidierbar.
- Keine synthetischen Facts, keine automatische Research-/Canonical-/Trading-Freigabe.

**Abnahme:** Expliziter, revisionsfähiger Endstatus ohne Falschqualifikation und ohne endlose DTS-Retry-Schleife.

### P4 — Historische IFRS-Taxonomien gezielt beschaffen

- Separater, **vor Netzwerkzugriff explizit freizugebender** Auftrag für neun IFRS-Filings (2017–2025).
- Pro Version offizielle Quelle, vollständige exakte Paketversion, Retrieval-Receipt, Archiv- und Member-SHA-256, Katalog/Original-URI, Namespace und vollständige transitive Closure belegen.
- `xbrl.ifrs.org` und URI-Resolver-Erweiterung gesondert offline testen; keine Substitution durch moderne IFRS-Taxonomien.
- Danach selektive Offline-Arelle-Extraktion und Accounting-Qualifikation.

**Abnahme:** Auditierbare Quellen- und Recovery-Evidenz; keine unsicheren Taxonomie-Fallbacks.

### P5 — Restliche SEC-Processing-Queue beenden

- Nach P1 und geeigneten Reparaturen in begrenzten, ausschließlich offline ausführbaren Batches fortsetzen.
- Nicht blind `--execute --next-batch` wiederholen: **Wenn keine offene Queue mehr besteht, kann dieser Aufruf eine neue Unternehmenskohorte anlegen.**
- Ausschließlich den festen Batch in `run_f01_task99_process.py` nutzen und zwischendurch `--dry-run --next-batch` zur **lesenden** Zustandskontrolle.
- Verbleibende Original-/Metadaten- und Review-Gaps konsequent getrennt ausweisen.
- Research-Snapshot erst nach Abschluss gemäß unveränderten Publikationsverträgen erstellen bzw. berechtigte Lücken vertraglich behandeln.

**Abnahme:** `pending=0` für diesen Batch; Blocker/Reviews transparent; Research-Publikation verifiziert oder präziser Grund für Blockade dokumentiert.

### P6 — Fundamentaldaten-Qualität und wissenschaftliche Nutzbarkeit

- `accounting_review_filings` und einzelne Beobachtungs-Statuses differenzieren: Ein Filing kann extrahiert sein und zugleich unqualifizierte Einzelbeobachtungen enthalten.
- 20 Champion-F-Eingänge sowie Metrics/Periods/Units/Dimensions/Acceptance, Amendments und Versionierung je Issuer/Jahr prüfen.
- `new_qualified_research_facts=null` bedeutet bisher **keine veröffentlichte Zählung**, nicht automatisch null extrahierte Fakten.
- Coverage-, Missingness- und Bias-Auswertung (Zeit, Issuer, Taxonomiefamilie, Quelle); Qualität vor Quantität.
- Punkt-in-Zeit-Semantik streng halten: SEC-Acceptance, nächstzulässige Handelssession, Originalversion, Security-Identität.

**Abnahme:** Reproduzierbarer Research-Snapshot mit Kennzahlen, Lücken und sauberer PIT-Provenienz; keine stillen Datenregeln.

### P7 — Markt-/Security-Evidenz für reale Strategieauswertung (spätere Abhängigkeit)

- Task 10.0.3/10.0.4/10.0.5: Historische Securities/Share-Klassen, Corporate Actions, Shares Outstanding, passende Marktkurse/SIP-Originalsessions, Kosten und historische Universe-Scope unabhängig qualifizieren.
- Erst dann zulässige PIT-Backtests und Champion-F-Vergleiche mit ausreichendem Zeitraum, OOS-Fenstern und bekannten Lücken.
- Keine operative Champion-, Broker- oder Trading-Freigabe aus der SEC-/Arelle-Recovery ableiten.

**Abnahme:** Unabhängige, nachgewiesene Fundamental-, Markt- und Security-Joins für den jeweiligen Research-Scope.

### P8 — Automatisierung erst nach stabilen Verträgen

- Später begrenzte Processing-Runs mit Checkpoint-/Lock-/Disk-Space-Prüfung, nachvollziehbaren Stopbedingungen und auditierbaren Statusmeldungen.
- Niemals eine unbegrenzte `--next-batch`-Schleife, die unbeabsichtigt neue Kohorten startet.
- Dauerhaftes Monitoring und neue SEC-Acquisition als separate ausdrücklich autorisierte Workflows.
- ChatGPT Desktop/Codex bevorzugt für direkte, quellengestützte Diagnosen und Codeaufgaben; Work für Dateivergleiche und Abschlussberichte; Quellcodeänderungen isoliert, Research-Daten standardmäßig lesend.

## 5. Exakte nächste Befehle (Windows PowerShell)

**Alle Befehle ab `G:\GitHub\TraWalp`; nur die eigentlichen Befehle kopieren, nicht `(.venv) PS ...>` oder `>>`.**

### 5.1 Vorprüfung ohne Schreibzugriff

```powershell
git status --short --branch
git rev-parse HEAD
Test-Path 'G:\TraWalpResearch\f01-dts23\f25d5817aee5067fc2bb8538\manifest.json'
Get-CimInstance Win32_Process |
  Where-Object { $_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -match 'run_f01_task99|run_f01_task10023' } |
  Select-Object ProcessId, CreationDate, CommandLine
```

**Nur wenn kein Worker aktiv ist:** Folgenden Check ausführen. Er prüft selbst zusätzlich die erforderlichen Locks und SHA-Bindungen.

### 5.2 P1 — bislang **nicht nachgewiesener** `--check-only`-Aufruf

```powershell
$recovery = 'G:\TraWalpResearch\f01-dts23\f25d5817aee5067fc2bb8538\manifest.json'
$recoverySha = '00d95549d914d1ae4313cf7be6ef967b3e8754648bf3b4d036905e931ff97a11'

.\.venv\Scripts\python.exe -B scripts/run_f01_task10023_activate.py `
  --check-only `
  --activate-manifest $recovery `
  --manifest-sha256 $recoverySha
```

**Weiter nur bei:** `status=EXTRACTION_CACHE_HANDOFF_READY`, passender Batch/Policy, insgesamt 14 `eligible_extraction_cache_ids` plus `reused_extraction_cache_ids` und keinen Blockern. Bei jeder Abweichung **stoppen**, keine Hashes/DB-Einträge manuell korrigieren.

### 5.3 P1 — danach gesondert bestätigte Aktivierung (schreibend)

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task10023_activate.py `
  --activate-manifest $recovery `
  --manifest-sha256 $recoverySha
```

**Erwartet:** `EXTRACTION_CACHE_ACTIVATED`; Output/IDs protokollieren. Dieser Schritt **ändert den Extraction-Cache** und wurde im Chat bisher **nicht als ausgeführt bestätigt**.

### 5.4 P1 — Accounting-Resume des fest gepinnten Batches (schreibend, aber offline)

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99_process.py `
  --batch 5a2a98e7acd853edabe8493a7c073a3875f9b6cfeddcb963633e2bd8550202e0 `
  --max-filings 25 `
  --max-runtime-minutes 120
```

**Erwartet:** Bei offener Queue `PARTIAL_BLOCKED` / `RESUME_PENDING_FILING_CHECKPOINTS` — kein Crash. Nicht aus `reused` auf die fachliche Zulassung der 14 Reparaturen schließen; exakten Status je Filing aus den geprüften Checkpoints/Reports lesen.

### 5.5 Lesender Gesamtstatus / Schutz vor unbeabsichtigter neuer Kohorte

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --dry-run --next-batch
```

**Erwartet während der offenen Queue:** `action=RESUME_PROCESSING`, `new_download_allowed=false`. Das ist ein **Dry-Run**, keine Autorisierung, danach automatisch den normalen `--execute --next-batch` aufzurufen. Für die laufende Kohorte den **festen Offline-Batch-Runner** vorziehen.

## 6. Offene Entscheidungen und vorgeschlagene Codex-Folgeaufträge

| Vorgeschlagene Aufgabe (ID vor Vergabe im Repo prüfen) | Priorität | Erwartete Entscheidung |
|---|---|---|
| **DTS-24:** Aktivierung und Per-Filing-Audit der 14 Recovery-Shards | P1 | 14 gebundene Accounting-Outcomes; unveränderte Policy |
| **DTS-25:** Read-only Nachdiagnose der 27 neuen DTS-Blocker | P2 | Ursachen, Recovery-Readiness und neue separate Publikation |
| **DTS-26:** Terminaler Evidenzstatus für Filings ohne XBRL | P3 | Statusvertrag, korrekte Batch-/Publikationssemantik |
| **DTS-27:** Historische IFRS-Quellen-Recovery | P4 | Gesonderte Freigabe und genaue Quellensicherung |
| **SEC-28:** Rest-Processing, Acquisition-Gap-Census und Research-Publikation | P5 | Transparente finale Counts und Qualitätsgates |
| **FUND-29:** PIT-Fundamental-Coverage und 20-Input-Accounting-Audit | P6 | Research-Nutzbarkeit ohne Lookahead |
| **MARKET-30:** Historical Security/Market/PIT-Join | P7 | Erst danach aussagekräftige Strategie-Backtests |

Diese Bezeichnungen sind **Arbeitsnamen, keine bereits angelegten Repository-Tasks**.

## 7. Risiken / typische Fehlinterpretationen

- `PARTIAL_BLOCKED` des manuellen Arelle-Runners bei vorhandenen Pending-Jobs ist ein **Resume-Signal**; kein Beleg eines Absturzes.
- `reused=786` aus dem letzten 25er-Lauf **beweist nicht**, dass Task 10.0.2.3 aktiviert wurde.
- `EXTRACTION_CACHE_HANDOFF_READY` ≠ `EXTRACTION_CACHE_ACTIVATED` ≠ `RESEARCH_QUALIFIED` ≠ PIT-/Trading-Freigabe.
- 10.894 Rohbeobachtungen ≠ 10.894 zugelassene Accounting-Facts.
- Die 33 HTML-Filings sind **aus den gebundenen Originalen** nicht als XBRL extrahierbar; das ist kein pauschaler Beweis, dass grundsätzlich niemals strukturierte Evidenz existiert.
- Die 27 späteren DTS-Blocker haben **noch keine** nachgewiesene Ursachenverteilung.
- Unveränderte Code-Policy wurde bei Task 10.0.2.3 gemeldet, muss aber vor Aktivierung **erneut lokal** geprüft werden.
- `--execute --next-batch` kann nach Queue-Ende **neue Unternehmen** herunterladen. Verarbeitung und Acquisition trennen.
- SQLite-`-wal`/`-journal`/`-shm`-Dateien, Lockdateien und historische Hash-Receipts **niemals manuell löschen**, um eine Freigabe zu erzwingen.
- Downloads/Cache-Recovery, die neue externe Quellen brauchen, nur nach separater Netzwerkfreigabe.

## 8. Fundstellen / Source of Truth

- **10.0.2.3 Runbook:** `G:\GitHub\TraWalp\docs\f01_task10023_historical_dts_reintegration.md`
- **10.0.2.3 Recovery-Material:** `G:\TraWalpResearch\f01-dts23\f25d5817aee5067fc2bb8538\` (`manifest.json`, `extraction_results.json`, `policy_impact.json`)
- **10.0.2.2 Diagnose:** `G:\TraWalpResearch\import-artifacts\f01-task10022-dts-recovery-plan-v1\662d7731c9a67fcef04c2792\`
- **Task-9.9/10.0.2 Runbook:** `G:\GitHub\TraWalp\docs\f01_task99_sec_expansion.md`
- **Projektstatus:** `G:\GitHub\TraWalp\docs\trawalp_project_state.md`
- **Acquisition-Manifest:** `G:\TraWalpResearch\import-artifacts\f01-task99-sec-expansion-v1\batches\5a2a98e7acd853ed\manifest.json`
- **Task 10.0.1 Accounting-Worker:** `scripts/run_f01_task99_process.py`, `scripts/f01_task1001_pipeline.py`
- **Manuelle Recovery-Aktivierung:** `scripts/run_f01_task10023_activate.py`

Bei Abweichungen zwischen einem älteren Projektstatus, Chat-Nachrichten und aktuellen Hash-/Manifest-Prüfungen haben **verifizierte lokale Originale und aktuelle, revisionssichere Checkpoints** Vorrang. Abweichungen nicht verschweigen, sondern im Statusbericht auflösen.

---

## 9. Fertiger Startauftrag für ChatGPT Desktop / Codex

> Du arbeitest am Projekt TraWalp. Dieses Markdown ist der bisherige Handoff-Kontext aus dem SEC-/DTS-/Arelle-Chat; es ersetzt keine lokale Verifikation. Prüfe zuerst ausschließlich lesend `G:\GitHub\TraWalp` und `G:\TraWalpResearch`, den lokalen Git-Stand, die Task-10.0.2.3-Recovery-Publikation und den tatsächlichen Processing-Checkpoint. Unterscheide Projekt-Uploads von echten lokalen Dateien. Keine Secrets auslesen oder anzeigen; keine Netzwerkabrufe, keine neuen SEC-Unternehmenskohorten, keine Änderungen an versiegelten Manifesten, keine laufenden Worker stören.
>
> Meine unmittelbare Priorität ist **P1**: Prüfe anhand des Runbooks zuerst den bislang unbestätigten `run_f01_task10023_activate.py --check-only`-Handoff für die 14 lokal wiederhergestellten Arelle-Shards. Zeige mir exakt Status, eligible/reused IDs, Policy und mögliche Blocker. **Aktiviere noch nichts und führe keinen Accounting-Resume aus**, bevor ich diesen Check beurteilt und den schreibenden Schritt ausdrücklich freigegeben habe. Falls die lokale Codeversion vom Runbook abweicht, melde den Unterschied. Anschließend arbeiten wir die P2–P8-Roadmap in der dokumentierten Reihenfolge ab.
