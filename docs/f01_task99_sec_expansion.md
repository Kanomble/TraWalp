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

## Temporäre SEC-Fehler im bestehenden Batch bearbeiten

Zuerst den laufenden Task-9.9-/10.0.2-Prozess beenden lassen. Beide
Aufrufe verwenden die vorhandenen Locks und melden einen Lock-Konflikt
bei einem aktiven Lauf. `latest` bindet den neuesten vorhandenen Batch.
Für wiederholte Aufrufe dessen vollständige Plan-SHA oder 16-stellige
Batch-ID aus der Ausgabe verwenden.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --diagnose-404 latest
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --recover-transient '<PLAN_SHA_ODER_16_STELLIGE_BATCH_ID>'
```

`--diagnose-404` liefert JSON auf stdout. Der Aufruf liest die
vorhandenen Fehlerbelege und benennt Index, Filing-Dokument, XBRL-Schema
oder Linkbase. Fehlt eine eindeutig gebundene Ressource, meldet er
`UNKNOWN_RESOURCE`. Er ändert weder Register noch Original-Cache.

`--recover-transient` bearbeitet ausschließlich bereits zurückgestellte
HTTP-500/502/503/504-Filings im ausgewählten unveröffentlichten Batch.
Pro Filing und Aufruf ist höchstens ein Recovery-Versuch vorgesehen,
über alle Prozessstarts hinweg insgesamt zwei. Ein reservierter
Versuch zählt auch bei Unterbrechung. Zwischen zwei Recovery-Versuchen
desselben Filings liegen mindestens 60 Sekunden. Der bestehende Client
steuert die HTTP-Wiederholungen, `Retry-After` und die gemeinsame Rate.
Nach drei aufeinanderfolgenden Serverfehlern endet der aktuelle Lauf.
HTTP 401, 403 und 429 stoppen die Recovery. Vor einem Folgelauf muss
der bestehende Zugangs- oder Rate-Limit-Blocker geklärt sein.

`attempt_history` enthält den ursprünglichen Fehlerbeleg, jeden
Recovery-Versuch samt UTC-Zeit und Ergebnis sowie die protokollierten
HTTP-Codes einschließlich der internen Client-Wiederholungen. Die
Historie wird im Company Registry atomar gesichert. Vollständige
Originale werden übersprungen. Vorhandene Teilbestände werden über ihre
Receipts geprüft. Beschädigte Bestände gehen in den lokalen Review.
HTTP 404/410, lokale Review-Fälle und erschöpfte Budgets bleiben offen.

Der gemeldete Ausgangsstand des ersten Batches umfasst 30 temporäre
Serverfehler, davon 17 HTTP 502 und 13 HTTP 504. Daneben sind 137 HTTP
404, 11 lokale Review-Fälle und 312 regulär ausstehende Filings
dokumentiert. Die 30 temporären Fälle sind der Recovery-Scope dieses
Ausgangsstands. Maßgeblich für den Aufruf ist der unter Lock gelesene
aktuelle Registerstand.

Nach der Recovery kann `--execute --next-batch` denselben offenen Batch
mit der regulären Warteschlange abschließen und den bestehenden
Offline-Arelle-Worker starten. Den Recovery-Aufruf bei wartenden
temporären Filings nach dem Backoff wiederholen, bevor der Batch
veröffentlicht wird. Veröffentlichte Manifeste und Filing-Ergebnisse
bleiben unveränderlich.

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
