"""What each step did, in plain words. A language model may reword it, but is never needed."""

import os

import httpx

from .data import slot_time
from .feeder import ISSUED, LIMIT_KW, SETTLED
from .words import count, hours, number, pounds


def steps(prediction, choice, summary: dict, margin_pct: float, carbon_price: float) -> list[dict]:
    """The steps of a day, in order. `waiting` is shown until the replay reaches the step."""
    ordered = choice is not None and bool(choice.orders)
    before = f"Waiting until {slot_time(ISSUED)}."
    order = order_text(choice) if ordered else "There was nothing to order, so it sent no messages."
    parts = [
        ("prediction", "The forecast", ISSUED, before, overload_text(prediction, margin_pct)),
        ("optimisation", "The choice", ISSUED, before, choice_text(choice, carbon_price)),
        ("dispatch", "The order", ISSUED, before, order),
    ]
    if ordered:
        wait = f"At {slot_time(SETTLED)} it asks what was delivered."
        parts.append(("dispatch", "The result", SETTLED, wait, result_text(choice, summary)))
    return [dict(zip(("agent", "label", "slot", "waiting", "text"), part)) for part in parts]


def overload_text(prediction, margin_pct: float) -> str:
    peak = prediction.kw[prediction.peak_slot]
    start = (
        "It took yesterday's evening, shifted it by how today was running, and expected load "
        f"to peak at {number(peak)} kW at {slot_time(prediction.peak_slot)}."
    )
    needed = [s for s, kw in prediction.need_kw.items() if kw > 0]
    if not needed:
        return f"{start} That is far enough under the limit, so it asked for no help."
    where = (
        f"That is {number(peak - LIMIT_KW)} kW over the limit"
        if peak > LIMIT_KW
        else f"That is under the limit, but inside the {margin_pct:g}% safety margin"
    )
    when = f"{count(len(needed), 'half hour')} from {slot_time(min(needed))}"
    return f"{start} {where}, so it asked for help in {when}."


def choice_text(choice, carbon_price: float) -> str:
    if choice is None:
        return "The forecast asked for no help, so there was nothing to choose."
    if not choice.orders:
        return "It found no devices it could use."
    if choice.paid:
        carbon = f"counting carbon at £{carbon_price:g} a tonne" if carbon_price else "ignoring carbon"
        how = f"It used incentive mode, where devices are paid, and looked for the cheapest mix, {carbon}."
    else:
        how = "It used emergency mode, so it looked for the fastest mix and ignored price and carbon."
    return f"{how} It chose {choice.kinds()}, with some to spare because not every device answers."


def order_text(choice) -> str:
    devices = count(len(choice.orders), "device")
    if not choice.paid:
        return f"It ordered {devices} to act, at the highest priority. Nobody is paid in an emergency."
    offer = pounds(choice.offered_gbp)
    return f"It agreed times with {devices} and offered {offer} in total if every one answers."


def result_text(choice, summary: dict) -> str:
    asked = count(summary["asked"], "request")
    answered = (
        f"{summary['missed']} of {asked} went unanswered."
        if summary["missed"]
        else "Every request was answered."
    )
    if not summary["over_before"]:
        end = "Load came in lower than forecast, so the help was not needed."
    elif not summary["over_after"]:
        end = "Load stayed under the limit."
    else:
        worst = number(summary["worst_after_kw"])
        end = f"Load still went over for {hours(summary['over_after'])}, by {worst} kW at worst."
    money = f" The owners are due {pounds(summary['cost_gbp'])}." if choice.paid else ""
    return f"{answered} {end}{money}"


def llm_ready() -> bool:
    return bool(os.environ.get("LLM_API_KEY") and os.environ.get("LLM_BASE_URL"))


def reword(text: str, emergency: bool = False, client: httpx.Client | None = None) -> str | None:
    """Ask an OpenAI-compatible service to reword the text. None if it is off or fails."""
    if not llm_ready():
        return None
    money = " This is an emergency, so do not mention money." if emergency else ""
    try:
        response = (client or httpx.Client(timeout=20)).post(
            os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"},
            json={
                "model": os.environ.get("LLM_MODEL", "openai/gpt-oss-20b"),
                "temperature": 0.2,
                "max_tokens": 400,
                "messages": [
                    {
                        "role": "user",
                        "content": "Reword this for a grid operator in one to three plain sentences. "
                        f"Keep every number and add no facts.{money}\n\n{text}",
                    }
                ],
            },
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip() or None
    except (httpx.HTTPError, KeyError, IndexError, AttributeError, ValueError):
        return None
