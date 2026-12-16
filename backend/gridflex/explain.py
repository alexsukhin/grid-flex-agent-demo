"""Plain sentences about a run. A language model may reword them, but is never needed."""

import os

import httpx


def number(value: float) -> str:
    return f"{value:,.0f}"


def hours(half_hours: int) -> str:
    if half_hours == 1:
        return "half an hour"
    whole, half = divmod(half_hours, 2)
    text = f"{whole}{'.5' if half else ''}"
    return f"{text} hour" if text == "1" else f"{text} hours"


def explain(run: dict) -> str:
    s, limit = run["summary"], run["limit_kw"]
    if not s["over_before"]:
        start = f"Load peaked at {number(s['peak_kw'])} kW at {s['peak_time']}, under the limit all day."
    else:
        start = (
            f"Without help, the feeder would have been over its limit for {hours(s['over_before'])}, "
            f"peaking {number(s['peak_kw'] - limit)} kW above it at {s['peak_time']}."
        )
    if not s["asked"]:
        why = ", because its forecast was too low" if s["over_before"] else ""
        return start + f" The {run['issued']} plan did not ask any devices to help{why}."
    middle = (
        f" The {run['issued']} plan asked {s['devices']} of {s['fleet']} devices to help"
        + (f", and {s['missed']} of {s['asked']} requests went unanswered." if s["missed"] else ".")
    )
    if not s["over_before"]:
        end = " They turned out not to be needed."
    elif not s["over_after"]:
        end = " Load stayed under the limit."
    else:
        end = (
            f" Load still went over for {hours(s['over_after'])}, "
            f"by {number(s['worst_after_kw'])} kW at worst."
        )
    if s["short_kw"]:
        end += f" The fleet was {number(s['short_kw'])} kW too small for the plan."
    return start + middle + end


def llm_ready() -> bool:
    return bool(os.environ.get("LLM_API_KEY") and os.environ.get("LLM_BASE_URL"))


def reword(text: str, client: httpx.Client | None = None) -> str | None:
    """Ask an OpenAI-compatible service to reword the text. None if it is off or fails."""
    if not llm_ready():
        return None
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
                        "content": "Reword this for a grid operator in two or three plain sentences. "
                        "Keep every number and add no facts.\n\n" + text,
                    }
                ],
            },
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip() or None
    except (httpx.HTTPError, KeyError, IndexError, AttributeError, ValueError):
        return None
