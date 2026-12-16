"""Small helpers for writing plain sentences."""


def number(value: float) -> str:
    return f"{value:,.0f}"


def pounds(value: float) -> str:
    return f"£{value:,.0f}" if value >= 100 else f"£{value:,.2f}"


def count(n: int, one: str, many: str | None = None) -> str:
    return f"{number(n)} {one if n == 1 else many or one + 's'}"


def listing(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def hours(half_hours: int) -> str:
    if half_hours == 1:
        return "half an hour"
    text = f"{half_hours / 2:g}"
    return f"{text} hour" if text == "1" else f"{text} hours"
