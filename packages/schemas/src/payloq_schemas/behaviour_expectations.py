"""Behaviour sentences shared by the validator and the scenarios page.

``payloq_validate.checks._check_behaviour`` fails a pack when these
expectations are missed. ``payloq_generator.behaviour_text`` prints the same
sentences. A profile id still comes from the generator (``_infer_profile``);
this module only holds the words for that profile.
"""

from __future__ import annotations

# (english, finnish). English is the VR-20 wording. A trailing period means the
# clause is already a full sentence that the checker appends after a week number.
_EXPECTATIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "good": (
        (
            "This healthy case is expected to make a profit across the months",
            "Tämän terveen tapauksen odotetaan tuottavan voittoa koko jakson aikana",
        ),
        (
            "This healthy case is expected to keep cash at or above zero",
            "Tämän terveen tapauksen odotetaan pitävän kassan nollassa tai sen yläpuolella",
        ),
    ),
    "weak": (
        (
            "This weak case is expected to show an overall loss",
            "Tämän heikon tapauksen odotetaan näyttävän kokonaisuutena tappiota",
        ),
        (
            "This weak case is expected to end with less cash than it started with",
            "Tämän heikon tapauksen odotetaan päättyvän pienempään kassaan kuin alussa",
        ),
    ),
    "cash_critical": (
        (
            "This tight-cash case is expected to show cash below zero in at least one week",
            "Tämän tiukan kassan tapauksen odotetaan näyttävän kassan nollan alapuolella ainakin yhtenä viikkona",
        ),
        (
            "For a tight-cash case, that usually happens in the first few weeks.",
            "Tiukan kassan tapauksessa näin käy yleensä ensimmäisten viikkojen aikana.",
        ),
    ),
    "cash_turning_critical_later": (
        (
            "Cash is expected to stay above zero for now, through the whole cash history",
            "Kassan odotetaan pysyvän toistaiseksi nollan yläpuolella koko kassahistorian ajan",
        ),
        (
            (
                "Cash is expected to fall month after month, so that at the recent pace "
                "it runs out in about three to eight months"
            ),
            (
                "Kassan odotetaan pienenevän kuukausi kuukaudelta niin, että viime kuukausien "
                "tahdilla se loppuu noin kolmen–kahdeksan kuukauden kuluttua"
            ),
        ),
        (
            "The near-term forecast is expected to stay above zero in its first four weeks.",
            "Lähiajan ennusteen odotetaan pysyvän nollan yläpuolella neljänä ensimmäisenä viikkona.",
        ),
    ),
    "invoices_out_of_balance": (
        (
            (
                "Open sales invoices are deliberately out of balance with receivables, "
                "so validation is expected to fail."
            ),
            (
                "Avoimet myyntilaskut on tarkoituksella jätetty täsmäämättä taseen saamisiin, "
                "joten validoinnin odotetaan epäonnistuvan."
            ),
        ),
    ),
    "custom": (
        (
            "No preset behaviour rule applies. The generator follows the stated parameters.",
            "Valmista käyttäytymissääntöä ei ole. Generaattori noudattaa annettuja parametreja.",
        ),
    ),
}


def expectation_lines(profile: str, lang: str = "en") -> tuple[str, ...]:
    """Sentences for ``profile`` in ``en`` or ``fi``."""
    rows = _EXPECTATIONS.get((profile or "").strip().lower()) or _EXPECTATIONS["custom"]
    index = 1 if (lang or "en").lower() == "fi" else 0
    return tuple(pair[index] for pair in rows)
