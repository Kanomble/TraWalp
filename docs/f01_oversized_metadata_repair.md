# Task 99 · Verlustfreie Reparatur übergroßer Extraction-Metadaten

**Stand 12.12.2026, `SEC-integration`, HEAD `2c2ede43090bce3eda8e7acad6bfbbc97c27965a`, uncommitteter Arbeitsstand.**

Der Task-10.0.1-Reader akzeptiert weiterhin höchstens 268.435.456 Byte pro
Extraction-JSON. Die [Diagnose](f01_oversized_metadata_diagnosis.md) hat genau
einen vorhandenen Shard über diesem Limit gefunden. Der neue Cache-Reparaturpfad
prüft Dateipfad, ursprünglichen SHA-256, DTS-SHA-256, Filing-Identität, Vertrag
und `EXTRACTION_COMPLETE`. Er serialisiert das gesamte dekodierte JSON kompakt,
verlangt eine Größe unter dem unveränderten Limit und prüft die vollständige
JSON-Gleichheit der neuen Kopie. Erst danach wird die einzelne Extraction-Zeile
in SQLite transaktional umgestellt. Die Zeile enthält die ursprünglichen und
neuen Pfade, Hashes und Größen als Provenienz. Bei Hashabweichung oder weiterhin
zu großer Kopie bleibt der Cache unverändert und der Lauf blockiert.

`scripts/run_f01_task99.py --execute --next-batch` prüft künftig vor dem
Processing die bereits gecachten Shards des ausgewählten Batches. Die Prüfung
läuft unter dem Processing-Lock und repariert passende übergroße Shards ohne
erneuten SEC-Download oder erneute Arelle-Extraktion. Der Worker erhält danach
sein ursprüngliches Filing- und Zeitlimit. Für eine reine Cache-Reparatur ohne
Processing steht `scripts/f01_oversized_extraction_repair.py --apply` bereit;
ohne `--apply` zeigt das Skript nur die Kandidaten.

Im realen Cache wurde genau die Kopie für `0000065984-21-000096` erstellt:
ursprünglich 287.153.768 Byte, SHA-256
`a8dceea37445f3813db0d360da7ed7cd6f005a92b702a00368421271263d7f81`;
kompakt 265.616.530 Byte, SHA-256
`18d8e709e7d40bfb1d35dcfef3a77e53bb63957a8193b5ea4a3772520ed0f77a`.
Der zweite Check meldete null verbleibende übergroße Cache-Einträge. Das
ursprüngliche Shard bleibt unter seinem bisherigen Pfad. Der Filing-Checkpoint
für `0000007323/0000065984-21-000096` hat weiterhin vier `NULL`-Felder;
im Batch stehen weiterhin 999 Filings ohne fachlichen Checkpoint. Es fand kein
Processing-, Accounting- oder Download-Lauf statt.

Für die noch offene operative Prüfung in der regulären TraWalp-PowerShell:

```powershell
Set-Location 'G:\GitHub\TraWalp'
& '.\.venv\Scripts\python.exe' -B 'scripts\run_f01_task99.py' --execute --next-batch --processing-max-filings 1 --processing-max-runtime-minutes 30
```

Dieser Aufruf verarbeitet höchstens einen neuen Filing-Checkpoint und gibt
den Resume-Batch oder den konkreten nächsten Blocker aus. Der Batch-Preflight
benötigt für den bereits reparierten Cache keine weitere Kopie.

**Prüfungen:** Drei neue isolierte Tests bestanden: verlustfreie Kopie und
Idempotenz, Ablehnung bei verändertem Originalhash, Begrenzung auf einen
Batch und Ablehnung einer noch zu großen Kompaktkopie. Der reale Check und
Apply-Aufruf bestanden; Cache-Bindung und Checkpoint wurden anschließend
gelesen. Der normale Reader brach in dieser Codex-Windows-Umgebung bei
`Path.resolve(strict=True)` des Shard-Verzeichnisses mit `WinError 5` ab,
bevor er die Datei öffnen konnte. Auch die 12 bestehenden Ingestion-Tests
scheiterten an derselben Pfadauflösung in ihren temporären Verzeichnissen;
zuvor hatte der Standard-Temp-Pfad `WinError 206` verursacht. Deshalb ist die
operative Reader- und Processing-Fortsetzung hier nicht bestätigt. Ein
begrenzter Lauf des oben genannten bestehenden Ingestion-Befehls in der
regulären TraWalp-PowerShell ist der nächste Verifikationsschritt. Task 10.0.2.3,
Manifeste, Audit-Seals, Fingerprints und historische Extraktionen blieben
unverändert.

Das automatisch angelegte Testverzeichnis `.tmp-oversized-tests` mit zehn
synthetischen Testdateien blieb im Checkout: Die automatische Freigabeprüfung
lehnte sowohl das rekursive als auch das einzelne Entfernen als `blocked by
policy` ab. Es enthält keine SEC- oder Research-Originaldaten.
