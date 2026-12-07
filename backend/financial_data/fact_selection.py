"""Deterministic financial-fact selection.

SEC XBRL company facts contain *every* reported value: annual periods, quarterly
periods, restatements and several overlapping taxonomy tags for the same
economic concept.  The calculation engine expects exactly one value per input
(e.g. ``revenue_current`` and ``revenue_prior``), so somebody has to choose the
right rows in a reproducible way.

This module is that chooser.  It is deliberately pure: it accepts any objects
with the ``FinancialFact`` attributes (ORM rows in production, lightweight
stand-ins in tests) and returns :class:`~financial_engine.calculator.FactInput`
instances.  There is no database access and no network access, which makes the
selection rules easy to test and audit.

Selection rules
---------------
* Concepts are identified by their XBRL tag, not by a free-text label.  Labels
  differ between filers ("Revenues", "Revenue, Net", ...); tags are stable.
* Flow concepts (revenue, income, cash flow) use annual periods only.  A 10-K
  also contains three-month Q4 facts, so a duration filter is essential.
* Stock concepts (equity, debt, cash) use instant facts only.
* Duplicate facts for the same period are resolved by tag priority and then by
  the latest publication time, so a restatement supersedes the original.
* Prior-period inputs are chosen ~365 days before the latest period.  The
  calculator performs its own tighter period check.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

from financial_engine.calculator import FactInput, REQUIRED_KEYS

# ---------------------------------------------------------------------------
# Concept mapping
# ---------------------------------------------------------------------------

#: ``tag -> (canonical concept, priority)``.  Lower priority wins when two tags
#: report the same concept for the same period.
TAG_CONCEPTS: dict[str, tuple[str, int]] = {
    # Revenue ---------------------------------------------------------------
    "revenuefromcontractwithcustomerexcludingassessedtax": ("revenue", 0),
    "revenues": ("revenue", 1),
    "salesrevenuenet": ("revenue", 2),
    "revenuefromcontractwithcustomerincludingassessedtax": ("revenue", 3),
    # Cost of revenue --------------------------------------------------------
    "costofgoodsandservicessold": ("cogs", 0),
    "costofrevenue": ("cogs", 1),
    "costofgoodssold": ("cogs", 2),
    "costofservices": ("cogs", 3),
    "grossprofit": ("gross_profit", 0),
    # Income statement -------------------------------------------------------
    "operatingincomeloss": ("operating_income", 0),
    "netincomeloss": ("net_income", 0),
    "profitloss": ("net_income", 1),
    "netincomelossavailabletocommonstockholdersbasic": ("net_income", 2),
    "earningspersharediluted": ("eps", 0),
    "earningspersharebasic": ("eps", 1),
    "earningspersharebasicanddiluted": ("eps", 2),
    # Share count ------------------------------------------------------------
    "weightedaveragenumberofdilutedsharesoutstanding": ("shares", 0),
    "weightedaveragenumberofsharesoutstandingbasic": ("shares", 1),
    # Balance sheet ----------------------------------------------------------
    "stockholdersequity": ("equity", 0),
    "stockholdersequityincludingportionattributabletononcontrollinginterest": (
        "equity",
        1,
    ),
    "longtermdebtnoncurrent": ("long_term_debt", 0),
    "longtermdebt": ("long_term_debt", 1),
    "longtermdebtcurrent": ("short_term_debt", 0),
    "debtcurrent": ("short_term_debt", 1),
    "shorttermborrowings": ("short_term_debt", 2),
    "commercialpaper": ("short_term_debt", 3),
    "cashandcashequivalentsatcarryingvalue": ("cash", 0),
    "cashcashequivalentsrestrictedcashandrestrictedcashequivalents": ("cash", 1),
    # Cash flow --------------------------------------------------------------
    "netcashprovidedbyusedinoperatingactivities": ("operating_cash_flow", 0),
    "netcashprovidedbyusedinoperatingactivitiescontinuingoperations": (
        "operating_cash_flow",
        1,
    ),
    "paymentstoacquirepropertyplantandequipment": ("capex", 0),
    "paymentsforcapitalimprovements": ("capex", 1),
    "paymentstoacquireproductiveassets": ("capex", 2),
    "paymentstoacquiremachineryandequipment": ("capex", 3),
    # Tax (used to derive NOPAT for ROIC) -----------------------------------
    "incometaxexpensebenefit": ("income_tax", 0),
    "incomelossfromcontinuingoperationsbeforeincometaxesextraordinaryitemsnoncontrollinginterest": (
        "pretax_income",
        0,
    ),
    "incomelossfromcontinuingoperationsbeforeincometaxesminorityinterestandincomelossfromequitymethodinvestments": (
        "pretax_income",
        1,
    ),
}

#: Fallback labels for feeds that do not expose a useful tag.
LABEL_CONCEPTS: dict[str, tuple[str, int]] = {
    "revenue": ("revenue", 0),
    "revenues": ("revenue", 1),
    "revenue, net": ("revenue", 2),
    "sales revenue, net": ("revenue", 3),
    "gross profit": ("gross_profit", 0),
    "cost of revenue": ("cogs", 0),
    "cost of goods and services sold": ("cogs", 1),
    "cost of goods sold": ("cogs", 2),
    "operating income (loss)": ("operating_income", 0),
    "operating income": ("operating_income", 1),
    "net income (loss) attributable to parent": ("net_income", 0),
    "net income": ("net_income", 1),
    "net income (loss)": ("net_income", 2),
    "earnings per share, diluted": ("eps", 0),
    "earnings per share, basic": ("eps", 1),
    "earnings per share": ("eps", 2),
    "weighted average number of shares outstanding, diluted": ("shares", 0),
    "weighted average number of shares outstanding, basic": ("shares", 1),
    "stockholders' equity attributable to parent": ("equity", 0),
    "stockholders' equity": ("equity", 1),
    "long-term debt, excluding current maturities": ("long_term_debt", 0),
    "long-term debt": ("long_term_debt", 1),
    "long-term debt, current maturities": ("short_term_debt", 0),
    "cash and cash equivalents, at carrying value": ("cash", 0),
    "net cash provided by (used in) operating activities": (
        "operating_cash_flow",
        0,
    ),
    "payments to acquire property, plant, and equipment": ("capex", 0),
    "income tax expense (benefit)": ("income_tax", 0),
    "income (loss) from continuing operations before income taxes, noncontrolling interest": (
        "pretax_income",
        0,
    ),
}

#: Concepts that are reported over a duration (flow) rather than at an instant.
FLOW_CONCEPTS = {
    "revenue",
    "cogs",
    "gross_profit",
    "operating_income",
    "net_income",
    "eps",
    "shares",
    "operating_cash_flow",
    "capex",
    "income_tax",
    "pretax_income",
}

INSTANT_CONCEPTS = {
    "equity",
    "long_term_debt",
    "short_term_debt",
    "cash",
}

#: Annual durations in days.  52/53-week fiscal years are 364/371 days.
ANNUAL_MIN_DAYS = 300
ANNUAL_MAX_DAYS = 430
INSTANT_MAX_DAYS = 5

#: Distance between a latest and prior period that the calculator accepts.
PRIOR_MIN_DAYS = 330
PRIOR_MAX_DAYS = 400

#: Fallback effective tax rate for NOPAT when the filing does not provide the
#: two inputs needed to derive it.  This is an explicit modelling assumption.
DEFAULT_EFFECTIVE_TAX_RATE = Decimal("0.21")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _decimal(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _tag_key(fact: Any) -> str:
    tag = str(getattr(fact, "xbrl_tag", "") or "")
    # Tags are stored as "us-gaap/Revenues" (or "Revenues" in older fixtures).
    short = tag.rsplit("/", 1)[-1].strip().lower()
    return short


def concept_for(fact: Any) -> Optional[tuple[str, int]]:
    """Return ``(concept, priority)`` for a fact, or ``None`` when unmapped."""
    tag = _tag_key(fact)
    if tag in TAG_CONCEPTS:
        return TAG_CONCEPTS[tag]
    label = str(getattr(fact, "metric_name", "") or "").strip().lower()
    return LABEL_CONCEPTS.get(label)


def _duration_days(fact: Any) -> Optional[int]:
    start = getattr(fact, "period_start", None)
    end = getattr(fact, "period_end", None)
    if not isinstance(start, date) or not isinstance(end, date):
        return None
    return (end - start).days


def _is_flow(fact: Any, concept: str) -> bool:
    if concept not in FLOW_CONCEPTS:
        return False
    duration = _duration_days(fact)
    return duration is not None and ANNUAL_MIN_DAYS <= duration <= ANNUAL_MAX_DAYS


def _is_instant(fact: Any, concept: str) -> bool:
    if concept not in INSTANT_CONCEPTS:
        return False
    duration = _duration_days(fact)
    return duration is not None and 0 <= duration <= INSTANT_MAX_DAYS


def _published_at(fact: Any) -> datetime | None:
    value = getattr(fact, "publication_timestamp", None)
    if isinstance(value, datetime):
        return value
    value = getattr(fact, "retrieval_timestamp", None)
    return value if isinstance(value, datetime) else None


def _sort_key(fact: Any) -> tuple:
    """Priority first (lower is better), then most recently published."""
    concept = concept_for(fact)
    priority = concept[1] if concept else 99
    published = _published_at(fact)
    # Use a very old timestamp when the filing date is unknown.
    stamp = published.timestamp() if published else 0.0
    # Negate priority because ``_best_per_period`` keeps the maximum key.
    return (-priority, stamp)


def _best_per_period(facts: Iterable[Any]) -> list[Any]:
    """Deduplicate facts by period end, keeping the best tag/filing."""
    grouped: dict[date, Any] = {}
    for fact in facts:
        end = getattr(fact, "period_end", None)
        if not isinstance(end, date):
            continue
        current = grouped.get(end)
        if current is None or _sort_key(fact) > _sort_key(current):
            grouped[end] = fact
    return sorted(grouped.values(), key=lambda item: item.period_end, reverse=True)


def _as_fact_input(fact: Any, *, metric_name: str | None = None) -> FactInput:
    return FactInput(
        fact_id=str(getattr(fact, "id", "")),
        metric_name=metric_name or str(getattr(fact, "metric_name", "") or "Fact"),
        value=_decimal(getattr(fact, "value", None)) or Decimal("0"),
        unit=str(getattr(fact, "unit", "") or ""),
        period_start=getattr(fact, "period_start"),
        period_end=getattr(fact, "period_end"),
        restated=bool(getattr(fact, "restated", False)),
    )


def _series(
    facts: Iterable[Any],
    concept: str,
    *,
    instant: bool = False,
) -> list[Any]:
    candidates = []
    for fact in facts:
        mapped = concept_for(fact)
        if mapped is None or mapped[0] != concept:
            continue
        if instant and not _is_instant(fact, concept):
            continue
        if not instant and not _is_flow(fact, concept):
            continue
        if _decimal(getattr(fact, "value", None)) is None:
            continue
        candidates.append(fact)
    return _best_per_period(candidates)


def _prior_to(latest: Any, series: list[Any]) -> Optional[Any]:
    """Return the first period ~one year before *latest*."""
    end = latest.period_end
    for fact in series:
        delta = (end - fact.period_end).days
        if PRIOR_MIN_DAYS <= delta <= PRIOR_MAX_DAYS:
            return fact
    return None


def latest_flow_fact(facts: Iterable[Any], concept: str) -> Optional[Any]:
    series = _series(facts, concept, instant=False)
    return series[0] if series else None


def latest_instant_fact(facts: Iterable[Any], concept: str) -> Optional[Any]:
    series = _series(facts, concept, instant=True)
    return series[0] if series else None


def instant_for_period(series: list[Any], period_end: Any) -> Optional[Any]:
    """Return the instant fact reported for *period_end*, if present.

    Balance-sheet values must belong to the same fiscal year as the income
    statement.  Preferring an exact/near-exact period end avoids mixing a later
    interim balance sheet with an earlier annual income statement.
    """
    if not isinstance(period_end, date):
        return series[0] if series else None
    for fact in series:
        end = getattr(fact, "period_end", None)
        if isinstance(end, date) and abs((end - period_end).days) <= INSTANT_MAX_DAYS:
            return fact
    return None


def annual_flow_series(facts: Iterable[Any], concept: str) -> list[Any]:
    """All annual flow facts for *concept*, newest first, deduplicated."""
    return _series(facts, concept, instant=False)


def instant_series(facts: Iterable[Any], concept: str) -> list[Any]:
    """All instant facts for *concept*, newest first, deduplicated."""
    return _series(facts, concept, instant=True)


# ---------------------------------------------------------------------------
# Composite inputs
# ---------------------------------------------------------------------------

def _average_input(
    latest: Any,
    prior: Any,
    *,
    metric_name: str,
) -> FactInput:
    latest_value = _decimal(getattr(latest, "value", None)) or Decimal("0")
    prior_value = _decimal(getattr(prior, "value", None)) or Decimal("0")
    return FactInput(
        fact_id="synthetic:average",
        metric_name=metric_name,
        value=(latest_value + prior_value) / Decimal("2"),
        unit=str(getattr(latest, "unit", "") or ""),
        period_start=min(latest.period_start, prior.period_start),
        period_end=max(latest.period_end, prior.period_end),
        restated=bool(
            getattr(latest, "restated", False) or getattr(prior, "restated", False)
        ),
    )


def _sum_inputs(
    facts: list[Any],
    *,
    metric_name: str,
    unit: str,
) -> Optional[FactInput]:
    facts = [fact for fact in facts if fact is not None]
    if not facts:
        return None
    values = [_decimal(getattr(fact, "value", None)) for fact in facts]
    if any(value is None for value in values):
        return None
    periods = [fact.period_end for fact in facts if isinstance(fact.period_end, date)]
    starts = [fact.period_start for fact in facts if isinstance(fact.period_start, date)]
    return FactInput(
        fact_id="synthetic:sum",
        metric_name=metric_name,
        value=sum((value for value in values if value is not None), Decimal("0")),
        unit=unit,
        period_start=min(starts) if starts else None,
        period_end=max(periods) if periods else None,
        restated=any(bool(getattr(fact, "restated", False)) for fact in facts),
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FinancialModel:
    """Selected inputs plus the concepts that could not be resolved."""

    inputs: dict[str, Optional[FactInput]]
    selected: dict[str, list[Any]]
    missing: tuple[str, ...]
    notes: tuple[str, ...]


def build_financial_model(facts: Iterable[Any]) -> FinancialModel:
    """Select the inputs required by ``compute_all`` from raw facts.

    The returned mapping always contains every key in ``REQUIRED_KEYS`` (set to
    ``None`` when unavailable).  ``selected`` holds the source rows for each
    canonical concept so the API can expose audit references.
    """
    facts = list(facts)

    revenue_series = annual_flow_series(facts, "revenue")
    revenue_latest = revenue_series[0] if revenue_series else None
    revenue_prior = _prior_to(revenue_latest, revenue_series) if revenue_latest else None

    cogs = latest_flow_fact(facts, "cogs")
    operating_income = latest_flow_fact(facts, "operating_income")
    net_income = latest_flow_fact(facts, "net_income")
    eps = latest_flow_fact(facts, "eps")
    shares = latest_flow_fact(facts, "shares")
    operating_cash_flow = latest_flow_fact(facts, "operating_cash_flow")
    capex = latest_flow_fact(facts, "capex")
    income_tax = latest_flow_fact(facts, "income_tax")
    pretax_income = latest_flow_fact(facts, "pretax_income")

    equity_series = instant_series(facts, "equity")
    balance_end = revenue_latest.period_end if revenue_latest else None
    equity_latest = instant_for_period(equity_series, balance_end)
    equity_prior = _prior_to(equity_latest, equity_series) if equity_latest else None

    long_term_debt = instant_for_period(
        instant_series(facts, "long_term_debt"), balance_end
    )
    short_term_debt = instant_for_period(
        instant_series(facts, "short_term_debt"), balance_end
    )
    cash = instant_for_period(instant_series(facts, "cash"), balance_end)

    total_debt = _sum_inputs(
        [long_term_debt, short_term_debt],
        metric_name="Total Debt",
        unit=str(getattr(long_term_debt or short_term_debt, "unit", "") or "USD"),
    )

    inputs: dict[str, Optional[FactInput]] = {key: None for key in REQUIRED_KEYS}
    notes: list[str] = ["Flow concepts use annual periods; stock concepts use instant facts."]

    if revenue_latest:
        inputs["revenue_current"] = _as_fact_input(revenue_latest, metric_name="Revenue")
    if revenue_prior:
        inputs["revenue_prior"] = _as_fact_input(revenue_prior, metric_name="Revenue (prior year)")
    if cogs:
        inputs["cogs"] = _as_fact_input(cogs)
    if operating_income:
        inputs["operating_income"] = _as_fact_input(operating_income)
    if net_income:
        inputs["net_income"] = _as_fact_input(net_income)
    if eps:
        inputs["eps"] = _as_fact_input(eps)
    if shares:
        inputs["shares"] = _as_fact_input(shares)
    if operating_cash_flow:
        inputs["operating_cash_flow"] = _as_fact_input(operating_cash_flow)
    if capex:
        inputs["capex"] = _as_fact_input(capex)
    if total_debt:
        inputs["total_debt"] = total_debt
    if equity_latest:
        inputs["equity"] = _as_fact_input(equity_latest)
    if equity_latest and equity_prior:
        inputs["avg_equity"] = _average_input(
            equity_latest, equity_prior, metric_name="Average Equity"
        )
    else:
        notes.append("ROE unavailable: two annual balance-sheet periods are required.")

    # NOPAT and invested capital are deterministic derivations.  The tax rate is
    # taken from the filings when possible; otherwise the statutory fallback is
    # recorded explicitly rather than silently assumed.
    tax_rate: Optional[Decimal] = None
    if income_tax and pretax_income:
        pretax_value = _decimal(getattr(pretax_income, "value", None))
        tax_value = _decimal(getattr(income_tax, "value", None))
        if pretax_value and pretax_value > 0 and tax_value is not None:
            tax_rate = (tax_value / pretax_value).quantize(Decimal("0.0001"))
            if tax_rate < 0 or tax_rate > Decimal("0.5"):
                tax_rate = None
    if tax_rate is None:
        tax_rate = DEFAULT_EFFECTIVE_TAX_RATE
        notes.append(
            "NOPAT uses a 21% effective-tax assumption because the effective "
            "rate could not be derived from the filings."
        )
    if operating_income:
        operating_value = _decimal(getattr(operating_income, "value", None)) or Decimal("0")
        inputs["nopat"] = FactInput(
            fact_id="synthetic:nopat",
            metric_name="NOPAT",
            value=operating_value * (Decimal("1") - tax_rate),
            unit=str(getattr(operating_income, "unit", "") or "USD"),
            period_start=operating_income.period_start,
            period_end=operating_income.period_end,
            restated=bool(getattr(operating_income, "restated", False)),
        )

    if equity_latest and total_debt:
        equity_value = _decimal(getattr(equity_latest, "value", None)) or Decimal("0")
        invested = equity_value + total_debt.value
        cash_value = _decimal(getattr(cash, "value", None)) if cash else None
        if cash_value is not None:
            invested -= cash_value
        inputs["invested_capital"] = FactInput(
            fact_id="synthetic:invested_capital",
            metric_name="Invested Capital",
            value=invested,
            unit=str(getattr(equity_latest, "unit", "") or "USD"),
            period_start=equity_latest.period_start,
            period_end=equity_latest.period_end,
            restated=bool(
                getattr(equity_latest, "restated", False)
                or getattr(total_debt, "restated", False)
            ),
        )
    else:
        notes.append("ROIC unavailable: equity and total debt are both required.")

    selected: dict[str, list[Any]] = {
        "revenue": revenue_series,
        "cogs": [cogs] if cogs else [],
        "operating_income": [operating_income] if operating_income else [],
        "net_income": [net_income] if net_income else [],
        "eps": [eps] if eps else [],
        "shares": [shares] if shares else [],
        "operating_cash_flow": [operating_cash_flow] if operating_cash_flow else [],
        "capex": [capex] if capex else [],
        "equity": equity_series,
        "long_term_debt": [long_term_debt] if long_term_debt else [],
        "short_term_debt": [short_term_debt] if short_term_debt else [],
        "cash": [cash] if cash else [],
        "income_tax": [income_tax] if income_tax else [],
        "pretax_income": [pretax_income] if pretax_income else [],
    }

    missing = tuple(key for key in REQUIRED_KEYS if inputs.get(key) is None)
    return FinancialModel(
        inputs=inputs,
        selected=selected,
        missing=missing,
        notes=tuple(notes),
    )


def calculator_inputs(facts: Iterable[Any]) -> dict[str, Optional[FactInput]]:
    """Convenience wrapper returning only the ``compute_all`` mapping."""
    return build_financial_model(facts).inputs


__all__ = [
    "TAG_CONCEPTS",
    "LABEL_CONCEPTS",
    "FLOW_CONCEPTS",
    "INSTANT_CONCEPTS",
    "DEFAULT_EFFECTIVE_TAX_RATE",
    "FinancialModel",
    "build_financial_model",
    "calculator_inputs",
    "concept_for",
    "latest_flow_fact",
    "latest_instant_fact",
    "annual_flow_series",
    "instant_series",
]
