"""Shared constants."""

# Finnish standard VAT rate used in example packs (receivables / payables / invoices).
VAT_RATE_FI: float = 0.255

# Corporate tax rate used for simplified P&L (illustrative, not tax advice).
CORPORATE_TAX_RATE: float = 0.20

# SRS DR-02 / VR: money to the cent.
MONEY_TOLERANCE_EUR: float = 0.02
# E-10: an answer may round a figure to the nearest euro.
ANSWER_ROUNDING_TOLERANCE: float = 0.5

SOFTWARE_VERSION: str = "0.1.0"

# Scenarios whose data is broken on purpose to prove the checks catch it. They are
# not used to score models. A scenario can also say so itself with
# ``"meta": {"broken_on_purpose": true}`` in its input.json.
BROKEN_ON_PURPOSE_IDS: frozenset[str] = frozenset({"invoices_out_of_balance", "test_only_broken"})

# Work order Task A: monthly reports cover 12–24 months.
MONTHS_MIN: int = 12
MONTHS_MAX: int = 24

# Finer control of the amount and format of the data (work order). The defaults
# are the values the pilot always used, so a run without these settings is
# unchanged.
HISTORY_WEEKS_DEFAULT: int = 26
HISTORY_WEEKS_MIN: int = 8
HISTORY_WEEKS_MAX: int = 104
PROJECTION_WEEKS_DEFAULT: int = 8
PROJECTION_WEEKS_MIN: int = 6
PROJECTION_WEEKS_MAX: int = 13
INVOICE_COUNT_MIN: int = 10
INVOICE_COUNT_MAX: int = 60
# Without a chosen count the generator draws one in this range from the seed.
INVOICE_COUNT_DRAW: tuple[int, int] = (15, 25)

# SRS §6.1-inspired ranges (mapped onto PayLoq parameter fields).
# Ceilings cover mid-market / large manufacturing (e.g. ~€4M/mo revenue, multi-million CAPEX).
PARAM_RANGES: dict[str, tuple[float, float]] = {
    "monthly_revenue_start_eur": (20_000.0, 10_000_000.0),
    "monthly_revenue_growth": (-0.10, 0.05),  # -10% .. +5% per month
    "days_sales_outstanding": (14.0, 90.0),
    "days_payables_outstanding": (14.0, 90.0),
    "target_cash_at_end_eur": (-50_000.0, 5_000_000.0),
    "special_investment_eur": (0.0, 10_000_000.0),
}

# FR-A-11: cost shares of revenue must sum roughly to 0.9–1.0 (blocking repair).
COST_SHARE_SUM_MIN: float = 0.9
COST_SHARE_SUM_MAX: float = 1.0
COST_SHARE_SUM_TARGET: float = 0.94

# Seasonality factor bounds (per calendar month).
REVENUE_FACTOR_MIN: float = 0.05
REVENUE_FACTOR_MAX: float = 2.0

# Projection vs history weekly-move scale (VR-08). Ratio above this → WARNING only
# (work order D: non-blocking; still logged for diagnostics).
PROJECTION_HISTORY_SCALE_RATIO: float = 5.0
# E-01: a weekly history step may exceed the largest month-end cash change by this much.
WEEKLY_HISTORY_MOM_TOLERANCE_EUR: float = 1.0
# Early projection negativity vs late history crisis (VR-08 timing).
PROJECTION_EARLY_NEG_WEEK: int = 4
HISTORY_LATE_NEG_WEEK: int = 18
# "Cash turning critical later": months of cash left at the recent pace (VR-20).
LATER_CRITICAL_RUNWAY_MONTHS: tuple[float, float] = (3.0, 8.0)

# Month-1 revenue noise band (work order C): |noise| ≤ this fraction of base revenue.
REVENUE_NOISE_BAND_FRACTION: float = 0.02

# Fixed charges used by the P&L engine. Shared so assumed cost shares can be
# calibrated against the same numbers the engine actually books.
FIXED_DEPRECIATION_MONTHLY_EUR: float = 6_000.0
LOAN_ANCHOR_EUR: float = 480_000.0
INTEREST_ANNUAL_RATE: float = 0.045

# A healthy (good) profile must keep this share of revenue as operating profit
# after fixed charges. Assumed cost shares are calibrated to achieve it.
HEALTHY_MIN_OPERATING_MARGIN: float = 0.02

# Grounding: stated numeric params must match a description amount within this relative tol.
GROUNDING_RELATIVE_TOLERANCE: float = 0.05
GROUNDING_ABSOLUTE_TOLERANCE_EUR: float = 1.0

# No fields are hard-required from the LLM; nulls are assumed in code (pilot fix §D).
REQUIRED_STATED_FIELDS: frozenset[str] = frozenset()

# Growth bounds for section-C extract checks.
GROWTH_FRACTION_MIN: float = -0.2
GROWTH_FRACTION_MAX: float = 0.2

# Canonical WO unit-in-name ↔ legacy serialization aliases.
PARAM_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "monthly_revenue_start_eur": (
        "monthly_revenue_start_eur",
        "revenue_monthly_start_eur",
        "revenue_monthly_eur",
    ),
    "monthly_revenue_growth": (
        "monthly_revenue_growth",
        "growth_per_month_fraction",
    ),
    "days_sales_outstanding": ("days_sales_outstanding", "dso_days"),
    "days_payables_outstanding": ("days_payables_outstanding", "dpo_days"),
    "target_cash_at_end_eur": (
        "target_cash_at_end_eur",
        "covenant_min_cash_eur",
    ),
    "starting_cash_eur": ("starting_cash_eur",),
}

FORBIDDEN_TEXT_WORDS: frozenset[str] = frozenset(
    {
        "fraud",
        "petos",
        "bankruptcy",
        "konkurssi",
        "nokia",
        "apple",
        "google",
        "microsoft",
        "amazon",
        "tesla",
        "samsung",
    }
)

# Loss-making shapes (weak, cash_tight): variable cost sum just below the
# consistency ceiling, so fixed charges leave an operating loss. cash_critical is
# NOT in this set — work-order intent is profitable ops with cash stress from
# payment timing. Must stay below 1.0 (consistency rule).
LOSS_SHAPE_COST_SUM_TARGET: float = 0.99
