# Codex-Tasks für Champion F und Advanced Statistical Strategy

**Nächster gemeinsamer Auftrag:** [RESEARCH-READY – Löschliste und SEC-Preflight](trawalp_research_readiness_codex_task.md) bestimmt die benötigten Daten und den ersten tragfähigen Research-Scope, bevor weitere Abrufe starten.

**Aktueller Auftrag für Champion F:** Die Alpaca-Kursdaten liegen vollständig vor. [BT-04 – End-to-End-Pilot mit MSFT und SPY](trawalp_champion_f_pilot_codex_task.md) führt die verbleibende Marktevidenz, Aktienzahl-Qualifikation und ersten Backtest in einem Auftrag zusammen. BT-03 bleibt der Auftrag für die Advanced Statistical Strategy.

**BT-01** und **BT-02** dokumentieren die bisherigen Schritte und Bedienung. **BT-03** kann zeitgleich mit dem SEC-Feature-Panel beginnen. Für diese Aufträge reicht der jeweils gebundene Research-Snapshot.

Der zuletzt geprüfte SEC-Snapshot enthält in `expanded-research` 18.501 Beobachtungen mit belegtem Originalintervall für 50 Unternehmen. In beiden Qualitätsmodi fehlen qualifizierte historische Issuer-Shares und ein gebundenes Markt-/Security-Fenster. [Champion-F-Preflight](</G:/TraWalpResearch/import-artifacts/f01-task100-champion-sec-rebaseline-v1/db68283f941a17308b68/final_report.md>)

## Arbeitsweise für alle Aufträge

Übernimm beim Start den aktuellen Projektstand und die maßgeblichen Originalquellen. Verwende die vorhandenen Runner. Codex übernimmt Implementierung und kurze Abnahmeprüfungen. Größere Abrufe oder Rechenläufe sollen anschließend direkt in einer lokalen PowerShell ohne offene Codex-Sitzung laufen können.

- Liefere für jeden Langlauf einen vollständigen lokalen Startbefehl. Der Befehl muss einen expliziten Datenumfang, die gebundenen Eingaben und einen Ausgabepfad oder die vom Runner festgelegte Ablage erkennen lassen.
- Dokumentiere, wie ein identischer Wiederaufruf belegte Teilresultate übernimmt. Bei zustandsabhängigen Backtests gilt ein zusammenhängender Lauf pro Portfolio und Fenster. Falls dieser Runner nach einem Abbruch neu startet, sage das ausdrücklich.
- Gib im Abschlussbericht die tatsächlich geprüften Eingaben und Zeiträume, den Status, die Artefaktpfade und offene Blocker aus. Halte den zentralen Projektstand unter derselben Task-ID aktuell. Alle Läufe sind Research-Läufe. Der bestehende Freigabevertrag für externe Abrufe gilt.
- TraWalp hat einen Kostenrahmen von 0 €. Nutze lokale Bestände und verifiziert kostenlose Quellen. Alpaca bleibt auf Basic. Wenn eine benötigte Datenabdeckung im kostenlosen Rahmen fehlt, melde den konkreten Datenblocker.

## BT-01 Historische Markt- und Shares-Evidenz für den ersten Pilot

**Codex-Auftrag.** Mache den vorbereiteten MSFT/SPY-Fall aus Task 10.0.5 für eine gemeinsame SEC-/Marktprüfung bereit. Verwende Microsoft CIK `0000789019`, das 10-Q `0000950170-23-014423` und das dokumentierte Fenster **18.01.2022 bis 11.05.2023**. Der erste prüfbare Bewertungsschluss ist der **26.04.2023**. Das Fenster enthält je 331 XNYS-Sitzungen einschließlich Warm-up und Ausführung. [Pilot-Runbook](f01_task1005_targeted_capital_market_pilot.md)

1. Prüfe den unabhängigen Nachweis der wirtschaftlich relevanten Aktienklassen, die historische Aktienanzahl, Identitätsepochen und Kapitalmaßnahmen. Binde den SEC-Originalbeleg, die Acceptance, die genaue Beobachtung und die historische Security-ID. Prüfe den gemeinsamen Maßstab von Preis, EPS und Shares.
2. Gleiche die vorhandenen lokal belegten Originalbars für MSFT und SPY gegen den gepinnten Abrufplan ab. Fehlende Rohdaten lassen sich mit dem wiederverwendbaren Alpaca-Starter aus dem Plan abrufen. Für den bestehenden Nachweislauf nach Task 10.0.5 steht weiterhin dessen eigenes `--acquire` zur Verfügung.
3. Nutze Task 10.0.3 zum Prüfen und Publizieren des Markt-Bundles. Prüfe die Aktienzahl mit Task 10.0.4/10.0.5. Ein DEI-Cover-Fact oder ein Regelvorschlag allein zählt noch nicht als zugelassene Issuer-Shares. Falls eine Regeländerung nötig bleibt, liefere den eng abgegrenzten Evidenz- und Änderungsvorschlag mit seiner Auswirkung auf historische Checkpoints.

**Abnahme.** Entweder sind vollständige Markt-/Security-Evidenz und zugelassene PIT-Issuer-Shares für mindestens einen Entscheidungsschluss gemeinsam belegbar, oder der Bericht nennt je Bereich die konkret fehlenden Nachweise. Gib bei Erfolg das Marktmanifest und den passenden Fundamental-Snapshot für BT-02 an. Der Einzeltitel-Pilot prüft die technische Kette.

### Lokaler Einstieg für BT-01

Der separate Rohdatenabruf nutzt den gepinnten BT-01-Plan, die bestehenden Zugangsdaten aus `.env` und historische SIP-Tagesdaten auf Alpaca Basic. Sobald die lokalen Archivierungsrechte für das Konto geklärt sind, startet dieser eine Aufruf alle vier Abschnitte im sichtbaren PowerShell-Fenster. Der direkte Aufruf mit `--download` startet genau den angegebenen Plan. Für diesen Rohdatenpfad ist keine separate Autorisierungsdatei pro Plan erforderlich.

```powershell
& 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -B 'G:\GitHub\TraWalp\scripts\run_f01_alpaca_history.py' --download
```

Ohne `--download` prüft der Starter den Plan offline. Die Ausgabe des Abrufs verweist auf `G:\TraWalpResearch\import-artifacts\f01-alpaca-history-raw-v1\<Plan-SHA256>\result.json`. Das Manifest enthält Ist- und Soll-Sessions, Lücken sowie relative Pfade und SHA-256 der Rohseiten und Receipts. Derselbe Aufruf verwendet intakte, bereits archivierte Seiten. `RAW_COMPLETE` (Exitcode 0) bedeutet vollständige Sitzungsabdeckung. `RAW_WITH_GAPS` (Exitcode 4) liefert die noch fehlenden Sitzungen für einen neuen Plan. `BLOCKED` (Exitcode 3) meldet unter anderem Zugangsfehler, ausgeschöpfte Abrufbudgets oder fehlerhafte Archive. Exitcode 130 steht für einen Abbruch. Die Rohseiten können für die spätere Research-Qualifikation geprüft werden. Der Abruf verändert keine TraWalp-Datenbank und veröffentlicht kein qualifiziertes Marktmanifest. [Datenvertrag des Markt-Piloten](f01_task1003_historical_market_security.md)

#### Eigene Abrufpläne aus weiteren Preflights

Ein Preflight kann eine UTF-8-JSON-Datei im folgenden Format ausgeben. Ein Abschnitt entspricht einem Symbol und maximal 364 Kalendertagen. Die Datumsgrenzen sind XNYS-Handelstage und zählen beide mit. Gib je Plan höchstens 16 überlappungsfreie Abschnitte an. `asof` gibt den Tag für die historische Symbolzuordnung bei Alpaca an. Die konkrete Kursanpassungsbasis und historische Security-ID werden bei der nachgelagerten Qualifikation belegt. [Alpaca Historical Bars API](https://docs.alpaca.markets/us/reference/stockbars)

```json
{
  "contract": "F01_ALPACA_HISTORY_PLAN_V1",
  "sections": [
    {
      "symbol": "AAPL",
      "start": "2023-01-17",
      "end": "2023-01-18",
      "asof": "2023-01-18",
      "sessions": 2,
      "request_variant": {
        "provider": "alpaca",
        "feed": "sip",
        "adjustment": "all",
        "timeframe": "1Day"
      }
    }
  ]
}
```

```powershell
& 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -B 'G:\GitHub\TraWalp\scripts\run_f01_alpaca_history.py' --plan 'G:\TraWalpResearch\import-artifacts\mein-preflight\provider_request_plan.json' --download
```

Mit `--plan-sha256` kann der Preflight zusätzlich die exakten Planbytes vorgeben. Für den mitgelieferten BT-01-Standardplan ist diese Bindung eingebaut. Weitere Preflights können das resultierende `F01_ALPACA_HISTORY_RESULT_V1`-Manifest über die Plan-SHA-256 ihrer Lückenliste zuordnen und gezielt die verbliebenen Lücken ausgeben. Das Format umfasst historische Tagesdaten. Echtzeitdaten und kostenpflichtige Tarifpfade sind ausgeschlossen. [Alpaca Market Data FAQ](https://docs.alpaca.markets/us/docs/market-data-faq) · [Alpaca-Starter](../scripts/run_f01_alpaca_history.py)

#### Bisheriger Task-10.0.5-Evidenzlauf

Der kombinierte Python-Starter erstellt oder verifiziert den Abrufplan und führt danach die Offline-Auswertung gegen das gebundene Original aus. Der folgende Aufruf startet ihn als eigenen Prozess. [BT-01-Starter](../scripts/run_f01_bt01_local.py)

```powershell
Start-Process -FilePath 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -ArgumentList '-B "G:\GitHub\TraWalp\scripts\run_f01_bt01_local.py"' -WindowStyle Hidden
```

Das Protokoll `bt01-msft-spy-*.log` unter `G:\TraWalpResearch\import-artifacts\f01-local-backtest-logs` enthält den Planpfad, dessen SHA-256, das Prüfergebnis und den Exitcode. Ein Abbruch der Offline-Auswertung stoppt den Ablauf vor dem Abruf. Der lokale PowerShell-Lauf am 06.12.2026 schloss die Originalprüfung mit Exitcode 0 und `COMPLETE_EVALUATION_WITH_EVIDENCE_GAPS` ab. Der Plan umfasst weiterhin vier Abrufabschnitte. [Abrufplan aus der lokalen Auswertung](</G:/TraWalpResearch/import-artifacts/f01-task1005-targeted-capital-market-evidence-v1/9de123aa1465470a9bf3c4f7/provider_request_plan.json>)

Sobald die Autorisierungsdatei mit den gebundenen Nachweisen aus Task 10.0.5 vorliegt, ergänze im selben Aufruf `--authorization "<vollständiger Pfad>" <SHA256>` innerhalb von `-ArgumentList`. Der Starter reicht den Plan aus der Offline-Auswertung an den vorhandenen Alpaca-Runner weiter. Dieser validiert zuerst die Autorisierung und verwendet beim identischen Wiederaufruf archivierte Seiten. Bars bleiben bis zur unabhängigen Prüfung Rohdaten. Lokale Evidenz nimmt der Starter über `--market-pack`, `--review`, `--qualified-market` und `--class-evidence` jeweils als Pfad plus SHA-256 entgegen. [Task-10.0.5-Runbook](f01_task1005_targeted_capital_market_pilot.md)

**Kapitalstruktur-Vorprüfung.** Das 10-Q nennt 7.435.487.575 ausstehende Stammaktien am 20.04.2023 sowie rund 7.437 Mio. zum Bilanzstichtag 31.03.2023. Der vor dem Pilotstichtag veröffentlichte 10-K verweist auf die Satzung vom 01.12.2016. Diese erlaubt eine Stammaktienklasse und ermächtigt den Board zur Ausgabe von Vorzugsaktien in Serien. Das belegt den gemeldeten Cover-Wert und die genehmigte Klassenstruktur. Offen bleiben der unabhängige Nachweis aller wirtschaftlich relevanten ausstehenden Klassen am Messstichtag, die damalige Security-ID und die gemeinsame Basis von Kurs, EPS und Aktienzahl. [SEC-10-Q](https://www.sec.gov/Archives/edgar/data/789019/000095017023014423/msft-20230331.htm) · [SEC-10-K](https://www.sec.gov/Archives/edgar/data/789019/000156459022026876/msft-10k_20220630.htm) · [Satzung bei der SEC](https://www.sec.gov/Archives/edgar/data/789019/000119312516782569/d305147dex31.htm)

## BT-02 Erster Champion-F-Backtest mit dem neuen SEC-Snapshot

**Codex-Auftrag.** Führe für das in BT-01 belegte Fenster zuerst den gemeinsamen Preflight mit explizitem Fundamental- und Marktmanifest aus. Verwende die eingefrorene Variante `F/configured/C1` und die bestehende XNYS-/T+1-Ausführungslogik. Halte die Ergebnisse für `strict` und `expanded-research` getrennt. Dokumentiere je Modus den geprüften Zeitraum und die tatsächlich berechenbaren Kandidaten. [Champion-F-Runbook](f01_task100_sec_rebaseline.md)

1. Starte die Simulation im `development`-Fenster, sobald der Preflight dafür ein auswertbares Fenster liefert. Prüfe den Weg von SEC-Acceptance über Signal und Orderentscheidung bis zur simulierten Ausführung. Behandle null Trades in einem zulässigen Fenster als gültiges Ergebnis und weise die Gate-Gründe aus.
2. Liefere den eigenständigen Startbefehl für den langen Lauf und verwende die bestehende Manifest-Publikation. Der Bericht enthält Kandidaten, Positionen, Ausführungen, Kosten, Equity und den zeitgleichen SPY-Vergleich, sofern SPY für das ganze Fenster belegt ist. Weise Scope und Zahl der tatsächlich simulierten Titel und Sessions aus.
3. Plane den ersten Mehrtitel-Vergleich erst nach dem technischen Pilot. Friere Definitionen, Kosten und Auswertungsfenster vor der Holdout-Prüfung ein. Für den Holdout gilt die vorhandene Zeitgrenze nach dem 12.08.2026.

**Abnahme.** Ein gebundener Entwicklungs-Backtest mit überprüfbaren Artefakten oder ein Preflight-Bericht mit dem konkreten Datenblocker. Der Einzeltitel-Lauf trägt keine Aussage über die Performance eines diversifizierten Universums.

### Lokaler Start für BT-02

Der mitgelieferte Python-Launcher verwendet den vorhandenen Runner. Der Preflight ohne Marktmanifest ist bereits ausführbar und prüft beide Qualitätsmodi. Der Backtest erfordert das qualifizierte Marktmanifest. Falls BT-01 eine neue Fundamental-Publikation liefert, gib sie mit `--fundamentals-manifest` explizit an.

```powershell
Set-Location 'G:\GitHub\TraWalp'
.\.venv\Scripts\python.exe -B scripts/run_f01_backtest_local.py

# Nach erfolgreichem Preflight mit dem Marktmanifest aus BT-01
.\.venv\Scripts\python.exe -B scripts/run_f01_backtest_local.py `
    --run --quality strict --period development `
    --market-manifest '<qualifiziertes Marktmanifest aus BT-01>'
```

Der Launcher legt pro Aufruf ein Log mit Exitcode unter `G:\TraWalpResearch\import-artifacts\f01-local-backtest-logs` ab. `--log-directory` wählt einen anderen Ordner. Der Runner prüft und verwendet abgeschlossene Publikationen mit identischer Bindung. Ein abgebrochener Backtest startet beim Wiederaufruf neu. Bei einem blockierten Backtest nennt das Log die Gründe und der Prozess liefert einen Fehlercode.

Für einen Hintergrundlauf nach der Marktdatenabnahme kannst du den Launcher aus einer lokalen PowerShell als eigenen Prozess starten. Die Ausgabe findest du im selben Log-Ordner.

```powershell
$python = 'G:\GitHub\TraWalp\.venv\Scripts\python.exe'
$launcher = 'G:\GitHub\TraWalp\scripts\run_f01_backtest_local.py'
$market = '<vollständiger Pfad zum qualifizierten Marktmanifest aus BT-01>'
$arguments = '-B "{0}" --run --quality strict --period development --market-manifest "{1}"' -f $launcher, $market
Start-Process -FilePath $python -ArgumentList $arguments -WindowStyle Hidden -PassThru
```

## BT-03 Erster Research-Lauf für Advanced Statistical Strategy

**Codex-Auftrag.** Bereite einen eigenständigen statistischen Research-Pilot mit demselben SEC-Snapshot vor. Verwende eine bereits spezifizierte Advanced-Statistical-Strategie, wenn ihre Definition im Projekt vorliegt. Falls keine Definition vorliegt, kennzeichne den ersten Umfang als Pilotvorschlag. Verwende als transparenten Startpunkt ein kleines Point-in-Time-Feature-Panel mit TTM-Operating-Cashflow, Cash und Gesamtvermögen. Am 31.12.2025 überschneiden sich diese Eingänge im erweiterten Research-Modus für 28 Unternehmen. Der Stichtagsbefund belegt Feature-Abdeckung. [Bereitschaftsabgleich](trawalp_project_state.md#champion-readiness--preflight-mit-publiziertem-sec-snapshot)

1. Baue einen ausführbaren **Feature-Preflight ohne Marktdaten** auf dem publizierten Snapshot. Berichte je Stichtag die Zahl der gleichzeitig abgedeckten Emittenten und die Ausschlussgründe. Binde den Stand der SEC-Originale, Sichtbarkeitsintervalle und Feature-Definitionen. Dieses Teilstück kann parallel zu BT-01 laufen.
2. Binde historische Wertpapieridentitäten, Kapitalmaßnahmen und spätere Renditen für denselben Emittenten- und Zeitumfang. Das MSFT/SPY-Paket aus BT-01 kann den Join technisch prüfen. Für ein statistisches Ranking braucht es einen Mehrtitel-Scope. Lege Modell, Entscheidungs- und Ausführungszeitpunkt, Renditehorizont, Kosten und Vergleichsrangfolge vor der zeitlich getrennten Auswertung fest.
3. Liefere einen eigenständigen Offline-Runner für die längere Auswertung. Im Walk-forward-Lauf verarbeitet er Training und Auswertung in Zeitreihenfolge und verhindert, dass zukünftige Labels, Modellskalierung oder Parameterwahl in die Vergangenheit wirken. Er speichert abgeschlossene Folds mit Input-Bindung und kann nach einer Unterbrechung dort fortsetzen. Halte einen einfachen, vorab festgelegten Ranking-Vergleich auf demselben Scope fest. Eine Performance-Gegenüberstellung mit Champion F verwendet die Schnittmenge der geprüften Sessions und Securities.

**Abnahme.** Liefere zuerst einen realen Feature-Abdeckungsbericht und eine kurze synthetische Laufprobe. Führe die reale Auswertung aus, sobald für den vorgesehenen Mehrtitel-Scope die Rendite-Labels und Zeitfenster gebunden sind. Der finale Bericht nennt Datenabdeckung, Out-of-sample-Sessions, Zahl der Entscheidungen, Nettoresultat nach Kosten und den Vergleich zur einfachen Rangfolge. Bei fehlender Evidenz liefert der Runner den präzisen Blocker.

## BT-03.1 Walk-forward-Pilot für Advanced Statistical Research

Der Starter wählt das zusammenhängende 24-Monats-Fenster nach SEC-Feature-Abdeckung. Der Entwicklungsversuch verwendet die 21 historisch geprüften Titel aus der retrospektiven 2024er Kohorte. Das feste Modell ist eine Ridge-Regression auf operativem Cashflow und Cash, jeweils geteilt durch Gesamtvermögen. Der Vergleich sortiert allein nach operativem Cashflow geteilt durch Gesamtvermögen. Beide halten fünf gleich gewichtete Titel und rechnen mit fünf Basispunkten simulierten Kosten je Kauf und Verkauf.

Je Auswertungsstichtag wachsen die Trainingsdaten ausschließlich um bereits abgeschlossene Renditezeiträume. Die Auswahl der Aktien verwendet nur ihre Merkmale. Eine fehlende Rendite einer ausgewählten Aktie bleibt im Bericht offen. Die monatlichen Ergebnisse sind jeweils 21-Sitzungs-Renditen und werden als einzelne Zeiträume ausgewertet. Die Perioden können sich überschneiden.

### Kapitaleinsatz und Zahl der Positionen

Am Monatsschluss ordnet Ridge die Titel nach geschätzter Rendite. Beide Varianten kaufen in der Simulation die ersten fünf ihrer jeweiligen Rangliste zur nächsten regulären Eröffnung und bewerten sie zum Schluss der 21. Folgesitzung. Jeder Titel erhält 20 % des jeweiligen Modellkorbs. Der historische Entwicklungslauf mittelt die Positionsrenditen, zieht fünf Basispunkte je Kauf und Verkauf ab und verwendet dafür ein normiertes Korbgewicht von 100 %. Ein fester Geldbetrag, Stückzahlen und ein fortlaufender Kontostand fehlen in dieser Auswertung. Im separaten Holdout BT-03.2 dienen 10.000 USD fiktives Portfoliokapital und 2.000 USD je Position als Annahme für den Liquiditätsfilter.

| Entwicklungsauswertung | Vergleichbare Monatsperioden | Kandidaten je Periode | Positionen je Variante und Periode |
| --- | ---: | ---: | ---: |
| Historischer Lauf 2022 | 12 | 22–28 | 5 |
| Ergänzender Lauf 2024 | 8 | 19–21 | 5 |
| Ergänzender Lauf 2025 | 12 | 18–19 | 5 |
| Ergänzender Lauf 2026 | 1 | 19 | 5 |

Die monatlichen Auswahlen und Nettoergebnisse stehen unter `folds`. `candidate_count` zählt die zum Signal verfügbaren Kandidaten. `model.symbols` und `baseline.symbols` enthalten die jeweiligen Käufe. 2022 setzte Ridge über zwölf Signale insgesamt 13 unterschiedliche Aktien ein, das Cashflow-Ranking neun. [Ergebnis 2022](</G:/TraWalpResearch/import-artifacts/f01-historical-backtest-2022-v1/61988504b4202e4c17019b0fd7139a9b390ab8b808d6e5e641545df82ae377b2/result.json>) · [Ergänzende Auswertung 2024–2026](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/advanced-additional-replay.json>)

Der Starter verwendet das publizierte SEC- und Kursarchiv, holt bei Bedarf die fehlenden historischen Datensegmente über Alpaca Basic und speichert jeden Fold unter der Bindung aus Code, Daten und Modellparametern.

```powershell
& 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -B 'G:\GitHub\TraWalp\scripts\run_f01_advanced_walk_forward.py'
```

Der Zusatz `--offline` setzt vorhandene Originale voraus und hält weitere Netzaufrufe aus dem Wiederanlauf heraus. [Projektstand](trawalp_project_state.md#bt-031--walk-forward-pilot-für-advanced)

## BT-03.2 Advanced-Holdout mit historisch handelbarem Universum

**Codex-Auftrag.** Baue auf dem [Entwicklungslauf BT-03.1](trawalp_project_state.md#bt-031--walk-forward-pilot-für-advanced) auf. Überführe das Modell in einen prospektiv festgelegten Walk-forward-Test. Prüfe, ob der Vorsprung gegenüber dem Cashflow-Ranking bei einem zu jedem Stichtag nachweisbar handelbaren Universum und realistischeren Ausführungsannahmen bestehen bleibt.

1. **Regeln und Zeitfenster vor dem ersten Signal einfrieren.** Erzeuge ein separates Manifest mit SHA-256 für Code, Datenquelle und Universumsregel. Übernimm aus BT-03.1 die zwei Features TTM-Operating-Cashflow und Cash, jeweils geteilt durch Gesamtvermögen, Ridge mit Strafparameter 1,0 und das Ranking nach TTM-Operating-Cashflow geteilt durch Gesamtvermögen. Beide Portfolios wählen fünf gleich gewichtete Titel. Verwende den offiziellen XNYS-Monatsschluss für das Signal, die nächste reguläre Eröffnung für den Einstieg und den Schluss der 21. Folgesitzung für den Ausstieg. Rechne im Hauptvergleich mit 5 Basispunkten je Kauf und Verkauf. Plane zwölf aufeinanderfolgende Monatsenden ab dem ersten XNYS-Monatsschluss nach Versiegelung des Manifests und nach dem bestehenden Entwicklungsstichtag 12.08.2026. Binde den Trainingsbestand aus BT-03.1. Das spätere Nachtrainieren darf ausschließlich vollständig abgeschlossene und vor dem jeweiligen Signal verfügbare Renditen verwenden. Halte Merkmale, Parameter, Schwellen und Auswertungsregeln über alle zwölf Stichtage konstant.
2. **Universum pro Stichtag rekonstruieren.** Binde die 50 Emittenten des publizierten SEC-Research-Bestands als deklarierte Ausgangsliste. Prüfe pro CIK und Stichtag die damalige Aktienklasse, das Symbol, das Listing, relevante Exits und die Sichtbarkeit der verwendeten Filings. Führe die Börsen- und Kapitalmaßnahmenbelege mit Gültigkeit und Quellenhash. Behalte spätere Aussteiger bis zu ihrem tatsächlich wirksamen Abgang. Prüfe die Ausführbarkeit für beide Rangfolgen gleich, anhand von Kurs und Dollarvolumen der letzten 20 abgeschlossenen Sitzungen. Verwende als Pilotannahme 10.000 USD fiktives Portfoliokapital und höchstens 1 % des Median-Tagesdollarvolumens pro Order. Friere diese Annahmen mit dem Manifest ein. Keine realen Orders.
3. **Prüfung und Abruf in einen lokalen Starter bündeln.** Verwende vorhandene, gebundene SEC- und Alpaca-Originale erneut. Plane nur konkret fehlende, kostenfreie historische Alpaca-Basic-Anfragen. Prüfe für beide Portfolios, ob die reguläre Eröffnung beziehungsweise der Ausstiegskurs durch die gelieferten Daten plausibel belegt ist. Weist die Quelle den offiziellen Auktionskurs nicht aus, kennzeichne den verwendeten Preis als Ausführungsnäherung. Lege zusätzlich einen vorab definierten Kostenstress mit 15 Basispunkten pro Seite vor. Behandle Delistings anhand belegter Gegenleistungen. Bleibt ein Ergebnis einer ausgewählten Position offen, protokolliere den Fold als unvollständig und ersetze die Position nicht rückwirkend. Der Starter schreibt nachvollziehbare Fold-Checkpoints und ist mit maximal einem sichtbaren PowerShell-Aufruf ausführbar. Externe Kosten bleiben bei 0 €.
4. **Readiness und abschließenden Bericht liefern.** Beim ersten Lauf sind ein versiegeltes Manifest, die zeitpunktbezogene Datenlückenliste und ein synthetischer Nachweis für Zeittrennung, Exits und Wiederaufnahme abnehmbar. Vor Abschluss aller zwölf geplanten Stichtage und ihrer 21-Sitzungs-Horizonte meldet der Starter `HOLDOUT_ACCUMULATING` und die Zahl der noch offenen Folds. Der abschließende Bericht zeigt je Stichtag Universum, Ausfälle, Umschlag und beide Nettoergebnisse. Berichte den gepaarten Vorsprung, die Zahl gewonnener Perioden, Kostenstress und den Einfluss des stärksten Monats separat. Weise Überlappungen der Halteperioden aus. Ein fest eingeplanter Fold mit Datenlücken bleibt im Bericht sichtbar.

**Abnahme.** Ein gebundener, lokal wiederaufnehmbarer Holdout-Pfad mit geprüftem Preflight und klaren Statusgründen. Eine Aussage zur Überlegenheit des Modells setzt einen späteren Auswertungsbericht über den vorab fixierten Zeitraum voraus. Champion F verwendet weiterhin seinen eigenen Freigabe- und Vergleichspfad.

### Lokaler Start und Evidenz

```powershell
& 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -B 'G:\GitHub\TraWalp\scripts\run_f01_advanced_holdout.py'
```

Der Starter prüft das bestehende Siegel, verarbeitet fällige Zeitpunkte und verwendet archivierte Antworten erneut. `--offline` setzt vorhandene Antwortseiten voraus. Die Liquiditätsprüfung nutzt strikt die 20 Sitzungen vor dem Signal. Eine fehlende Listing- oder Liquiditätsprüfung für einen sonst geeigneten Kandidaten hält die Entscheidung offen. Für bereits festgelegte Auswahlen bleiben spätere Lücken sichtbar.

Unter `G:\TraWalpResearch\import-artifacts\f01-advanced-holdout-v1\inbox` erwartet der Starter je fälligen Anker getrennte, fachlich geprüfte JSON-Pakete im Vertrag `F01_ADVANCED_HOLDOUT_EVIDENCE_V1`. Beide enthalten `contract`, `anchor`, `purpose` und ein nach CIK indiziertes Objekt `securities`. Jeder Quellenbeleg in `sources` enthält den absoluten lokalen `path`, die öffentliche HTTPS-`reference` und `sha256` der Originalbytes.

- `YYYY-MM-DD-decision.json` verwendet `purpose: DECISION` und bindet eine veröffentlichte SEC-Research-Publikation über `sec_snapshot` mit `path` und `sha256`. Ein gelisteter Titel trägt `symbol`, `cusip`, `effective_start`, optional `effective_end`, `public_since`, `evidence_type: AUTHORITATIVE_COMMON_STOCK_SYMBOL_LIFECYCLE` und die Quellenbelege. Das Enddatum ist exklusiv.
- `YYYY-MM-DD-outcome.json` verwendet `purpose: OUTCOME`. Je Titel bindet es `symbol`, `cusip`, `start`, `end` und Quellen über die Haltedauer. `type: CONTINUOUS` führt die geprüfte `corporate_actions`-Antwort und gegebenenfalls geprüfte Split-Faktoren nach Ereignis-ID. `type: MERGER_CONSIDERATION` führt `effective_date`, `cash_usd`, `successor_ratio` und bei Aktiengegenleistung `successor_symbol` sowie `successor_cusip`. Das Feld `no_other_entitlements` bestätigt, dass die gebundene Gegenleistung vollständig ist. Der Starter prüft die Bindungen. Die fachliche Prüfung der Listing- und Kapitalmaßnahmenbelege geht dem Einreichen des jeweiligen Pakets voraus.

Das [Siegel](</G:/TraWalpResearch/import-artifacts/f01-advanced-holdout-v1/holdout_seal.json>) bindet zwölf Signale vom 31.12.2026 bis 30.11.2027. Der erste Renditehorizont endet planmäßig am 02.02.2027, der letzte am 30.12.2027. Die [Datenlückenliste](</G:/TraWalpResearch/import-artifacts/f01-advanced-holdout-v1/preflight.json>) gibt den aktuell geprüften Stand aus. Bei einer Abweichung vom versiegelten Kalender wird sie als Blocker behandelt.

## BT-HIST-2022 Nächste historische Backtests ab 2022

**Mindestumfang.** Die nächsten historischen Entwicklungsbacktests für Advanced und Champion F berücksichtigen das ganze Handelsjahr 2022. Jüngere Jahre dürfen es ergänzen. Ältere Jahre kommen hinzu, sobald ausreichend zeitpunktbezogene SEC-, Markt- und Wertpapierevidenz vorliegt. Vorlauf und spätere Zielkurse werden zusätzlich geladen. Der prospektive Holdout hat seinen eigenen versiegelten Kalender.

1. **Advanced.** Lege ein separates historisches Walk-forward-Fenster mit den zwölf Monatsschlüssen 2022 an. Für die ersten Auswertungsmonate verwende qualifizierte und bereits ausgereifte Trainingslabels aus der Zeit vor 2022. Beschaffe Zielkurse für den letzten Monatsschluss bis zum 01.02.2023. Verwende das eingefrorene Modell, das Cashflow-Ranking und dieselbe Kostenannahme für beide Portfolios. Binde je CIK die damals gültige Aktie und berücksichtige wirksame Übernahmen, Delistings und Symbolwechsel. Die Verfügbarkeit der Merkmale allein reicht für die Aufnahme ins handelbare Universum nicht aus.
2. **Champion F.** Plane die 251 XNYS-Sitzungen vom 03.01. bis 30.12.2022 als Entscheidungsfenster. Der Vorlauf von 320 Handelssitzungen beginnt am 28.09.2020. Binde SPY sowie stichtagsbezogene Aktienzahlen, historische SIC-Peergruppen und verwertbare Bewertungsdaten. Der Mehrtitel-Replay erfordert mindestens acht geeignete Unternehmen in derselben Peergruppe gemäß dem bestehenden Champion-Vertrag. Berichtige Deckungslücken mit belegten Quellen, bevor das jeweilige Fenster als auswertbar gilt.
3. **Abruf und Abnahme.** Verwende geeignete archivierte Originale und plane gezielt die fehlenden Segmente über Alpaca Basic. Führe für beide Strategien getrennt nach Jahr auf, welche Monate beziehungsweise Handelssitzungen auswertbar waren, welche fehlten und warum. Berichte 2022 als eigenen Ergebnisblock. Ein gemeinsamer Vergleich verwendet die belegte Schnittmenge der Zeitpunkte und Wertpapiere. Längere Läufe starten über einen sichtbaren PowerShell-Aufruf und bleiben bei 0 € externen Kosten.

**Geprüfter Startstand.** Die zwölf Monatsschlüsse 2022 liefern im erweiterten SEC-Modus je 25 bis 28 Emittenten mit allen drei Advanced-Merkmalen. An diesen Stichtagen fehlen qualifizierte Issuer-Shares für Champion F. Im geprüften Alpaca-History-Archiv haben MSFT und SPY je 241 von 251 Sitzungen des Jahres. Diese Abdeckung stammt aus dem Pilotfenster ab 18.01.2022. [Abdeckungsprüfung](</G:/TraWalpResearch/import-artifacts/f01-historical-backtest-2022-v1/preflight.json>)

### Ausführung und belegter Stand

```powershell
& 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -B 'G:\GitHub\TraWalp\scripts\run_f01_historical_2022.py'
```

Der Starter prüft historische SEC-Cover und 13F-Klassen, archiviert fehlende historische SIP-Kurse und Kapitalmaßnahmen über Alpaca Basic und rechnet den 2022er Entwicklungsvergleich mit dem Trainingsvorlauf ab Januar 2021. `--offline` verwendet ausschließlich die vorhandenen Originale. Geprüfte Fold-Dateien können erneut verwendet werden. Die Research-Artefakte enthalten Kurse, Einstiegs- und Ausstiegstage, Abdeckung und Datenlücken.

Advanced hat zwölf gepaarte 2022er Auswertungen. Beim ersten Monatsschluss waren elf Trainingsmonate aus 2021 ausgereift. Der Durchschnitt pro 21-Sitzungs-Periode beträgt netto −1,31 % für Ridge und −0,14 % für das Cashflow-Ranking. Beide Varianten verwenden fünf gleich gewichtete Titel und je 5 Basispunkte Kosten für Kauf und Verkauf. Die Ergebnisse beziehen sich auf die dokumentierte SEC-Kohorte und sind keine kumulierte Jahresrendite. [Entwicklungsbericht](</G:/TraWalpResearch/import-artifacts/f01-historical-backtest-2022-v1/61988504b4202e4c17019b0fd7139a9b390ab8b808d6e5e641545df82ae377b2/result.json>)

Champion F bleibt im 2022er Preflight. Der publizierte Reader liefert an allen 251 geprüften Handelssitzungen null zugelassene Issuer-Shares. Für die fachliche Aufarbeitung stehen 1.259 zurückgestellte Beobachtungen aus 196 im Jahr 2022 eingereichten Filings bereit, darunter 596 mit offenen Klassen- oder Messnachweisen. Historische SIC-Peergruppen und das gemeinsame Marktfenster bleiben zu qualifizieren. [Prüfliste Aktienzahlen](</G:/TraWalpResearch/import-artifacts/f01-historical-backtest-2022-v1/champion-shares-review-queue.json>)

## BT-05 Champion-F-SIC-Prüfung 2022 und Backtests 2021–2026

**Codex-Auftrag.** Bereite für Champion F und Advanced historische Backtests für die Kalenderjahre **2021 bis einschließlich 2026** vor und führe sie für die belegten Zeiträume aus. Der erste Schritt ist die Prüfung, ob der publizierte SEC-Research-Bestand an gemeinsamen Stichtagen im vollständigen Handelsjahr 2022 mindestens acht geeignete Emittenten in derselben historischen SIC-Peergruppe für `F/configured/C1` hergibt. Nutze dafür alle 251 XNYS-Entscheidungsschlüsse vom 03.01. bis 30.12.2022. Arbeite zunächst mit der gebundenen 50er-Kohorte und der bestehenden Champion-F-Konfiguration. [Champion-F-Vertrag](f01_task100_sec_rebaseline.md) · [Prüfliste Aktienzahlen](</G:/TraWalpResearch/import-artifacts/f01-historical-backtest-2022-v1/champion-shares-review-queue.json>)

1. **Historische SIC-Evidenz binden.** Verwende datierte SEC-Originale oder Einreichungsheader mit damals verfügbarem SIC-Code und prüfe CIK, Aktienklasse und damaliges Listing. Dokumentiere je Zuordnung SIC-Code, Quelle, SHA-256, Veröffentlichungszeit und belegten Gültigkeitsbereich. Markiere zeitliche Lücken, Widersprüche und fehlende Codes als offen. Nutze die bestehende Auswahlregel für vier-, drei- und zweistellige SIC-Präfixe. Zähle pro Gruppe und Entscheidungsschluss gleichzeitig belegte Emittenten und verwende je Emittent höchstens eine geeignete Aktienklasse. [Peerlogik](../src/trading_system/fundamentals/peers.py)
2. **Abdeckung von Bewertungseignung trennen.** Weise je Gruppe und Stichtag die Zahl der zeitpunktbezogen zugeordneten Titel, die vorläufige Abdeckung der Pflichtmerkmale und die tatsächlich verwertbaren Bewertungsinputs aus. Berichte `strict` und `expanded-research` getrennt. Prüfe für die stärksten Gruppen die Länge zusammenhängender Fenster und dokumentiere die Ausschlüsse. Ein SIC-Treffer allein bestätigt weder qualifizierte Issuer-Shares noch eine berechenbare Bewertung.
3. **Auf Basis der Zählung weiterarbeiten.**
   - Gibt es mindestens acht gleichzeitig potenziell geeignete Kandidaten in einer Gruppe, qualifiziere für genau diese Gruppe die damaligen Issuer-Shares und den für den gewählten Start nötigen Kursvorlauf einschließlich SPY. Prüfe die gemeinsame Kapitalmaßnahmen- und Preisbasis der Kurse, Aktienzahlen und EPS. Führe danach den bestehenden Champion-F-Preflight aus und melde das tatsächlich belegte Fenster. Für einen Start am 03.01.2022 beginnt der geplante Kursvorlauf am 28.09.2020.
   - Sind die belegten Gruppen zu klein, liefere je aussichtsreicher Gruppe die fehlende Zahl geeigneter Emittenten und eine nach historischen Quellen begründete Liste für den SEC-Research-Ausbau. Beginne mit den aussichtsreichsten belegten Kandidaten, ehe breitere Kursabrufe geplant werden.
   - Kann die Acht-Titel-Frage wegen fehlender historischer SIC- oder Listing-Belege noch nicht entschieden werden, liefere zuerst die konkreten Nachweislücken. Weise diese Fälle getrennt von belegten zu kleinen Gruppen aus.

4. **Backtests 2021–2026 aufbauen.** Führe je Kalenderjahr separat Entscheidungsabdeckung, Ergebnisse, Vergleichsmaßstab, simulierte Handelskosten und konkrete Lücken auf. Champion F verwendet die unveränderte Konfiguration, SPY und einen vollständig belegten Kursvorlauf. Für einen Start am 04.01.2021 beginnt der nach Projektkonvention geplante 320-Sitzungen-Vorlauf am 27.09.2019. Advanced nutzt das bestehende Ridge-Modell und das Cashflow-Ranking. Qualifiziere ausreichend Trainingsdaten aus der Zeit vor 2021, damit 2021 als Auswertungsjahr dienen kann. In jedem Fold sind nur vor dem Signal ausgereifte Trainingsrenditen erlaubt. Verwende vorhandene SEC- und Kursoriginale erneut, bestätige historische Mitgliedschaften je Stichtag und weise nur für einen gemeinsamen Vergleich belegte Schnittmengen aus.
5. **2026 sauber abschließen.** Weise bis zur vollständigen Datenverfügbarkeit einen Teilstand mit letztem geprüftem Datum aus. Champion F berichtet Entwicklungs- und Holdout-Abschnitte rund um den 12.08.2026 getrennt. Der Advanced-Stichtag 31.12.2026 gehört zur versiegelten prospektiven Auswertung. Übernimm sein Ergebnis nach Ablauf des festgelegten 21-Sitzungs-Horizonts als separaten Teil des Jahresberichts. Verwende es weder zur Modellauswahl noch zur nachträglichen Änderung von Testzeitraum oder Rangfolge. [Versiegelter Advanced-Holdout](#bt-032-advanced-holdout-mit-historisch-handelbarem-universum)

**Abnahme.** Ein maschinenlesbarer SIC-Bericht mit Quellenbindung, Gruppengrößen je Stichtag und einer klaren Entscheidung zwischen gezielter Qualifikation, Bestandsausbau und weiterer Quellenprüfung. Für jede Strategie und jedes Jahr 2021 bis 2026 folgt ein eigener Ergebnis- oder Blockerbericht. Bestehende Originale und genehmigte Research-Publikationen dienen als Quellen. Größere Abrufe laufen über einen sichtbaren PowerShell-Aufruf und bleiben bei 0 € externen Kosten. Der Arbeitsumfang umfasst historische Research-Daten und Backtests.

### Ausführung und belegter Stand BT-05

```powershell
& 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -B 'G:\GitHub\TraWalp\scripts\run_f01_bt05_sic.py'
```

`--offline` verwendet die bereits archivierten Eingänge. Der Starter prüft historische SEC-SIC-Belege je Entscheidungsschluss, wertet Listing-Cover und vorläufige SEC-Pflichtinputs aus und ergänzt bei einer Zielgruppe nur fehlende historische SIP-Kurse. Er gibt die Jahresberichte 2021–2026 anhand der belegten Zeiträume aus.

SIC 7372 zählt ATVI, MSFT, CTXS, ANSS, ORCL, SPLK, DOMO und SAIL in 155 aufeinanderfolgenden Sitzungen vom 03.01. bis 15.08.2022. Für die Gruppe und SPY sind je 474 SIP-Tageskurse einschließlich Vorlauf vom 28.09.2020 vorhanden. In diesem Fenster fehlen im veröffentlichten SEC-Reader positive EPS, qualifizierte Aktienzahlen und die nötigen Bewertungsgrößen. Für alle acht Titel liegen separat gehashte DEI-Cover-Fundstellen vor. Der native Aktienzahl-Audit konnte in der Codex-Sitzung die Archivpfade der Shards wegen `WinError 5` nicht erneut prüfen. Der reguläre Champion-F-Preflight meldet `NOT_EXECUTED`. [SIC-Bericht](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/sic-census.json>) · [Kursabdeckung](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/target-market-coverage.json>) · [Aktienzahl-Fundstellen](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/target-share-cover-witnesses.json>)

Advanced hat im ergänzenden Entwicklungslauf acht gepaarte 2024er Monate, zwölf 2025er Monate und Januar 2026 ausgewertet. Das Training kombiniert bereits ausgereifte Labels passender Aktienklassen aus 2021–2022 mit verfügbaren späteren Labels. Trainingsrenditen aus 2023 fehlen. Der frühere 2022er Vergleich bleibt als eigene Auswertung erhalten. Die Jahresdateien weisen offene Monate und die abweichenden Trainingsbestände ausdrücklich aus. [Ergänzender Advanced-Lauf](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/advanced-additional-replay.json>)

## BT-06 Champion-F-Bewertung für SIC 7372 qualifizieren

**Codex-Auftrag.** Qualifiziere mindestens einen gemeinsamen historischen Entscheidungsschluss für `F/configured/C1` mit **ATVI, MSFT, CTXS, ANSS, ORCL, SPLK, DOMO und SAIL**. Verwende das belegte SIC-7372-Fenster vom 03.01. bis 15.08.2022 und den vorhandenen SIP-Kursbestand einschließlich Vorlauf und SPY. Wähle den ersten Stichtag mit vollständig belegten Pflichtinputs und nutze für die Auswahl nur die Datenabdeckung. [SIC-Bericht](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/sic-census.json>) · [Kursabdeckung](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/target-market-coverage.json>)

1. **Aktienzahlen und Bewertungsinputs aus SEC-Originalen prüfen.** Beginne mit den acht gebundenen Cover-Fundstellen. Binde je Emittent Messdatum, SEC-Acceptance, originale Aktienklasse, Einheiten und den Umfang aller wirtschaftlich relevanten Stammaktien. Prüfe bei mehreren Klassen getrennt, welche Stückzahlen zur Marktkapitalisierung beitragen. Verwende die zum Entscheidungsschluss verfügbaren EPS-, Cashflow-, Cash-, Schulden- und operativen Ergebnisdaten nach den bestehenden Champion-Regeln. Protokolliere fehlende Werte und die konkrete Quelle oder Freigabe, die noch gebraucht wird. Ersetze Aktienzahlen nicht durch gewichtete Periodendurchschnitte. Wenn die Windows-Pfadprüfung den historischen Shard blockiert, verwende separat verifizierte Originale und den vorgesehenen Research-Aufnahmepfad. [Aktienzahl-Fundstellen](</G:/TraWalpResearch/import-artifacts/f01-bt05-sic-2022-v1/target-share-cover-witnesses.json>) · [Issuer-Shares-Vertrag](f01_task1004_issuer_shares_evidence.md)
2. **Kurs- und Fundamentalbasis zusammenführen.** Binde historische Security-Identität, Kapitalmaßnahmen und den gemeinsamen Adjustierungsmaßstab für Kurse, EPS und Aktienzahlen. Verwende die archivierten SIP-Tageskurse erneut. Lade nur konkret belegte Lücken über Alpaca Basic nach. Lege neue geprüfte Daten in einem getrennten Research-Artefakt ab und dokumentiere die Bindungen bis zu den Originalquellen.
3. **Den unveränderten Champion-F-Preflight ausführen.** Berichte für `strict` und `expanded-research` je Stichtag die Zahl tatsächlich bewertbarer Titel und die Voraussetzungen, die fehlen. Wenn der Preflight ein gemeinsames Fenster bestätigt, erweitere es innerhalb von 2022 und führe den ersten belegten Mehrtitel-Backtest aus. Wenn weniger als acht Titel bewertbar bleiben, liefere je Titel den Blocker und die kleinste gezielte Nachlieferung. Prüfe gegebenenfalls historische Ersatzkandidaten derselben SIC-Gruppe nach denselben Regeln.

**Abnahme.** Ein gebundener Research-Datensatz mit mindestens einem bewertbaren gemeinsamen Entscheidungsschluss und einem Champion-F-Preflight oder ein nachvollziehbarer Blockerbericht für alle acht Titel. Der vollständige Zielzeitraum bleibt 2021–2026. Bündele längere Läufe in einem sichtbaren PowerShell-Aufruf und verwende ausschließlich kostenfreie Quellen. [Champion-F-Vertrag](f01_task100_sec_rebaseline.md)

**Lokaler Prüflauf.** Der Starter verwendet die Originalarchive und wiederverwendet den bereits archivierten SIP/raw-Abruf für den 03.01.2022. Die Tagesprüfung und der native Champion-Preflight gehören zum selben Lauf. [BT-06-Bericht](</G:/TraWalpResearch/import-artifacts/f01-bt06-valuation-2022-v1/report.md>)

```powershell
& 'G:\GitHub\TraWalp\.venv\Scripts\python.exe' -B 'G:\GitHub\TraWalp\scripts\run_f01_bt06.py' --fetch-anchor-raw
```

## BT-07 · Erstes belegtes Champion-F-Backtestfenster 2022

**Codex-Auftrag.** Ermittle innerhalb der 251 XNYS-Entscheidungsschlüsse 2022 das erste vollständig belegte Mehrtitel-Fenster für die unveränderte Strategie `F/configured/C1` und führe nur bei bestandenem Preflight einen historischen Research-Backtest aus. BT-06 fand für die feste SIC-7372-Achtergruppe an allen 155 gemeinsamen Sitzungen null bewertbare Titel. Positive operative TTM-Cashflows von SPLK und SAIL überschneiden sich nicht. Prüfe deshalb zuerst Adobe und Salesforce als historische Erweiterungskandidaten und bestimme die Peergruppe je Stichtag neu. Der spätere Gesamtzielraum bleibt 2021–2026. [BT-06-Befund](</G:/TraWalpResearch/import-artifacts/f01-bt06-valuation-2022-v1/report.md>) · [Champion-Vertrag](f01_task100_sec_rebaseline.md)

1. **Eingänge und Auswahl binden.** Lies den aktuellen Git- und SEC-Checkpoint sowie BT-05/BT-06, den Task-10.0.4-Aktienzahlnachweis und die vorhandenen SIP-Originale. Prüfe für Adobe und Salesforce historische SIC-Zuordnung, Börsennotierung, Aktienklasse und zulässige Zeitintervalle. Erweitere die Kandidatenliste nur anhand historischer, vor dem jeweiligen Schluss verfügbarer Belege; verwende keine späteren Renditen zur Auswahl. Die feste 50er-Kohorte ist keine belegte survivorship-freie Grundgesamtheit.
2. **Pflichtinputs gezielt qualifizieren.** Erstelle für jeden Kandidaten und jeden relevanten Stichtag eine prüfbare Matrix aus SEC-Acceptance, Issuer-Shares einschließlich aller wirtschaftlichen Common-Klassen, TTM-OCF, EPS, EBIT/EBITDA, Cash, Schulden und den tatsächlich benötigten Bewertungsgrößen. Wende die bestehenden Zulassungs- und PIT-Regeln an. Kläre die gemeinsame Basis für Kurs, EPS und Aktienzahlen sowie Listing-, Exit-, Split- und Dividendenereignisse. Verwende archivierte SIP-Kurse und SPY erneut; frage über Alpaca Basic nur konkret nachgewiesene Kurslücken ab. Kostenpflichtige Dienste und Abo-Upgrades sind ausgeschlossen. Ein `WinError 5` bei Originalshards ist ein Zugriffsblocker und keine fachliche Zulassung.
3. **Zuerst den unveränderten Preflight ausführen.** Berichte für `strict` und `expanded-research` je Entscheidungsschluss die historische Peerzahl, die Zahl vollständig bewertbarer Titel und jeden fehlenden Pflichtinput. Wähle das erste zusammenhängende Fenster mit dem vom Champion-Vertrag verlangten Peerumfang, gebundenen Securities, 320-Sitzungen-Vorlauf und vollständigem SPY-Vergleich. Falls kein Fenster die Gates erfüllt, stoppe mit `BLOCKED_NO_QUALIFIED_WINDOW` und liefere eine priorisierte, issuerbezogene Nachlieferungsliste; simuliere keine Ersatzwerte.
4. **Backtest nur nach bestandenem Gate.** Starte den bestehenden Champion-F-Research-Runner mit unveränderter Konfiguration und einem gehashten Markt-/Security-Manifest. Publiziere Start und Ende, Sessions, handelbare Securities, Positionen, Trades, Equity, Kostenannahmen, SPY-Vergleich und Daten-/Code-Hashes getrennt für beide Qualitätsmodi. Trenne technische Ausführbarkeit von Aussagekraft: Die auf die 50er-Kohorte beschränkte Stichprobe belegt keine allgemeine historische Performance. Verwende das Ergebnis nicht für Parameterwahl, Paper Trading oder operative Aktivierung.

**Ausführung und Abnahme.** Implementiere bei Bedarf einen wiederaufnehmbaren Offline-Starter für längere lokale Arbeit und liefere dafür genau **einen sichtbaren PowerShell-Aufruf** ohne verstecktes Fenster. `git diff --check` und gezielte Prüfungen des neuen Pfads genügen; keine großflächige Testsuite ohne konkreten Anlass. Ergebnis ist entweder `BACKTEST_EXECUTED` mit gebundenem Preflight und auswertbarem Bericht oder `BLOCKED_NO_QUALIFIED_WINDOW` mit einer konkreten Lückenmatrix. Aktualisiere den Projektstand gemäß AGENTS.md. Verändere keine historischen Manifeste, Audit-Seals, Fingerprints oder Originalshards.
