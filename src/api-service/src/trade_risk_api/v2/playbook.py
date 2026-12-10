"""What a trader would look at: two to four concrete checks for one user and one storyline.

Keyed by how the storyline touches the user's lane (matching: channel and sign), where it stands, and one forecast:
how likely an official measure's duties are to be collected within weeks (Q2 of forecast.py). A storyline with no such
forecast, above all one that is only reported, gets the advice for its stage and no timing (step 1 of
docs/official-verification/PLAN_V2.md). Deterministic and short on purpose: every line is something an experienced
importer or exporter checks when such news lands, said in the user's terms. The model's `why` says what happened; this
says what to look at.
"""

from __future__ import annotations

from trade_risk_api.v2.matching import Hit


LIKELY = 0.66      # "likely" on forecast.word's scale: act as if it will


def _first(questions: list[dict] | None, name: str) -> dict | None:
    """The question of that kind with the shortest window (the one an order placed now would meet first), of those
    shown with a rate (a Q2 resting on too few past measures has none: forecast.shown)."""
    qs = [q for q in questions or [] if q["question"] == name and q.get("p") is not None]
    return min(qs, key=lambda q: q.get("window_days") or 0) if qs else None


def _when(q: dict) -> str:
    """The forecast an importer times orders by, in a few words: duties collected by a date."""
    return f"{q['word'].lower()}, {round(100 * q['p'])}%: {q['text'][0].lower()}{q['text'][1:]}"


def actions(h: Hit, questions: list[dict] | None, stage: str | None) -> list[str]:
    g, o, d = h.lane.good.label, h.lane.origin, h.lane.dest
    # countries as `{CODE}` marks: the page writes the names (it has every country's)
    o, d = (f"{{{o}}}" if o else "the origin"), (f"{{{d}}}" if d else "the destination")
    q2 = _first(questions, "q2")
    likely = bool(q2 and q2["p"] >= LIKELY)        # duties likely to be collected within the window: act as if they will
    early = stage in ("rumor", "threatened", "proposal")   # known to be early; an unknown stage claims nothing
    out: list[str] = []
    c, s = h.channel, h.sign
    if c == "landed_cost" and s == "cost_up":
        if likely or stage in ("passed", "in_force"):
            out.append(f"Map your open orders of {g} by customs-entry date: what lands after the effective date pays the "
                       "new rate. Pulling shipments forward can be cheaper than the duty.")
        elif q2 or early:      # with no such forecast (only reported, say) the stage is all there is: no timing
            out.append(f"No need to move orders yet ({_when(q2) if q2 else 'early stage'}); know which open orders of {g} "
                       "would land after a likely effective date.")
        else:
            out.append(f"Know which open orders of {g} would land after the effective date; the reports do not yet "
                       "say how far along it is.")
        out.append("Check who carries the duty: on FOB or EXW terms it is yours, on DDP your supplier's; look for a "
                   "price-adjustment clause before the next contract.")
        out.append(f"Ask for quotes on {g} from origins other than {o}: new suppliers take weeks to qualify.")
        if h.lane.good.use == "input":
            out.append("It is an input: work out the effect on your unit cost, and whether to tell customers now.")
        else:
            out.append("Look at whether an exclusion process or a classification review applies to your exact product.")
    elif c == "landed_cost" and s == "cost_down":
        if stage in ("passed", "in_force"):
            out.append(f"A lower duty on {g} from {o}: non-urgent orders may be worth timing for its effective date; ask "
                       "your broker whether duty already paid can be refunded.")
            out.append("Your competitors get the same cut: expect price pressure; raise it with your supplier.")
        else:
            out.append(f"Nothing to change yet: a lower duty on {g} from {o} is not decided. Note which orders could wait "
                       "if it is.")
    elif c == "landed_cost":   # talks, a review: the duty may go either way
        out.append(f"The duty on {g} from {o} may change either way: know which open orders would land after a deal.")
        out.append("Keep new contracts flexible on duty: who pays if the rate moves, and from which date.")
    elif c == "supply":
        out.append(f"Ask your {o} supplier how the curb affects your allocation and lead time, in writing.")
        out.append(f"Raise safety stock of {g} while supply lasts, and start qualifying a second source.")
        out.append("Check whether licensed or contracted exports continue under the rule.")
    elif c == "market_access" and s == "harder_to_sell":
        out.append(f"Talk to your buyers in {d} about timing: shipments clearing after the effective date face the new rate.")
        out.append("Agree who pays the duty on orders in progress; DDP sales leave it with you.")
        out.append("Check rules of origin and any preference scheme that could still apply; look at other markets.")
    elif c == "market_access":
        out.append(f"An opening in {d}: talk to buyers there, and check the conditions (rules of origin, quotas, dates).")
    elif c == "competitor":
        out.append(f"Rival suppliers to {d} get more expensive: a window to win share. Check your capacity and price before buyers call.")
    elif c == "protection":
        out.append(f"Imports competing with your {g} get more expensive in {d}: there may be room on price.")
        out.append("Watch for the same goods routed through third countries to avoid it.")
    elif c == "own_government":
        out.append(f"Check what your own government's measure on {g} requires of you: licences, eligibility, dates.")
    elif c == "compliance":
        out.append("Ask your bank and your broker whether the measure reaches your counterparties, their owners or "
                   "your payment routes.")
    elif c == "substitution":
        out.append(f"Other origins of {g} get more expensive: your {o} supplier may raise prices as buyers switch. Lock prices.")
    elif c == "diversion":
        out.append(f"{o}'s {g} is redirected: prices may soften (negotiate), and {d} may follow with its own measure.")
    elif c == "market_supply":
        out.append(f"Supply of {g} tightens: prices may rise. Consider locking volumes and prices.")
    elif c == "route":
        out.append(f"Add buffer to lead times on {o} to {d}: transit and freight move first. Check your freight "
                   "contract for surcharges and ask your forwarder about routings.")
    elif c == "local_disruption":
        out.append("Ask your forwarder how it affects your bookings and what the alternatives are; plan buffer stock.")
    elif c == "commodity":
        out.append(f"Price risk on {g}: consider locking prices on the next contracts.")
    else:
        out.append(f"A measure on {g}: watch whether it reaches your route.")
    if early and c in ("landed_cost", "market_access") and len(out) < 4:
        out.append("Early stage: comment periods and hearings are where exporters and importers can still weigh in.")
    return out[:4]
