# Task 9.9 · SEC-Kohorten und Offline-Verarbeitung

Der Research-Runner plant bis zu 40 neue CIKs aus dem gebundenen
Submissions-Archiv. Das Register hält den Download-Plan fest. Seit Task
10.0.2 startet der Ausführungsbefehl nach vollständiger Beschaffung
automatisch den vorhandenen Offline-Worker von Task 10.0.1.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --dry-run --next-batch
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --execute --next-batch
```

`--execute --next-batch` prüft zuerst alle bereits beschafften Batches in der
Reihenfolge des Registers. Der älteste Batch mit offenem Processing hat Vorrang.
Wenn diese Warteschlange leer ist, wird der offene Download fortgesetzt oder
eine Kohorte geplant. Die Originalbeschaffung verwendet den bestehenden SEC-Client
und den gemeinsamen persistenten Rate-Limiter. Der abgeschlossene Batch wird mit
seiner vollständigen ID und dem SHA-256 des Download-Manifests an den Offline-Worker
übergeben. `--execute` ohne `--next-batch` bleibt der reine Beschaffungsaufruf.

Der Offline-Worker verarbeitet standardmäßig bis zu 25 neue Filing-Checkpoints
in bis zu 120 Minuten. Er verwendet bereits verifizierte Originale und Shards.
Die Ausgabe nennt den Resume-Batch. Ein Aufruf verarbeitet höchstens einen Batch.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --execute --next-batch --processing-max-filings 25 --processing-max-runtime-minutes 120
```

`PARTIAL_RESUMABLE` weist einen unterbrochenen Download oder ein ausgeschöpftes
Processing-Limit aus. Ein identischer Aufruf setzt am vorliegenden Checkpoint fort.
`BLOCKED` nennt die Ursache, etwa fehlende DTS-Evidenz, fehlende Arelle-Runtime,
zu wenig Speicher oder einen Worker-Fehler. Bei einem Fehler bleiben Download-
und bisherige Filing-Checkpoints verfügbar. Der Dry-Run zeigt Download-Batch,
offene Processing-Batches, ausstehende Filings und die Freigabe zur Planung einer
neuen Kohorte.

Ein dauerhaft offener, konkret identifizierter DTS-Fall kann ausdrücklich als
Review-Lücke dokumentiert werden. Der Worker bindet die Entscheidung an
Filing, Begründung und vorhandenen DTS-Checkpoint. Runtime-, Speicher- und
allgemeine Worker-Fehler bleiben blockiert.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --execute --next-batch --review-dts '<CIK/ACCESSION>' --review-reason '<Belegte Ursache der dauerhaften DTS-Lücke>'
```

## Abgeschlossene Batches fachlich verarbeiten

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99_process.py --batch latest --max-filings 25 --max-runtime-minutes 120
.\.venv\Scripts\python.exe -B scripts/run_f01_task99_process.py --batch '<PLAN_SHA_ODER_16_STELLIGE_BATCH_ID>' --max-filings 25
```

`latest` verwendet den höchsten abgeschlossenen Batch im schreibgeschützt
gelesenen Company Registry. Für einen festen Resume denselben Batch-Kurzhash
oder Plan-SHA aus der ersten Ausgabe verwenden. Der Prozess verifiziert
Batch-Manifest und Originalreceipts. Bereits gebundene Arelle-Shards werden
wiederverwendet. Für Originale ohne Shard verwendet er den bestehenden
Resolver und Arelle-Worker mit den lokal gebundenen Taxonomiepaketen.
`DTS_BLOCKED` nennt den fehlenden lokalen Nachweis. Die Verarbeitung prüft
den Blocker erneut, wenn sich die Taxonomie- oder Runtime-Bindung ändert.

Der Verarbeitungsstand liegt im Task-10.0.1-Verzeichnis. Beim Resume
werden Original-, Extraktions- und Qualifikationsfingerprints geprüft.
`PARTIAL_BLOCKED` mit `RESUME_PENDING_FILING_CHECKPOINTS` signalisiert
offene Arbeitseinheiten im manuellen Runner. Ein Wiederaufruf überspringt
unveränderte abgeschlossene Filings. Der manuelle Runner prüft sein Zeitbudget
vor jedem neuen Filing. Die automatische Ausführung begrenzt zusätzlich die
Laufzeit des gesamten Offline-Workers. Bei einem Abbruch bleiben abgeschlossene
SQLite-Transaktionen für den Resume erhalten.

Research-Snapshots erscheinen unter
`G:\TraWalpResearch\import-artifacts\f01-task1001-fundamental-expansion-v1`.
Das gemeinsame `ingestion_manifest.json` liegt je Batch und Berichtsstand
unter `f01-task99-sec-expansion-v1\ingestion`. Es bindet Original-Manifest,
Filing-Checkpoints und gegebenenfalls den Research-Snapshot. Die zugehörigen
Berichte weisen Download, Extraktion, Accounting und Review separat aus.
Ein Teilstand trägt `NOT_PUBLISHED` in der Publikationsbindung. Research-,
Security-, Markt- und Trading-Freigaben folgen ihren bestehenden Verträgen.
Ein Nachtlauf wird separat aktiviert.

[Historische Erweiterung und Task-10.0-Integration](f01_task100_sec_rebaseline.md)
