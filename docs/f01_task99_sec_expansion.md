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

## Historische DTS-Blocker des ersten Batches untersuchen

Task 10.0.2.2 bindet den veröffentlichten Stand des ersten Batches
`5a2a98e7acd853ed`. Der Diagnose-Runner liest dessen Acquisition- und
Ingestion-Berichte, die Originalreceipts und die passenden unveränderlichen
Closure-Dateien. Er öffnet keine Arbeitsdatenbank, startet keinen
Arelle-Worker und führt keine Netzwerkabrufe durch.

```powershell
$root = 'G:\TraWalpResearch\import-artifacts'
$ingestion = "$root\f01-task99-sec-expansion-v1\ingestion\5a2a98e7acd853ed\bcf586baa3a7d7baa271f3aa\ingestion_manifest.json"
$recovery = "$root\f01-task971-recovery-v1\239f492fa819eb3b\manifest.json"
.\.venv\Scripts\python.exe -B scripts/run_f01_task10022.py `
  --ingestion-manifest $ingestion --ingestion-sha256 6c7c91bb0cfac4b6a612fae21303545344fafefab291dcceabd4a083f555c590 `
  --recovery-manifest $recovery --recovery-sha256 7333336577cb4c9ae1ee2d7e8a00ee892d113185a5215f8d1d7c10f9621603cc
```

Die Ausgabe liegt unter
`G:\TraWalpResearch\import-artifacts\f01-task10022-dts-recovery-plan-v1`.
`filing_diagnosis.json` bindet je Filing den Originalreceipt, den SEC-Index,
die Dokumenttypen, `schemaRef`, Resolver-Seeds und die alte Closure.
`missing_taxonomy_uris.csv` aggregiert die 17 fehlenden Original-URIs.
`taxonomy_recovery_plan.json` enthält die lokalen Release- und
Member-Bindungen sowie die neun exakten IFRS-Quellenanforderungen.
[Manifest der geprüften Publikation](</G:/TraWalpResearch/import-artifacts/f01-task10022-dts-recovery-plan-v1/662d7731c9a67fcef04c2792/manifest.json>)

| Gruppe | Filings | Weiterer Weg |
|---|---:|---|
| Kein XBRL-Einstiegspunkt im gebundenen Originalset | 33 | SEC-Index und Haupt-HTML liefern weder separate XBRL-Anhänge noch Inline-XBRL. Nur bei neuer strukturierter Originalevidenz erneut prüfen. |
| US-GAAP 2009 | 13 | Sieben exakte URIs und ihre Abhängigkeiten aus dem publizierten Task-9.7.1-Cache wiederverwenden. |
| IFRS 2017–2025 | 9 | Jeweils die exakt datierte Originalveröffentlichung der IFRS Foundation und deren Katalogzuordnung belegen. `xbrl.ifrs.org` braucht eine separat getestete Resolver-Erweiterung. |
| FASB 2022 Q3 | 1 | Originale US-GAAP-Ergänzung und geprüfte SRT-Evidenz aus Task 9.7.1 wiederverwenden. |

Der reguläre Task-10.0.1-Resolver sucht unter
`f01-task971-recovery-v1\taxonomy`. Die belegten Release-Bindungen liegen
in der abgeschlossenen Publikation
`f01-task971-recovery-v1\239f492fa819eb3b\taxonomy`.
Bei einer späteren Reparatur die Originalarchive und ihre URI-/Member-
Bindungen über den bestehenden Cache-Publisher in einer separaten
prüfbaren Taxonomie-Lineage bereitstellen. Die aktive Resolver-Anbindung
erst bei freiem Processing-Lock ändern. Vor dem Batch-Resume die
gebundenen Fälle `0000001750/0001104659-10-049632` für US-GAAP 2009 und
`0000003570/0000003570-23-000042` für FASB 2022 Q3 offline mit dem
vorhandenen Worker prüfen. Bereits erfolgreiche Shards behalten ihre
bestehenden Original-, Arelle- und Qualifikations-Bindungen.

Ein späterer IFRS-Abruf braucht eine eigene Freigabe und einen
begrenzten Scope. Je Release Quelle, Retrieval-Receipt, Archiv- und
Member-SHA-256, Katalogregel, Original-URI und tatsächlichen
Import-Namespace festhalten. Die vollständige transitive Closure
offline nachweisen. Die 33 HTML-Fälle bleiben außerhalb dieser
Taxonomie-Reparatur. Der vorhandene `--review-dts`-Pfad verlangt eine
gebundene nichtleere URI-Lücke. Ein getrennter terminaler Status für
nachweislich unstrukturierte Originalsets erfordert eine eigene
Vertragsentscheidung.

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
