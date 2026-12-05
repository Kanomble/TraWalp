# Task 10.0 · Champion F SEC Research Baseline

Der Offline-Preflight bindet Task 9.8, Task 9.8.1 und den PIT-Vertrag aus
Task 9.8.3. Er prüft beide Qualitätsmodi und veröffentlicht Datenabdeckung
und Ausführungsbereitschaft. Ein nicht gestarteter Backtest ist in der
Ausgabe als `NOT_EXECUTED` ausgewiesen.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task100.py
```

Der explizite Backtest-Aufruf verwendet standardmäßig `strict` und den
historischen Zeitraum bis einschließlich 12.08.2026. Der Preflight muss
für die gewählte Kombination ein auswertbares Fenster liefern.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task100.py --run --quality strict --market-manifest 'G:\Research\qualified-scope\manifest.json'
.\.venv\Scripts\python.exe -B scripts/run_f01_task100.py --run --quality expanded-research --period holdout --market-manifest 'G:\Research\qualified-scope\manifest.json'
```

Der Auswertungszeitraum ist je Modus und Periode das längste zusammenhängende
Fenster mit demselben qualifizierten Security-Universum, vollständigen Daily-Bars
und mindestens einer Firma mit berechenbaren Pflichtinputs pro Session.
Ein früherer Start bricht Gleichstand. Ein bestandener Score- oder Entry-Grenzwert
ist dafür unerheblich. Die 320-Bar-Historie umfasst die aktuelle Bar. Ein
unterbrochener Vorlauf wird von der nächsten belegten Session aus neu gezählt.
Benchmark SPY erscheint nur bei demselben Session-Zeitraum mit vollständiger
qualifizierter Evidenz. Der Holdout beginnt nach dem 12.08.2026.

## Gebundener Markt- und Security-Eingang

Ein vorhandener unabhängig geprüfter Snapshot kann als lokales Markt-Bundle
angegeben werden. Das Bundle behält die Quellenbindung und enthält drei Dateien.

| Datei | Vertrag |
|---|---|
| `manifest.json` | `contract` ist `F01_CHAMPION_SEC_DAILY_MARKET_REVIEW_V1`. `purpose` ist `RESEARCH_ONLY`. `provider`, `feed`, `adjustment` und `timeframe` sind `alpaca`, `sip`, `all` und `1d`. `requested_start` und `requested_end` binden den angefragten Zeitraum. `independent_review_reference` benennt den Prüfbeleg. `files` enthält die SHA-256-Werte von `universe.json` und `daily_bars.csv`. Die Flags `canonical_import_authorized`, `pit_trading_authorized`, `strategy_or_trading_authorized` und `historical_universe_survivorship_verified` stehen auf `false`. |
| `universe.json` | Liste mit `company` nach `CompanyIdentity` und `epoch` nach `SymbolIdentityEpoch.record()`. `security_type` ist `COMMON_STOCK` oder für SPY `ETF_BENCHMARK`. `listing_status` ist `VERIFIED_LISTING_AND_EXIT_BOUNDS`. `actions_status` ist `VERIFIED_PRICE_EPS_SHARES_AND_EVENT_COVERAGE`. `actions_reference` bindet den Nachweis für Listing-Wechsel, Delistings, Mergers, Splits, Dividenden und den gemeinsamen Adjustierungsmaßstab von Preisen, EPS und Shares. |
| `daily_bars.csv` | Spalten `symbol,session,security_id,source_reference,timestamp,open,high,low,close,volume`. `security_id` entspricht exakt der stabilen Identität der Security-Epoche. `timestamp` trägt die Zeitzone. Jede innerhalb des Scopes verwendete Bar hat eine Quellenreferenz, zuverlässige OHLC-Werte und positives Handelsvolumen. |

Ein punktueller Symbol-/CIK-Beleg, ein heute aktives Tickerlabel oder eine
technisch gültige OHLC-Bar reicht als historischer Security-Nachweis nicht aus.
Der geprüfte Scope braucht die gesamte verwendete Warm-up-, Handels- und
Ausführungsperiode. Die feste 50er-Kohorte belegt keine survivorship-freie
historische Grundgesamtheit. Ein Task-9.9-Filing allein erweitert sie nicht.

Task 10.0.3 inventarisiert abgeschlossene Marktbestände und prüft einen
begrenzten SPY-/Security-Pilot offline. Ein veröffentlichbares Markt-Bundle
setzt eigenständige Originalbelege, einen kompatiblen Preis-/EPS-/Shares-Maßstab
und eine separat gebundene unabhängige Review-Entscheidung voraus. Eine fehlende
Fundamentalbeobachtung bleibt eine Diagnose des gemeinsamen Preflights.
[Task-10.0.3-Runbook](f01_task1003_historical_market_security.md)

## SEC-Qualifikationsstufen

`strict` akzeptiert bestehende qualifizierte Task-9.8-Originale mit einem
belegten Veröffentlichungs- und Versionsintervall. `expanded-research` nimmt
zusätzliche Task-9.8.1-Regelwerte nur innerhalb derselben PIT-Grenzen auf.
Der Adapter hält unvereinbare Definitionsreihen und widersprüchliche
Versionen zurück. Die Originalbeobachtungen werden nach dem XNYS-Schluss
und der belegten Acceptance ausgewählt. Erst danach berechnen der vorhandene
Screener und die bestehende Engine TTM, Peers, Scores, T+1 und C1.

Die aktuelle Ausgabe liegt unter
`G:/TraWalpResearch/import-artifacts/f01-task100-champion-sec-rebaseline-v1`.
Ein erneuter Aufruf mit identischer Eingangsbindung prüft und verwendet die
vorhandenen Reports. Ein erfolgreicher Backtest trägt eine eigene Baseline-ID
und einen Verweis auf seinen Preflight. Candidate-, Position-, Execution- und
Equity-Dateien sind einzeln gehasht. Research-Qualität, Marktevidenz und
Ausführungsregeln bleiben Teil des veröffentlichten Scopes.

## Task 10.0.1 · Versionierte Erweiterung der SEC-Eingänge

Die Pipeline liest bestehende Arelle-Shards im gebundenen Original-Scope
und prüft alle 20 direkten Champion-F-Kennzahlen. Ein Teil-Audit verwendet
einen eigenen Checkpoint-Bestand. Ein vollständiger Build veröffentlicht
einen eigenen SQLite-Snapshot mit getrennten Sichten für bestehende
Accounting-Zulassungen, neue Research-Regeln und Review-Fälle.

```powershell
# Kleine Offline-Inventur einzelner Originale
.\.venv\Scripts\python.exe -B scripts/run_f01_task1001.py --audit --filing '0000789019/0000950170-23-014423' --filing '0000320187/0000320187-13-000092'
# Vollständige historische Erweiterung in fortsetzbaren Schritten
.\.venv\Scripts\python.exe -B scripts/run_f01_task1001.py --build --max-filings 25 --max-runtime-minutes 120
.\.venv\Scripts\python.exe -B scripts/run_f01_task1001.py --build --max-filings 25 --max-runtime-minutes 120
# Task-9.9-Batches beschaffen und automatisch offline verarbeiten
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --execute --next-batch
# Explizit den neuen SEC-Snapshot im bestehenden Preflight verwenden
.\.venv\Scripts\python.exe -B scripts/run_f01_task100.py --fundamentals-manifest 'G:\TraWalpResearch\import-artifacts\f01-task1001-fundamental-expansion-v1\<PUBLIKATIONS_ID>\manifest.json'
```

Der Build ohne `--max-filings` verarbeitet den gesamten gebundenen Scope.
Die Ausgabe nennt den Pfad des fertigen Manifests. Der Standard-Preflight
von Task 10.0 verwendet weiterhin seine bisherige Task-9.8-/9.8.1-Bindung.
Der explizite Manifest-Modus liest die neu versionierte Datenbank
schreibgeschützt. `strict` verwendet bestehende Accounting-Zulassungen.
`expanded-research` nimmt zusätzlich neue, zeitlich gebundene Regelwerte
auf. Audit-Ausgaben und unvollständige Checkpoints sind vom Adapter
ausgeschlossen. Nach einem Regelwechsel müssen die betroffenen Kohorten
erneut klassifiziert sein, bevor ein gemeinsamer Snapshot veröffentlicht
werden kann. Verifizierte Originale und Arelle-Shards bleiben verwendbar.

Für EPS und Shares gilt der bestehende Security- und
Kapitalmaßnahmennachweis bei Kombination mit Preisen. Shares benötigen
in der neuen Regel eine einzelne belegte Common-Stock-Klasse sowie
übereinstimmende, gleich datierte DEI- und Konzernbilanzwerte.
Komponentenpaare erfordern einen gebundenen geschlossenen Rechenbeleg.
Total OCF, konsolidierter Gewinn und PPE-Auszahlungen bleiben getrennte
wirtschaftliche Definitionen. Der bestehende Metrics-Code berechnet TTM,
FCF, EBITDA und ROIC. Die Coverage weist Finanzkomponenten sowie Preise
und Security-Nachweise als getrennte Voraussetzungen aus.

Seit Task 10.0.2 ruft die Task-9.9-CLI denselben Processing-Runner mit der
exakten Batch-ID in einem separaten Offline-Prozess auf. Der Worker schreibt
in denselben Task-10.0.1-Checkpoint-Bestand. Ein neuer Snapshot enthält den
abgeschlossenen Batch und die bereits vollständigen, gleich qualifizierten
Kohorten. Offene, unabhängige Kohorten bleiben im Checkpoint-Bestand. Die
Publikation prüft, dass der ausgesparte Scope keine gemeinsamen CIKs und
damit keine fehlende Versionshistorie für die enthaltenen Emittenten hat.
Fehlende DTS-Nachweise halten den Batch bis zur Auflösung oder bis zu einer
ausdrücklich dokumentierten Review-Entscheidung offen.

[Task-9.9-Batchverarbeitung](f01_task99_sec_expansion.md)
