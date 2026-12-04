# Task 9.9 · SEC-Kohorten und Offline-Verarbeitung

Der Research-Runner plant bis zu 40 neue CIKs aus dem gebundenen
Submissions-Archiv. Das Register hält den bereits begonnenen Plan fest.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --dry-run --next-batch
.\.venv\Scripts\python.exe -B scripts/run_f01_task99.py --execute --next-batch
```

`--execute --next-batch` beschafft Originalfilings über den bestehenden SEC-Client
und den gemeinsamen persistenten Rate-Limiter. Ein weiterer Aufruf setzt einen
offenen Plan fort. Nach vollständiger Beschaffung plant er die nächste Kohorte.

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
offene Arbeitseinheiten. Ein Wiederaufruf überspringt unveränderte
abgeschlossene Filings. Die Zeitgrenze wird vor jedem neuen Filing
geprüft. Ein bereits laufendes Filing wird vollständig abgeschlossen.

Jede abgeschlossene Ausgabe bringt ein eigenes Manifest mit Accounting-
und PIT-Berichten hervor. Batch-Verarbeitung bleibt offline. Das
Beschaffungsregister dient weiterhin der technischen Research-Inventur.
Security- und Markteignung sowie Canonical- und Trading-Admissibilität
folgen ihren bestehenden Verträgen. Ein Nachtlauf wird separat aktiviert.

[Historische Erweiterung und Task-10.0-Integration](f01_task100_sec_rebaseline.md)
