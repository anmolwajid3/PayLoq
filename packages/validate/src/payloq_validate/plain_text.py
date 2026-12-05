"""Plain-language titles for validation checks, for people rather than developers.

Each check has a short code (``ar_vs_sales``) and a technical message with figures.
Screens and PDFs show the title below; the code and message stay available as
technical details. Codes not listed fall back by prefix, then to a general title.
"""

from __future__ import annotations

from typing import Any

_TITLES: dict[str, tuple[str, str]] = {
    # Monthly reports
    "months_empty": (
        "The monthly reports contain no months.",
        "Kuukausiraporteissa ei ole yhtään kuukautta.",
    ),
    "months_sequence": (
        "The months do not follow each other without gaps.",
        "Kuukaudet eivät seuraa toisiaan ilman aukkoja.",
    ),
    "pnl_operating_profit": (
        "Operating profit does not match revenue minus costs in some month.",
        "Liikevoitto ei jonakin kuukautena vastaa liikevaihtoa miinus kulut.",
    ),
    "pnl_pbt": (
        "Profit before tax does not add up in some month.",
        "Tulos ennen veroja ei täsmää jonakin kuukautena.",
    ),
    "pnl_net": (
        "Net result does not add up in some month.",
        "Nettotulos ei täsmää jonakin kuukautena.",
    ),
    "bs_assets_sum": (
        "Total assets do not equal the sum of the asset lines in some month.",
        "Vastaavaa yhteensä ei vastaa rivien summaa jonakin kuukautena.",
    ),
    "bs_el_sum": (
        "Total equity and liabilities do not equal the sum of their lines in some month.",
        "Vastattavaa yhteensä ei vastaa rivien summaa jonakin kuukautena.",
    ),
    "bs_balance": (
        "The balance sheet does not balance in some month.",
        "Tase ei täsmää jonakin kuukautena.",
    ),
    "equity_continuity": (
        "Equity does not carry over correctly from one month to the next.",
        "Oma pääoma ei siirry oikein kuukaudesta seuraavaan.",
    ),
    "revenue_volatility": (
        "Revenue hardly changes from month to month.",
        "Liikevaihto ei juuri muutu kuukaudesta toiseen.",
    ),
    "cash_below_covenant": (
        "Cash falls below the bank's minimum (covenant).",
        "Kassa laskee alle pankin vaatiman minimin (kovenantti).",
    ),
    "profitable_with_negative_cash": (
        "The business makes a profit, yet cash still runs out.",
        "Yritys tekee voittoa, mutta kassa loppuu silti.",
    ),
    # Cash history and invoices
    "history_len": (
        "The weekly cash history does not cover the chosen number of weeks.",
        "Viikoittainen kassahistoria ei kata valittua viikkomäärää.",
    ),
    "history_date_invalid": (
        "A date in the weekly cash history is not valid.",
        "Viikoittaisessa kassahistoriassa on virheellinen päivämäärä.",
    ),
    "history_week_spacing": (
        "The weekly cash history is not one week apart throughout.",
        "Viikoittaisen kassahistorian välit eivät ole tasan viikon mittaisia.",
    ),
    "weekly_history_from_month_end": (
        "The weekly cash history does not follow the month-end cash balances.",
        "Viikoittainen kassahistoria ei seuraa kuukausien loppukassaa.",
    ),
    "cash_vs_history": (
        "The latest weekly cash balance does not match the month-end cash.",
        "Viimeisin viikkokassa ei vastaa kuukauden loppukassaa.",
    ),
    "ar_vs_sales": (
        "The open sales invoices do not add up to the receivables on the balance sheet.",
        "Avoimet myyntilaskut eivät täsmää taseen myyntisaamisiin.",
    ),
    "ap_vs_purchases": (
        "The open purchase invoices do not add up to the payables on the balance sheet.",
        "Avoimet ostolaskut eivät täsmää taseen ostovelkoihin.",
    ),
    "invoice_count": (
        "The number of open invoices is not the number chosen (or the usual 15–25).",
        "Avoimia laskuja ei ole valittua määrää (tai tavallista 15–25).",
    ),
    "empty_counterparty": (
        "An invoice has no customer or supplier name.",
        "Laskulta puuttuu asiakkaan tai toimittajan nimi.",
    ),
    "bad_invoice_date": (
        "An invoice has a date that is not valid.",
        "Laskulla on virheellinen päivämäärä.",
    ),
    "issued_after_as_of": (
        "An open invoice is dated after the date of the data.",
        "Avoin lasku on päivätty aineiston päivämäärän jälkeen.",
    ),
    "due_before_issue": (
        "An invoice falls due before it was issued.",
        "Laskun eräpäivä on ennen laskun päivää.",
    ),
    "vat_fields_missing": (
        "An invoice is missing its net amount or VAT.",
        "Laskulta puuttuu veroton summa tai arvonlisävero.",
    ),
    "vat_sum": (
        "An invoice's net amount and VAT do not add up to its total.",
        "Laskun veroton summa ja arvonlisävero eivät täsmää loppusummaan.",
    ),
    "vat_rate": (
        "An invoice does not use the expected VAT rate.",
        "Laskulla ei ole odotettua arvonlisäverokantaa.",
    ),
    "text_has_numbers": (
        "An invoice description contains figures it should not have.",
        "Laskun kuvauksessa on lukuja, joita siinä ei pitäisi olla.",
    ),
    "forbidden_word": (
        "An invoice description contains a word that is not allowed.",
        "Laskun kuvauksessa on sana, jota ei saa käyttää.",
    ),
    "special_investment_outflow": (
        "A one-off investment is not reflected in cash as expected.",
        "Kertaluonteinen investointi ei näy kassassa odotetusti.",
    ),
    # Forecast
    "projection_len": (
        "The forecast does not cover the chosen number of weeks.",
        "Ennuste ei kata valittua viikkomäärää.",
    ),
    "projection_math": (
        "The forecast balance does not follow from the inflows and outflows.",
        "Ennustettu saldo ei seuraa tuloista ja menoista.",
    ),
    "projection_sales_bucket": (
        "Forecast sales income does not match the open sales invoices.",
        "Ennustetut myyntitulot eivät vastaa avoimia myyntilaskuja.",
    ),
    "projection_purch_bucket": (
        "Forecast purchase payments do not match the open purchase invoices.",
        "Ennustetut ostomenot eivät vastaa avoimia ostolaskuja.",
    ),
    "projection_history_scale": (
        "The forecast moves much more than cash has moved in the past.",
        "Ennuste liikkuu paljon enemmän kuin kassa on aiemmin liikkunut.",
    ),
    "projection_history_timing": (
        "The forecast runs out of cash much sooner than the history suggests.",
        "Ennusteen mukaan kassa loppuu paljon aiemmin kuin historia antaa olettaa.",
    ),
    # Answer key
    "answer_key_cash_end": (
        "The answer key's ending cash does not match the data.",
        "Vastausavaimen loppukassa ei vastaa aineistoa.",
    ),
    "answer_key_neg_week": (
        "The answer key's first negative forecast week does not match the data.",
        "Vastausavaimen ensimmäinen miinusviikko ei vastaa ennustetta.",
    ),
    "answer_key_neg_hist": (
        "The answer key's first negative history week does not match the data.",
        "Vastausavaimen ensimmäinen miinusviikko ei vastaa historiaa.",
    ),
    "answer_key_lowest_proj": (
        "The answer key's lowest forecast balance does not match the data.",
        "Vastausavaimen matalin ennustesaldo ei vastaa aineistoa.",
    ),
    "accounting_entries": (
        "The accounting entries do not add up to the income statement and balance sheet.",
        "Kirjaukset eivät täsmää tuloslaskelmaan ja taseeseen.",
    ),
    "fidelity": (
        "The data could not be compared with the description.",
        "Aineistoa ei voitu verrata kuvaukseen.",
    ),
}

_PREFIXES: tuple[tuple[str, tuple[str, str]], ...] = (
    (
        "behaviour_",
        (
            "The data does not behave the way this scenario describes.",
            "Aineisto ei käyttäydy niin kuin skenaario kuvaa.",
        ),
    ),
    (
        "answer_key_",
        (
            "The answer key does not match the data.",
            "Vastausavain ei vastaa aineistoa.",
        ),
    ),
)

# Checks whose own message is already a plain sentence (no codes, no field names),
# so it can be shown under the title as an explanation.
_PLAIN_MESSAGE_CODES = frozenset(
    {
        "cash_below_covenant",
        "revenue_volatility",
        "profitable_with_negative_cash",
        "projection_history_scale",
        "projection_history_timing",
        "issued_after_as_of",
    }
)

_GENERAL = (
    "One of the consistency checks did not pass.",
    "Yksi johdonmukaisuustarkistuksista ei mennyt läpi.",
)


def plain_title(code: str) -> tuple[str, str]:
    """(English, Finnish) title for a check code."""
    if code in _TITLES:
        return _TITLES[code]
    for prefix, title in _PREFIXES:
        if code.startswith(prefix):
            return title
    return _GENERAL


def with_plain_titles(validation: dict[str, Any] | None) -> dict[str, Any] | None:
    """A copy of a validation result where each issue has ``title_en`` and ``title_fi``."""
    if not isinstance(validation, dict):
        return validation
    issues = []
    for issue in validation.get("issues") or []:
        if isinstance(issue, dict):
            code = str(issue.get("code") or "")
            en, fi = plain_title(code)
            plain = code in _PLAIN_MESSAGE_CODES or code.startswith("behaviour_")
            issue = {
                **issue,
                "title_en": en,
                "title_fi": fi,
                "explanation": issue.get("message") if plain else None,
            }
        issues.append(issue)
    return {**validation, "issues": issues}
