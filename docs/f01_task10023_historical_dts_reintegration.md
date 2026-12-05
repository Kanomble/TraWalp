# Task 10.0.2.3 · Historische DTS-Recovery und Arelle-Resume

## Ergebnis

Der isolierte Arelle-Lauf meldet `COMPLETE_LOCAL_DTS_RECOVERY`.
Beide Piloten und die zwölf Folgefilings sind vollständig extrahiert.
Die 14 Shards enthalten zusammen 10.894 Rohbeobachtungen.

| Pilot | Rohbeobachtungen | Ergebnis |
|---|---:|---|
| US-GAAP 2009, `0000001750/0001104659-10-049632` | 251 | Vollständig nach exakter Bindung der vom Worker geladenen Dimensionsdatei |
| FASB 2022 Q3, `0000003570/0000003570-23-000042` | 2.016 | Vollständig, beim korrigierten Lauf wiederverwendet |

Der erste 2009er Pilot wurde wegen `UNBOUND_ACTUAL_DTS` isoliert
quarantänisiert. Die anschließende Recovery belegte die zusätzlichen
`xbrldi-2006.xsd`-Bytes anhand des vorhandenen Arelle-Wheel-RECORD
und verwendete die originale URI. Der identische Wiederaufruf
verwendete dieselbe Publikation. Die schreibgeschützte Übergabeprüfung
meldete für alle 14 Cache-Einträge `EXTRACTION_CACHE_HANDOFF_READY`.
Die Aktivierung und fachliche Nachqualifikation stehen aus.
[Recovery-Manifest](</G:/TraWalpResearch/f01-dts23/f25d5817aee5067fc2bb8538/manifest.json>) · [Extraktionsnachweise](</G:/TraWalpResearch/f01-dts23/f25d5817aee5067fc2bb8538/extraction_results.json>)

## Evidenzbindung

Der Offline-Runner bindet die versiegelte Task-10.0.2.2-Diagnose des
ersten Task-9.9-Batches. Er prüft deren Dateihashes, das Acquisition-Manifest,
Originalreceipts, Closure-Dateien und die gesamte referenzierte
Task-9.7.1-Publikation. Der reguläre Task-10.0.1-Resolver sucht unter
`f01-task971-recovery-v1\taxonomy`. Die geprüften 2009er und 2022-Q3-Bindungen
liegen in `f01-task971-recovery-v1\239f492fa819eb3b\taxonomy`.

Die Recovery veröffentlicht mit dem vorhandenen Cache-Publisher die
geprüften Originalarchive und exakt zugeordneten Members in einer
eigenständigen Taxonomie-Lineage. Der Resolver vergleicht pro Filing
URI, Namespace, Member-Hash und transitive Kanten mit der nachgewiesenen
Closure. Es werden ausschließlich die 14 lokal belegten Filings verarbeitet.
Als Laufzeitergänzung ist die exakt beobachtete
`http://www.xbrl.org/2006/xbrldi-2006.xsd` aus dem Arelle-2.47.5-Wheel
belegbar. Dafür werden das Wheel-RECORD, die Bytes, Namespace und
die tatsächliche Verwendung im resultierenden Shard geprüft.

## Isolierte Offline-Ausführung

Beide vorhandenen Ingestion- und Processing-Locks müssen frei sein.
Der Runner hält sie während des Prüflaufs. Die bestehende
Arbeitsdatenbank wird nur für die Policy-Bestandsaufnahme gelesen.
Shards, Taxonomie-Lineage und Recovery-Checkpoints landen unter
`G:\TraWalpResearch\f01-dts23`. Der kurze Pfad berücksichtigt
die verschachtelten Cache- und Worker-Temporärpfade unter Windows.

```powershell
$diag = 'G:\TraWalpResearch\import-artifacts\f01-task10022-dts-recovery-plan-v1\662d7731c9a67fcef04c2792\manifest.json'
$diagSha = '295ea281ddbac3698a6487e83691e10b4ef9b0998441cbb93912e8552ee8dd58'
$recovery = 'G:\TraWalpResearch\f01-dts23\f25d5817aee5067fc2bb8538\manifest.json'
$recoverySha = '00d95549d914d1ae4313cf7be6ef967b3e8754648bf3b4d036905e931ff97a11'
.\.venv\Scripts\python.exe -B scripts/run_f01_task10023.py --diagnosis-manifest $diag --diagnosis-sha256 $diagSha --resume-manifest $recovery --resume-sha256 $recoverySha
```

Die Pilot-Filings sind `0000001750/0001104659-10-049632` und
`0000003570/0000003570-23-000042`. Die übrigen zwölf bleiben
bis zum beidseitigen Pilot-Erfolg aus dem Lauf. Ein identischer
Wiederaufruf verifiziert und nutzt die abgeschlossenen Shards erneut.
Eine bereits publizierte Recovery-Lineage kann nach einer isolierten
Runner-Korrektur explizit wiederaufgenommen werden. Dazu die Optionen
`--resume-manifest '<RECOVERY-MANIFEST>' --resume-sha256 '<SHA-256>'`
an denselben Diagnose-Aufruf anfügen.

## Spätere manuelle Übergabe

Die Aktivierung braucht einen vollständigen, explizit gehashten
Recovery-Abschluss und beide freien Locks. Die getrennte CLI prüft
erneut Originale, Closure, Worker, Policy, Ziel-Checkpoints und
Shard-Hashes. Sie aktualisiert die bestehenden fehlgeschlagenen
Extraction-Cache-Zeilen in einer Transaktion. Der reguläre
Processing-Resume prüft anschließend die Accounting-Regeln für
diese Filings. Er setzt auch seine bereits ausstehende Batch-Arbeit fort.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task10023_activate.py --check-only --activate-manifest $recovery --manifest-sha256 $recoverySha
# Erst nach Entscheidung zur Aktivierung ausführen
.\.venv\Scripts\python.exe -B scripts/run_f01_task10023_activate.py --activate-manifest $recovery --manifest-sha256 $recoverySha
.\.venv\Scripts\python.exe -B scripts/run_f01_task99_process.py --batch 5a2a98e7acd853edabe8493a7c073a3875f9b6cfeddcb963633e2bd8550202e0 --max-filings 25 --max-runtime-minutes 120
```

Die Aktivierungs-CLI verlangt dieselbe bestehende Accounting-Policy.
`f01_task1001_pipeline.py` gehört zum von `fingerprints()` gehashten
Dateisatz. Eine Änderung dort würde den Fingerprint wechseln und
Abschlüsse unter der bisherigen Policy für eine erneute fachliche
Verarbeitung in die Warteschlange bringen. Die beiden neuen Runner
gehören außerhalb dieses Dateisatzes. Die Dateien unter
`G:\TraWalpResearch\f01-dts23` bleiben als dauerhafte Provenienz
der übergebenen Shards erhalten. Der Vorher- und Nachher-Policy-Hash ist
`26e127545c3db8ed570b7519d744098ba3d910d2c8c23562894fd96cdb1ad7d6`.
Von den 3.628 bestehenden fachlich abgeschlossenen Checkpoints wurden
null durch die Recovery invalidiert.
[Policy-Bericht](</G:/TraWalpResearch/f01-dts23/f25d5817aee5067fc2bb8538/policy_impact.json>)

## Separater Folgeauftrag für die verbleibenden Gruppen

**33 HTML-Filings.** `NO_STRUCTURED_XBRL_IN_BOUND_ORIGINALS` ist ein
Vorschlag für eine eigene Evidenzentscheidung. Sie soll Originalreceipt,
SEC-Index, Dokumentinventar, Scope und Nachweisversion binden. Werte
entstehen bei diesem Status nicht. `batch_state` müsste ihn als eigene
Kategorie zählen und in der Ausgabe mit seinem Evidenzgrund führen.
`publication_scope` müsste die zulässige Behandlung als ausdrücklich
ausgewiesene Lücke berücksichtigen. Der Resume-Runner müsste den Status
bis zu neuer Originalevidenz stabil bewahren. Das berührt die
Publikations- und Statusverträge und bleibt getrennt von dieser Recovery.

**Neun IFRS-Filings.** Der Quellenplan aus Task 10.0.2.2 bleibt maßgeblich.
Er enthält die Original-URIs für 2017 bis 2025, die benötigte
Originalveröffentlichung und den getrennten Resolver-Host-Nachweis.
Ein Abruf und eine Wiederverarbeitung brauchen einen eigenen Auftrag.
