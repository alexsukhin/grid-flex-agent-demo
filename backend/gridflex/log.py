"""The activity log. Agents write to it as they work, so it only holds what really ran."""

from .data import slot_time


class Log:
    def __init__(self):
        self.entries: list[dict] = []

    def add(self, slot: int, agent: str, action: str, text: str, details=None, warning=False) -> None:
        """`slot` is the half hour of the replayed day, not the time on the computer's clock."""
        self.entries.append(
            {
                "slot": slot,
                "time": slot_time(slot),
                "agent": agent,
                "action": action,
                "text": text,
                "warning": warning,
                "details": details,
            }
        )
