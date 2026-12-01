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
            "Cash is expected to go below zero in the later weeks of the history",
            "Kassan odotetaan painuvan nollan alle historian myöhemmillä viikoilla",
        ),
        (
            "For this case, that usually happens around week 20.",
            "Tässä tapauksessa näin käy historiassa yleensä viikon 20 tienoilla.",
        ),
        (
            (
                "This case is expected to stay above zero in those early weeks, "
                "with the shortfall showing up later in the history."
            ),
            (
                "Tämän tapauksen odotetaan pysyvän nollan yläpuolella ennusteen alkaviikoilla, "
                "ja vaje näkyy myöhemmin historiassa."
            ),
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
