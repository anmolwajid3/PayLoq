"""Every check a run goes through, in plain words, with pass or fail.

Work order: validation is part of every run. The issue list names only what
failed; this list also shows what passed, so a reader sees the whole check.
"""

from __future__ import annotations

from typing import Any

# (rule id, English, Finnish). Order is the order a reader expects: the
# statements, then cash and invoices, then the texts and the situation.
CHECKLIST: tuple[tuple[str, str, str], ...] = (
    (
        "VR-01",
        "Every month is present and in order",
        "Kaikki kuukaudet ovat mukana ja järjestyksessä",
    ),
    ("VR-02", "The income statement adds up", "Tuloslaskelma täsmää"),
    (
        "VR-04",
        "The balance sheet balances and equity carries over month to month",
        "Tase täsmää ja oma pääoma jatkuu kuukaudesta toiseen",
    ),
    (
        "VR-07",
        "The weekly cash history is complete, weekly and ends at the last month's cash",
        "Viikoittainen kassahistoria on täydellinen ja päättyy viimeisen kuukauden kassaan",
    ),
    (
        "E-01",
        "The weekly cash history follows the month-end cash",
        "Viikoittainen kassahistoria seuraa kuukausien loppukassaa",
    ),
    (
        "VR-05",
        "Open sales invoices add up to receivables",
        "Avoimet myyntilaskut vastaavat myyntisaamisia",
    ),
    (
        "VR-06",
        "Open purchase invoices add up to payables",
        "Avoimet ostolaskut vastaavat ostovelkoja",
    ),
    ("FR-A-23", "The number of open invoices is right", "Avoimia laskuja on oikea määrä"),
    ("VR-03", "VAT is right on every invoice", "ALV on oikein jokaisessa laskussa"),
    ("VR-09", "Invoice dates make sense", "Laskujen päivämäärät ovat järkeviä"),
    ("VR-12", "Every invoice names a counterparty", "Jokaisessa laskussa on vastapuoli"),
    (
        "VR-08",
        "The forecast comes from the open invoices only and adds up",
        "Ennuste tulee vain avoimista laskuista ja täsmää",
    ),
    (
        "E-02",
        "A one-off investment shows in cash",
        "Kertaluonteinen investointi näkyy kassassa",
    ),
    (
        "VR-13",
        "Descriptive texts contain no figures",
        "Kuvailevissa teksteissä ei ole lukuja",
    ),
    (
        "FR-A-33",
        "Descriptive texts contain no forbidden words",
        "Kuvailevissa teksteissä ei ole kiellettyjä sanoja",
    ),
    (
        "VR-20",
        "The data shows the described situation",
        "Data näyttää kuvatun tilanteen",
    ),
    ("VR-21", "Sales move in a believable way", "Myynti vaihtelee uskottavasti"),
    (
        "VR-22",
        "Profit and cash tell a consistent story",
        "Tulos ja kassa kertovat yhtenäisen tarinan",
    ),
    ("COV-01", "Cash stays above the bank's minimum", "Kassa pysyy pankin minimin yläpuolella"),
    (
        "ACC-01",
        "Accounting entries balance and tie to the statements",
        "Kirjanpidon viennit täsmäävät ja vastaavat laskelmia",
    ),
    (
        "VR-11",
        "The answer key matches the data",
        "Vastausavain vastaa dataa",
    ),
    (
        "FIDELITY",
        "Figures stated in the description are in the data",
        "Kuvauksessa mainitut luvut ovat datassa",
    ),
)

STATUSES = ("pass", "warning", "fail", "skipped")


def build_checklist(issues: list[Any], skipped: set[str] | frozenset[str]) -> list[dict[str, Any]]:
    """One row per check: pass, warning (noted, does not stop the run), fail or skipped."""
    worst: dict[str, str] = {}
    for issue in issues:
        rule = getattr(issue, "rule_id", None) or getattr(issue, "code", "")
        severity = getattr(issue, "severity", "error")
        if severity not in ("error", "warning"):
            continue  # a note explains expected behaviour; it is not a problem
        status = "fail" if severity == "error" else "warning"
        if worst.get(rule) != "fail":
            worst[rule] = status
    rows = []
    for rule, english, finnish in CHECKLIST:
        status = "skipped" if rule in skipped else worst.get(rule, "pass")
        rows.append({"rule_id": rule, "title_en": english, "title_fi": finnish, "status": status})
    return rows
