"""Code-inspection conclusions for the frozen Champion F configuration."""

# Each row binds the business role to the actual reader and input contract.
FEATURES = (
    (
        "issuer_identity_and_universe",
        "REQUIRED",
        "SEC company identity, tradable universe",
        "Database / LocalInputs and Screener",
        "CIK, symbol, SIC, tradability",
        "CIK resolution and identity quarantine forward; historical universe depends on fixture",
        "Company/market membership, financial/REIT exclusions and peer SIC groups",
        "Conflicting identities quarantined forward; missing SIC impairs peer coverage",
        "Wider SIC group when sufficient peers; no CIK fallback on conflict",
    ),
    (
        "market_observation_history_and_liquidity",
        "REQUIRED",
        "Local daily OHLCV",
        "Database / LocalInputs (qualified SIP view)",
        "OHLCV and session/coverage evidence",
        "Completed market session; forward proves current observation and required history",
        "Price, minimum history, 20-day dollar volume, market cap and peer membership",
        "Reject observed hard failures; unresolved potentially eligible rows block forward ranking",
        "Historical compatibility mode is separately scoped; no current snapshot override",
    ),
    (
        "market_cap_and_shares",
        "REQUIRED",
        "SEC shares and local close",
        "shares_outstanding_as_of / calculate_fundamental_metrics",
        "Positive shares and USD cap",
        "Filed and measurement <= session; both <=460 days old",
        "Market-cap gate and peer membership; cap also enters EV and FCF yield",
        "Unknown cap; legacy excludes; forward distinguishes an observed small cap from unknown",
        "Recent DEI preferred over GAAP on otherwise equivalent observations",
    ),
    (
        "ocf_positive",
        "REQUIRED",
        "SEC operating cash flow",
        "build_ttm / calculate_fundamental_metrics",
        "Decimal quarterly cash flows; bool or None",
        "Four aligned quarters, filed date; no maximum age documented by this selector",
        "Hard gate and quality score",
        "Unknown unresolved forward; observed zero/negative fails",
        "Exact quarter, compatible YTD differences and fiscal-year residual",
    ),
    (
        "quality_revenue_growth",
        "OPTIONAL",
        "SEC revenue",
        "build_ttm / score_quality",
        "Decimal flow to float growth",
        "Current/prior same seasonal window; legacy filed-date only",
        "Quality and peer percentile",
        "Factor omitted subject to overall minimum; peers can also change",
        "Existing concept normalization and absolute curve when peers unavailable",
    ),
    (
        "quality_eps_growth",
        "OPTIONAL",
        "SEC diluted EPS",
        "build_ttm / score_quality",
        "Decimal per-share flow to float growth",
        "Current/prior seasonal window; nonpositive bases unavailable",
        "Quality and peer percentile",
        "Factor omitted subject to overall minimum",
        "Absolute curve without peer evidence",
    ),
    (
        "quality_ocf_growth",
        "OPTIONAL",
        "SEC operating cash flow",
        "build_ttm / score_quality",
        "Decimal TTM to float growth",
        "Current/prior seasonal window; OCF positivity is a separate hard gate",
        "Quality and peer percentile",
        "Known positive OCF with neither growth score gives 50",
        "Absolute and/or peer growth score when present",
    ),
    (
        "quality_operating_margin",
        "OPTIONAL",
        "SEC operating income and revenue",
        "build_ttm / calculate_fundamental_metrics / score_quality",
        "Decimal flows to float ratio",
        "Legacy selected TTM inputs; no E.11 scope receipt check",
        "Quality and peer percentile",
        "Factor omitted subject to overall minimum",
        "Absolute curve without peer evidence",
    ),
    (
        "quality_roic",
        "OPTIONAL",
        "SEC operating income, net income, tax, cash, debt and equity",
        "calculate_fundamental_metrics / balance_sheet_as_of",
        "Float ratio",
        "Current/prior invested capital; prior cutoff uses latest balance end minus 300 days",
        "Quality and peer percentile",
        "Factor omitted and weight redistributed",
        "Legacy ROIC formula only; no E.12 special rule",
    ),
    (
        "quality_debt_to_ebitda",
        "OPTIONAL",
        "SEC debt, operating and non-operating TTM components",
        "debt_as_of / build_ttm / score_quality",
        "Decimal balance/flows to float ratio",
        "Partial debt withheld; components match end; legacy filed-day revision resolution",
        "Quality and peer percentile",
        "Factor omitted for unknown debt or unavailable denominator",
        "Direct debt or aligned current/noncurrent; aligned operating or net-income EBITDA path",
    ),
    (
        "valuation_relative_pe",
        "OPTIONAL",
        "Local close, SEC diluted EPS and peer P/E",
        "calculate_fundamental_metrics / score_valuation",
        "Float positive multiple and median",
        "Local close and TTM EPS; positive denominator",
        "Valuation",
        "Factor omitted without usable input/median",
        "No absolute P/E substitute",
    ),
    (
        "valuation_relative_ev",
        "OPTIONAL",
        "SEC debt, cash, earnings components, market cap, peers",
        "calculate_fundamental_metrics / score_valuation",
        "Decimal EV to float relative multiple",
        "EV requires known cash and debt; TTM denominator and appropriate peer median",
        "Valuation",
        "Missing EV denominator or median may change used definition",
        "EV/EBIT when relative EV/EBITDA is unavailable; same factor weight",
    ),
    (
        "valuation_fcf_yield",
        "OPTIONAL",
        "SEC OCF and CapEx, market cap and peers",
        "build_ttm / calculate_fundamental_metrics / score_valuation",
        "Decimal flows to float yield",
        "OCF and CapEx TTM ends match; legacy CapEx mapping",
        "Valuation and peer percentile",
        "Unavailable if component/market cap missing",
        "No E.12 bridge in active scoring",
    ),
    (
        "balance_date_anchor",
        "OPTIONAL",
        "Selected balance facts including assets and liabilities",
        "balance_sheet_as_of / analyze_fundamentals",
        "Instant period date",
        "Legacy uses latest selected balance end to anchor prior year search",
        "Indirect ROIC dependence",
        "Another selected balance end can move prior cutoff",
        "Total/current assets and current liabilities carry no standalone F score weight",
    ),
    (
        "quality_and_valuation_aggregates",
        "REQUIRED",
        "ScreenReport",
        "score_quality / score_valuation / evaluate_variant_entry",
        "Float 0–100",
        "Legacy available-factor rules Q>=4/6, V>=2/3 and positive available weight",
        "Frozen Q>=70 and V>=60; weighted F rank (0.4:0.3); symbol tie-break",
        "Unavailable aggregate blocks candidate or unresolved forward cross-section",
        "Redistribution among available factors is the existing contract",
    ),
    (
        "technical_entry",
        "REQUIRED",
        "Local OHLCV",
        "TechnicalSnapshot / evaluate_strategy_gate",
        "Price, averages, booleans and ratios",
        "Close/session and required history",
        "Near 52-week high, positive momentum126, above SMA50/200 and rising SMA20",
        "Unavailable gate blocks F entry; unresolved forward",
        "No replacement by RSI, gap, relative volume or short-term momentum",
    ),
    (
        "execution_and_portfolio",
        "REQUIRED",
        "Market bars, capital, portfolio and prior intents",
        "BacktestEngine / Shadow preflight, risk and verifier",
        "Prices, ATR, budgets, dates, positions",
        "T+1 open and valid observations; strict dependencies and control gates forward",
        "ATR14 for selected intent; cash, exposure, rank/capacity, stops, targets and max holding",
        "New intent blocked if selected ATR unavailable; separate held/pending integrity policy",
        "Frozen F/configured/C1, one slot; Policy B applies only to allowed management paths",
    ),
    (
        "generic_total_opportunity_and_timing",
        "DIAGNOSTIC",
        "Generic screener",
        "Screener / evaluate_variant_entry",
        "Optional scores",
        "Generic screen is computed using its own components",
        "No F entry weight or generic total gate",
        "Does not change F through these scores",
        "Technical inputs can independently enter the F technical gates",
    ),
)


def feature_requirements():
    keys = (
        "name",
        "classification",
        "source",
        "reader",
        "type",
        "pit_and_freshness",
        "score_filter_and_decision",
        "missing_behavior",
        "fallback",
    )
    return [
        dict(zip(keys, row, strict=True))
        | {
            "accounting_requirement": (
                "Active legacy normalized concept/metric contract; no E.11/E.13 proof is consumed"
                if "SEC " in row[2] and row[0] != "issuer_identity_and_universe"
                else "No independent Accounting admission at this boundary"
            )
        }
        for row in FEATURES
    ]


DEPENDENCY = {
    "champion": "F/configured/C1",
    "economic_chain": [
        {
            "source": "SEC issuer identity + normalized Company Facts + local market observations",
            "consumer": "Screener._prepare via Database or read-only LocalInputs",
        },
        {
            "source": "Filed-date facts and period/unit-specific legacy selectors",
            "consumer": "TTM/balance, market cap and FundamentalMetrics",
        },
        {
            "source": "Base-eligible universe participants with usable fundamentals",
            "consumer": "SIC peer groups, medians and percentiles before final F gates",
        },
        {
            "source": "Quality, valuation, hard reasons and technical snapshot",
            "consumer": "evaluate_variant_entry, champion_ranking and BacktestEngine._entry_orders",
        },
        {
            "source": "Ranked candidates and authorized prior intents",
            "consumer": "T+1, ATR sizing, capacity, risk controls, exits, positions and PnL",
        },
    ],
    "historical": "HistoricalScreenSource -> Screener (no snapshots) -> date filter by ticker; "
    "historical universe/data-integrity contract is independently scoped",
    "forward": "screen_champion / Shadow -> LocalInputs read-only snapshot -> current CIK, "
    "legacy fundamental_facts or enabled A-V1 forward_occ_v1 -> date filter -> "
    "history coverage and qualified_forward_screen before executable intents",
    "observation": "Observation publishes diagnostics; Economic Policy B can manage existing "
    "positions and independently qualified pending intents on ranking-only gaps. "
    "It cannot emit a new signal from an unresolved cross-section.",
    "journal": "Mode, verification, hash chain, chronology, market and CC-01 controls remain "
    "independent of Accounting. No audit output is a journal event or broker input.",
    "accounting": "E.11 receipts, E.12 reviewed fallbacks and E.13 strict as-of reader, "
    "plus Tasks 9.8/9.8.1 research classifications, are separate evidence.",
    "inventory_scope": "Decision-relevant boundaries and underlying factors for the pinned "
    "configuration. Explicit availability checks establish optional factors.",
}

CHANGES = (
    (
        "exact_pit_cutoff",
        "PIT_RISK",
        "PIT_UNVERIFIED / CONFLICTING",
        "Compare candidate decisions at the actual exchange close with accession-bound, aware "
        "SEC acceptance and reviewed revision lineage. Keep forward freshness and security gates "
        "independent. Validate local overlap against the current Champion first.",
    ),
    (
        "available_factor_weights",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "PARTIAL / MISSING",
        "Test a predeclared common-factor or abstention policy in isolation. Compare ranks, "
        "eligible sets, trade deltas and exposure by observed missingness before any adoption.",
    ),
    (
        "legacy_scope_and_freshness",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "STALE / INVALID_UNIT / INVALID_PERIOD / UNQUALIFIED",
        "Evaluate metric-specific period, currency, scope and age guards against bound originals. "
        "Measure removed source and peer rows; require separate strategy approval.",
    ),
    (
        "nonfinite_peer_population",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "INVALID_NUMERIC",
        "Evaluate finite-only peer vectors/multiples and explicit EV-fallback semantics. "
        "Compare effects on other issuers as well as on the invalid observation.",
    ),
)


CASES = (
    (
        "MISSING",
        "NO_ISSUE",
        "OCF absent",
        "Legacy eliminates the issuer on the positive-OCF gate. Forward blocks ranking when "
        "the issuer remains potentially eligible.",
    ),
    (
        "NULL",
        "NO_ISSUE",
        "OCF explicitly None",
        "The TTM model represents absent and null OCF identically; both stay unknown.",
    ),
    (
        "ZERO",
        "NO_ISSUE",
        "Attested numeric OCF zero",
        "The 0.0 factor and deterministic gate rejection are distinct from unknown.",
    ),
    (
        "STALE",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "Shares versus OCF",
        "Stale shares are rejected; an old valid four-quarter OCF window can still be scored.",
    ),
    (
        "UNQUALIFIED",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "Legacy/direct versus E.13",
        "Legacy accepts normalized facts without exact original witnesses; E.13 requires them.",
    ),
    (
        "PIT_UNVERIFIED",
        "PIT_RISK",
        "After-close acceptance on the filed date",
        "Both active read paths expose the value by date; E.13 withholds it at close.",
    ),
    (
        "CONFLICTING",
        "PIT_RISK",
        "Later amendment with different value",
        "Legacy selects the latest filed observation; E.13 requires a proven revision link.",
    ),
    (
        "PARTIAL",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "Optional ROIC and multiple missing factors",
        "One absent factor can promote the issuer. Multiple missing factors may prevent a score; "
        "forward then blocks the unresolved cross-section. Partial debt itself remains unknown.",
    ),
    (
        "INVALID_UNIT",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "EUR flow/cash, wrong share unit",
        "Selected legacy cash and TTM flow do not enforce USD throughout; shares enforce shares.",
    ),
    (
        "INVALID_PERIOD",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "Duration and future-end cash",
        "The legacy cash selector trusts normalized inputs and can use both malformed inputs.",
    ),
    (
        "INVALID_NUMERIC",
        "ECONOMIC_BEHAVIOR_CHANGE_REQUIRED",
        "Nonfinite decimal/derived input",
        "Source Decimal rejects NaN and infinity; local factors withhold nonfinite scores, "
        "with fallback possible. Infinity in the peer vector can change other issuers' scores.",
    ),
)


def markdown(status, score, numeric, pit, execution, regression, research):
    complete = score["complete"]
    missing = score["optional_roic_missing"]
    legacy = pit["legacy"]["legacy_database"]
    first_order = execution["complete"][0]["symbol"] if execution["complete"] else "keine"
    second_order = execution["missing_roic"][0]["symbol"] if execution["missing_roic"] else "keine"
    details = f"""# Champion F Missing-Data Audit · Task 9.8.2

**{status}** · `PIT_RISK` und wirtschaftlich relevante Befunde

## Entscheidungsweg

SEC Company Facts und lokale Daily-Bars speisen den Screener. Er bildet TTM- und
Bilanzwerte, prüft Universum, Identität, Kurs, Marktkapitalisierung und Liquidität und
berechnet vor den abschließenden F-Gates SIC-Peerwerte. F konsumiert den Screening-Report
mit Hard-Fail-Gründen, technischem Snapshot, Quality und Valuation. Mit diesem Config-Pin
gelten mindestens 70 Quality und 60 Valuation. Die Rangfolge verwendet die Gewichte
0,4 und 0,3, bei Gleichstand entscheidet das Symbol. Opportunity, Timing und der generische
Total-Score tragen kein F-Ranggewicht. Technische Gates verlangen Nähe zum 52-Wochen-Hoch,
positives 126-Tage-Momentum, Kurs über SMA50/200 und steigenden SMA20. Der Simulator
prüft belegte Ausführungseingaben, ATR14, verfügbaren Platz und Risikobudget und füllt
am nächsten Open unter dem bisherigen Kostenmodell.

Zwingend sind insbesondere positive TTM-OCF, der Marktkapitalisierungsnachweis aus
Aktienzahl und Kurs, die zwei Score-Aggregate sowie Markt- und Ausführungsevidenz.
Einzelfaktoren dürfen unter der bestehenden 4/6- und 2/3-Regel fehlen. Das umfasst
Umsatz-, EPS- und OCF-Wachstum, operative Marge, ROIC, Debt/EBITDA, relatives P/E,
relatives EV/EBITDA und FCF Yield. Assets und bestimmte weitere Bilanzbestände können
über den Bilanzstichtag indirekt den ROIC beeinflussen. Die Einzelabhängigkeiten
stehen in `feature_requirements.json`.

## Gemessene Befunde

- `PIT_RISK`. Um 21:00 UTC erscheint in beiden aktiven Readern bereits der
  Debt-Wert {legacy["at_close_before_acceptance"]}. E.13 liefert ihn ab 22:00 UTC.
  Das spätere Amendment setzt den Wert bei belegter Revision auf 25 und bleibt
  ohne Link widersprüchlich. In einer zweiten Probe erfüllt ein am Filed-Tag
  vorzeitig sichtbarer OCF den Hard-Filter. Beim Acceptance-Cutoff wird
  derselbe Kandidat erst nach Veröffentlichung zulässig.
- `ECONOMIC_BEHAVIOR_CHANGE_REQUIRED`. Ein fehlender ROIC verschiebt die
  vorhandenen Gewichte. Quality steigt von {complete["quality"]:.1f} auf
  {missing["quality"]:.1f}. Erster Rang und simulierte Position wechseln von
  {first_order} zu {second_order}.
- `ECONOMIC_BEHAVIOR_CHANGE_REQUIRED`. Die Aktienzahl scheitert an der
  Altersprüfung. Ein alter USD-OCF ergibt weiter {numeric["stale_usd_ocf_ttm"]}.
  Ein EUR-Duration-Fact liefert dem Legacy-Selektor Cash
  {numeric["legacy_cash_with_eur_duration"]}. Ein konstruierter Cash-Fact mit
  zukünftigem Periodenende bleibt sichtbar.
- `ECONOMIC_BEHAVIOR_CHANGE_REQUIRED`. Infinity im Peer-Vektor verändert den
  Rangprozentsatz eines gültigen Peers von {numeric["clean_peer_percentile"]} auf
  {numeric["peer_percentile_with_infinity"]}. Roh-Decimals mit NaN oder Infinity
  werden abgewiesen.
- `NO_ISSUE`. Belegte OCF-Null ergibt False und eine deterministische Ablehnung.
  Fehlend und explizit leer bleiben unbekannt. Ist der Kandidat weiterhin
  rangrelevant, sperrt Forward die Rangliste.
- `DIAGNOSTIC_ONLY`. Policy B kann bestehende Positionen und bereits unabhängig
  freigegebene Pending-Intents weiter verwalten. Observation bleibt diagnostisch.
- `INSUFFICIENT_EVIDENCE`. Die Proben belegen das Verhalten ihrer Eingaben.
  Häufigkeit und Renditeeffekt über den historischen Bestand wurden nicht gemessen.

Der Legacy-Fallback kann bei fehlendem relativem EV/EBITDA auf relatives EV/EBIT
wechseln. Bekannte positive OCF kann einen Quality-Faktor von 50 erhalten, wenn
kein Wachstum berechenbar ist. Unvollständige Schuldkomponenten liefern keinen
Total-Debt-Wert. Mehrere gleichzeitig fehlende Faktoren können Quality und
Valuation unberechenbar machen. Diese Befunde verwenden die bestehende Policy.

## Historische und fachliche Grenzen

Historische Signale werden für den letzten verfügbaren Bar-Tag berechnet. Forward
liest einen konsistenten, CIK-gebundenen lokalen Snapshot und prüft die SIP-Historie.
Seine Fundamentaldaten kommen je nach aktiviertem Zustand aus dem Legacy-Bestand
oder A-V1. Beide Pfade nutzen den Filed-Tag. Ein Signal kann daher vor dem
belegten Veröffentlichungszeitpunkt entstehen, auch wenn die geplante T+1-Ausführung
später liegt. Die Probe belegt diesen Signalpfad; ein tatsächlicher historischer
Fill vor Veröffentlichung wurde nicht bestimmt. Spätere Filing-Tage bleiben
bis zu ihrem Datum ausgeblendet. Tagesauflösung bietet innerhalb eines Tages
keinen revisions- oder acceptancegenauen Schutz. Historische Markt-, Security-
und Inception-Eignung werden durch SEC-Timing allein ebenfalls nicht belegt.

E.11 bindet formelle Accounting-Evidenz, E.12 begrenzt explizite Fallbacks und
E.13 liest passende Originale zur belegten Zeit. Die Task-9.8/9.8.1-Labels
können als lesende Diagnostik an Accession, Konzept, Kontext und Zeit gebunden
werden. Research-Regelwerte und numerische Kandidaten bleiben eigenständige
Evidenzstufen. Dieser Audit veröffentlicht keine Admissions oder Handelsfreigaben.
Task 9.8.1 meldet `{research["task981"]["status"]}`, der archivierte E.13-Beleg
`{research["E13"]["status"]}`.

## Regression und nächste Schritte

- Fokussierte bestehende Offline-Regressionen mit {regression["passed"]} bestandenen
  Fällen. Ergebnis `{regression["status"]}`. Sie prüfen eingefrorene Scores und
  Kandidatenreihenfolge, T+1, Sizing, Ausstiege, Positionspfad, PnL und Equity
  sowie Observation, Policy B, Journal-Verifikation und E.11/E.12/E.13.
- Der eingefrorene U0-Doppelreplay ist `{regression["historical_baseline"]["status"]}`.
  Die archivierte Parität gilt für ihren historischen Checkout und Snapshot.
  Task 9.8.2 vergleicht den heutigen Pfad über kleine Fixtures. Der 5-GB-Snapshot
  wurde anhand der archivierten Bindung und Größe zugeordnet. Ein neuer Vollhash
  und ein neuer Vollreplay waren nicht Teil des Audits.
- Priorität hat ein isolierter Vergleich des Filed-Tag-Pfads mit einem
  acceptance- und revisionsgebundenen Signalstand. Danach sollten fehlende
  Faktoren und Peer-Auswirkungen gegen denselben Score- und Handelsbenchmark
  geprüft werden. Der produktive Pfad bleibt bis zu einer gesonderten Freigabe
  außerhalb dieser Vorschläge.
"""
    final = f"""# Task 9.8.2 · Abschluss

**{status}**

Champion F verwendet Fundamentaldaten über die Quality- und Valuation-Scores,
den OCF-Hard-Filter und die Marktkapitalisierung. Fehlender ROIC änderte in
der Offline-Probe die simulierte Einzelslot-Position von {first_order} zu
{second_order}. Beide aktiven Reader lieferten in einer zweiten Probe einen
Wert am Filed-Tag vor SEC-Acceptance. Strikte E.13-Evidenz erschien erst
zum belegten Zeitpunkt. Diese Befunde bleiben als separate Änderungsvorschläge
offen. Der Audit hat den produktiven Champion-Code und seine Konfiguration
nicht bearbeitet.

Die gebundene Auswahl bestehender Tests meldet `{regression["status"]}`
mit {regression["passed"]} bestandenen Fällen. Historischer U0-Nachweis
`{regression["historical_baseline"]["status"]}`. Der Kompatibilitätsbericht dokumentiert
Datenpfad, Testgrenzen und die Reihenfolge der vorgeschlagenen Arbeiten.
[Kompatibilitätsbericht](champion_f_missing_data_audit.md)
"""
    return details, final
