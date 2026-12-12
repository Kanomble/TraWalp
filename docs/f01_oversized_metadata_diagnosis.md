# Task 99 · Diagnose OVERSIZED_METADATA

**Stand 12.12.2026.** Lesende Prüfung auf `SEC-integration` bei Git-HEAD
`2c2ede43090bce3eda8e7acad6bfbbc97c27965a`. Der Projektstand war bereits
vor dieser Diagnose uncommittet geändert. Die Prüfung hat weder Research-Daten
noch Code, Checkpoints, Manifeste oder Audit-Seals geschrieben.

## Betroffenes Filing und aktiver Checkpoint

Das Filing `0000007323/0000065984-21-000096` liegt im abgeschlossenen
Acquisition-Batch `5a2a98e7acd853edabe8493a7c073a3875f9b6cfeddcb963633e2bd8550202e0`.
Die schreibgeschützte Abfrage von `f01-task1001-fundamental-expansion-v1/work.sqlite3`
ergab für dessen 2.733 Filing-Zeilen 999 ohne fachlichen Checkpoint, 1.229
`RESEARCH_QUALIFIED`, 362 `RESEARCH_COMPLETE_WITH_GAPS`, 90 `DTS_BLOCKED`,
41 `NO_STRUCTURED_XBRL_IN_BOUND_ORIGINALS` und 12
`TECHNICAL_EVIDENCE_INCOMPLETE`. Das betroffene Filing hat `policy`, `outcome`,
`token` und `binding` gleich `NULL`. Sein Extraction-Cache-Eintrag enthält
bereits Pfad, SHA-256 und DTS-Bindung. Der vom Nutzer gemeldete Laufstatus lautet
`PARTIAL_BLOCKED` mit `OVERSIZED_METADATA`.

## Dateibefund und Ursache

Der unveränderte Shard liegt unter
`G:\TraWalpResearch\import-artifacts\f01-task1001-fundamental-expansion-v1\local-extractions\50b079f234afe393910aa1283cd714c52d64246eb68b6dae03f8ff3347f8d41d\dts-de0fd93e16f89080\0000065984-21-000096-extraction.json`.
Er hat **287.153.768 Byte** (273,851 MiB) und SHA-256
`a8dceea37445f3813db0d360da7ed7cd6f005a92b702a00368421271263d7f81`.
Der Pfad und Hash stimmen mit der Extraction-Zeile überein. Die referenzierte
DTS-Closure stimmt ebenfalls mit ihrem gespeicherten SHA-256 überein.

`run_f01_task99.py --execute --next-batch` übergibt den Batch an
`run_f01_task99_process.py`. In `f01_task1001_pipeline.py` gibt
`LocalExtraction.extract()` den vorhandenen Cache-Eintrag zurück.
`LocalExtraction.load()` liest danach das Shard mit
`task9.checked(..., limit=filing.SHARD_LIMIT)`.
`run_f01_historical_50_manual.py` leitet dies an
`download_f01_sec_bulk.read_metadata()` weiter. Dort löst der Vergleich
`st_size <= max_bytes` vor dem JSON-Lesen `OVERSIZED_METADATA` aus.
`filing.SHARD_LIMIT` beträgt **268.435.456 Byte (256 MiB)**. Das Shard liegt
**18.718.312 Byte** darüber. Der allgemeine Standard für kleine Metadaten
beträgt 256 KiB, ist bei diesem Shard-Aufruf aber durch das explizite
256-MiB-Limit ersetzt. Der Fehler wird im Worker als `PARTIAL_BLOCKED` gemeldet.

## Struktur und Redundanz

Das vollständige JSON ließ sich lesend dekodieren. Es trägt den erwarteten
Vertrag `F01_TASK9_ARELLE_FILING_V1`, Filing-Identität und Status
`EXTRACTION_COMPLETE`, hat keine gemeldeten Issues und enthält 10.548
Top-Level-Beobachtungen mit 10.548 unterschiedlichen `fact_id`-Werten.
Die gespeicherten acht `source_documents` stimmen mit der Receipt-Liste in
der Filing-Zeile überein. Deren Receipt-Fingerprint stimmt ebenfalls.

Die zweite Dokumentzeile enthält weitere 10.548 Beobachtungen aus der
SEC-XBRL-XML-Datei. Sie haben dieselben Fact-IDs, Konzepte, Kontexte, Units,
Werte und Dezimalangaben wie die Top-Level-Beobachtungen. Provenienz,
Zeilen, Formatierungen und teils Rohtexte unterscheiden sich. Der primäre
Inline-XBRL-Eintrag ist als ausgewählt markiert. Große Textblöcke sind
zusätzlich mehrfach für verschiedene Fakten enthalten. Pro Beobachtungsliste
überschreiten 132 Rohtexte 100.000 Zeichen. Sie belegen zusammen rund
36,6 Mio. beziehungsweise 36,0 Mio. Zeichen, obwohl je Liste nur 21
unterschiedliche lange Rohtexte vorkommen. Dieser Befund erklärt den
außergewöhnlichen Umfang. Er ist allein kein Nachweis fachlich identischer
Fakten oder einer zulässigen Löschung der alternativen Belege.

Die Quelloriginale unter dem gebundenen Task-9.9-Originalpfad konnten in
dieser Sitzung wegen `PermissionError [Errno 13]` nicht erneut byteweise
geprüft werden. Eine vollständige fachliche Validierung und Accounting-Zulassung
ist daher mit dieser Diagnose nicht belegt.

## Weitere vorhandene Shards

Die Dateigrößen aller **1.560** vorhandenen `*-extraction.json` im aktiven
`local-extractions`-Baum wurden gelesen. **Ein Shard** überschreitet 256 MiB,
nämlich der oben beschriebene. **Null weitere vorhandene Shards** lösen
diesen Größenblocker beim genannten Reader aus. Die nächstgrößeren Shards
haben 263.507.527 Byte (`0000004904-26-000013`) und 259.750.260 Byte
(`0000004904-25-000027`). Sie liegen unter dem Limit. Die 14 in der
Task-10.0.2.3-Publikation referenzierten Shards sind vorhanden. Ihr Maximum
beträgt 27.452.272 Byte. Das betroffene Filing gehört nicht zu dieser
Recovery-Publikation.

## Minimaler Folgeauftrag

Für exakt diese Datei kann ein gesonderter, hashgebundener Übergabeprozess
eine neue JSON-Kopie mit kompakter Serialisierung erzeugen. Das dekodierte
Objekt und alle Beobachtungen bleiben dabei gleich. Die Größe der rein
rechnerisch ermittelten kompakten UTF-8-Darstellung beträgt **265.616.530
Byte**, also **2.818.926 Byte unter dem geltenden Limit**. Der Prozess müsste
den Original-Hash und den neuen Hash dokumentieren, die vollständige
JSON-Gleichheit prüfen und nur den Extraction-Cache-Eintrag dieses Filings
transaktional auf die neue Kopie zeigen lassen. Der vorhandene Shard und
seine Audit-Bindungen bleiben erhalten. Anschließend wäre die vorhandene
`LocalExtraction.load()`-Prüfung für diese Kopie lesend zu testen und erst
dann der gebundene Batch fortzusetzen.

Die Umsetzung ist ein eigener Task. Änderungen an
`f01_task1001_pipeline.py` würden den dort gebundenen Policy-Fingerprint
wechseln. Die Task-10.0.2.3-Publikation und ihr Aktivierungspfad behandeln
historische DTS-Lücken und sind keine Lösung für diesen Größenfehler.
