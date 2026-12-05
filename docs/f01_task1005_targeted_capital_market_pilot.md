# Task 10.0.5 · Pilot für historische Issuer-Shares und Kursbasis

Der Standardumfang ist ein Unternehmen mit der zugehörigen historischen
Common-Stock-Security, SPY und genau einem Bewertungsschluss. Der Runner
verwendet ausschließlich explizit gehashte Research-Berichte und bindet
die Ergebnisse unter
`G:\TraWalpResearch\import-artifacts\f01-task1005-targeted-capital-market-evidence-v1`.
`--plan` und `--evaluate` sperren Netzwerkzugriffe. Der SEC-Downloader, die
Arelle-Verarbeitung und die Champion-F-Ausführung sind unabhängig davon.

## Auswahl und Offline-Plan

Die Auswahl verwendet die zwei strukturellen DEI-Fälle aus dem
abgeschlossenen Shares-Audit. Sie priorisiert Fenster mit weniger
bekannten Split-Prüffällen, dann verfügbaren SIP/all-Sessions und
datierten Security-Punkten. Die CIK dient als deterministischer
Gleichstandsentscheid.

```powershell
$root = 'G:\TraWalpResearch\import-artifacts'
$sources = @(
  '--shares-audit', "$root\f01-task1004-issuer-shares-evidence-v1\62367d0b9dbbcb7f61279604\manifest.json",
  '--shares-sha256', '762b8a1f2d1d48605386dd56d81106d7179a30be021d8da2dc921b0e221932c2',
  '--market-audit', "$root\f01-task1003-historical-market-security-v1\511a9c70e7cbd03cbe5a308f\source_evidence_manifest.json",
  '--market-sha256', 'd6aa47338706bed3f8fd80490e7f3994c20a81c2faf761a3b8d05cad4b2db770'
)
.\.venv\Scripts\python.exe -B scripts/run_f01_task1005.py --plan @sources
.\.venv\Scripts\python.exe -B scripts/run_f01_task1005.py --evaluate @sources
```

| Pilotfall | DEI-Stichtag | Erster Prüf-Schluss | Warm-up bis Ende der Ausführungsfolge |
|---|---|---|---|
| Microsoft, CIK 0000789019 | 20.04.2023 | 26.04.2023, 20:00 UTC | 18.01.2022 bis 11.05.2023 |
| Apple, CIK 0000320193, Reserve | 16.10.2020 | 30.10.2020, 20:00 UTC | 29.07.2019 bis 16.11.2020 |

Microsoft hat einen datierten Security-Punkt am 25.01.2022. Apples
Pilotfenster umfasst zusätzlich die bereits dokumentierte Split-Prüfung
im August 2020. Die Börsenpunkte und der Split-Hinweis behalten ihren
diagnostischen Status. Für einen isolierten Apple-Plan kann
`--candidate 0000320193` ergänzt werden. Würde der unabhängige Review
mehrere wirtschaftlich relevante Common-Klassen belegen, sperrt der
Runner die einfache Ein-Preis-Marktkapitalisierung. Fallen beide Fälle
aus, braucht die nächste Auswahl einen gezielten neuen Task-10.0.4-Audit
auf dem abgeschlossenen Research-Snapshot.

## Microsoft-Evidenz schließen

| Bereich | Bereits gebunden | Benötigter Nachweis |
|---|---|---|
| Original | SEC-10-Q `0000950170-23-014423`, DEI-Cover-Fact vom 20.04.2023, GAAP-Bilanzstichtag 31.03.2023, Acceptance am 25.04.2023 um 20:07:43 UTC | Originale Kapitalstruktur- und Equity-Notes sowie die zum Messstichtag wirksame Satzung und etwaige Änderungen. Ein unabhängiger Review muss alle gelisteten und ungelisteten wirtschaftlichen Common-Klassen, die exakte Beobachtung und die historische Security-ID abdecken. Treasury- und sonstige Änderungen bis zum Bewertungsschluss prüfen. |
| Security | SEC-CIK und ein datierter Microsoft-Witness | Historischer Börsen- oder Provider-Identitätsbeleg für MSFT Common und SPY. Die durchgehende Epochengültigkeit muss den 18.01.2022 bis 11.05.2023 abdecken. Listing und Fortbestand belegen oder letzte Handelssession und Exit nachweisen. |
| Corporate Actions und Preisbasis | Archivierte Diagnosen im Markt-Audit | Originale Aktions- und Coverage-Belege für MSFT und SPY bis zur dokumentierten Preisbasis. Auf Splits, Reverse Splits, Dividenden und weitere Kapitalereignisse prüfen. Die Kompatibilität der Preis-, EPS- und Shares-Basis ausdrücklich belegen. |
| Daily-Bars | Je 331 zeitlich passende Legacy-/U0-Sessions, keine gebundenen SIP/all-Originalsessions für dieses Fenster | Fehlende originale SIP/all/1Day-Seiten mit Pagination, Security-IDs und SHA-256-Receipts. 320 Sessions bis einschließlich Bewertung plus 11 Sessions für nächste Ausführung und Stops/Exits. |

Ein lokal vorhandenes, unabhängig geprüftes Task-10.0.3-Paket lässt
sich mit `--market-pack`, `--market-pack-sha256`, `--review` und
`--review-sha256` vor der Veröffentlichung prüfen. Geprüfte Bars mit
passenden Identitäts- und Adjustierungsnachweisen werden vom Abrufplan
abgezogen. Ein bloßer Census-Treffer genügt dafür nicht.

Ein vollständiges Paket wird über die bestehenden Task-10.0.3-Befehle
publiziert. Danach prüft Task 10.0.5 das gebundene Marktmanifest und den
separaten Kapitalstruktur-Review im bestehenden Task-10.0.4-Format.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task1003.py --pilot-preflight --evidence '<MARKET_PACK>' --evidence-sha '<SHA>' --review '<MARKET_REVIEW>' --review-sha '<SHA>'
.\.venv\Scripts\python.exe -B scripts/run_f01_task1005.py --evaluate @sources --qualified-market '<TASK1003_SOURCE_EVIDENCE_MANIFEST>' --qualified-market-sha256 '<SHA>' --class-evidence '<CAPITAL_REVIEW>' --class-sha256 '<SHA>'
```

Die Kapitalprüfung verwendet
`F01_TASK1004_CAPITAL_STRUCTURE_REVIEW_V1`. Verantwortliche binden
Originaldateien, SHA-256, exakte `observation_ids`, historische
Verfügbarkeit und die Security-ID. Für den Kursvergleich kommen
`market_audit_sha256`, `shares_basis_date` und der Basisbeleg hinzu.
Erst wenn die vorhandenen Original-, Zeit-, Klassen-, Versions- und
Marktprüfungen erfolgreich sind und nur die formelle Zulassung fehlt,
kann Task 10.0.5 einen separaten Regelvorschlag ausgeben.
Ein solcher Vorschlag qualifiziert noch keine Shares.

## Separat autorisierter Alpaca-Pilot

Den Abruf erst nach der Kapitalstruktur-Vorprüfung und nach Sichtung
lokaler Originalseiten planen. Im aktuellen Plan sind vier Abschnitte
offen. Jeweils für MSFT und SPY sind das der 18.01.2022 bis 13.01.2023
und der 17.01.2023 bis 11.05.2023. Der erste fehlende SPY-Tag dient als
kleiner Entitlement-Test und wird für den Folgeabschnitt wiederverwendet.
Ein Berechtigungsfehler oder leerer SPY-Test beendet den Lauf vor einer
Unternehmensanfrage.

Die Autorisierung ist eine separat erstellte JSON-Datei nach
`F01_TASK1005_ALPACA_PILOT_AUTHORIZATION_V1`. Sie enthält
`decision=AUTHORIZED_BOUNDED_ALPACA_PILOT`, `plan_sha256`,
`authorized_by`, `authorized_at` mit Zeitzone, die historisch gebundenen
`security_ids` für beide Symbole und den belegten
`adjustment_basis_date`. Unter `evidence` bindet sie
`historical_sip_entitlement`, `archival_rights` sowie
`security_identity_and_price_basis`, jeweils mit `file` relativ zum
Autorisierungsordner und `sha256`. Dieser Modus nutzt nur den vorhandenen
Alpaca-Transport. Historische Identitäts- und Aktionsdokumente werden
als gesonderte Belege beigebracht.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_f01_task1005.py --acquire --request-plan '<PROVIDER_REQUEST_PLAN>' --request-plan-sha256 '<SHA>' --authorization '<AUTHORIZATION>' --authorization-sha256 '<SHA>'
```

Der Abruf hat ein persistentes Request- und Bytebudget, sequentielle
Abschnitte unter zwölf Monaten und begrenzte Pagination. Der identische
Aufruf prüft und verwendet archivierte Seiten. Die Rohantworten und
Receipts liegen pro Seite im isolierten `acquisition`-Ordner. Für das
Task-10.0.3-Paket werden diese Originalbytes und Receipts unter eindeutigen
Dateinamen übernommen und über `BAR_PAGE`-Referenzen gebunden. Die
unabhängige Prüfung liefert die eigentliche Research-Evidenz.
