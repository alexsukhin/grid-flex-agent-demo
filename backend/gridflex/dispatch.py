"""Beckn-style discover, confirm and status messages.

By default they go to a local stand-in. Set BECKN_URL to post them to a real sandbox;
if that fails, the stand-in answers and the result says so.
"""

import os
import uuid

import httpx

DOMAIN = "beckn.one:DEG:demand-flexibility:1.0"
NAMESPACE = uuid.UUID("5f0c2d5e-6d0b-4c53-9b0e-3f6f1f1d6a10")


def stable_id(*parts) -> str:
    """The same run always produces the same ids."""
    return str(uuid.uuid5(NAMESPACE, "|".join(map(str, parts))))


class LocalNetwork:
    name = "local stand-in"

    def __init__(self, fleet):
        self.fleet = fleet

    def post(self, action: str, body: dict) -> dict:
        if action == "discover":
            return {"beckn:items": [{"beckn:id": d.id, "capacityKW": d.capacity_kw} for d in self.fleet]}
        status = "CONFIRMED" if action == "confirm" else "COMPLETE"
        return {"beckn:orderStatus": status, "beckn:id": body["message"]["order_id"]}


class SandboxNetwork:
    name = "Beckn sandbox"

    def __init__(self, url: str, client: httpx.Client | None = None):
        self.url = url.rstrip("/")
        self.client = client or httpx.Client(timeout=8)

    def post(self, action: str, body: dict) -> dict:
        response = self.client.post(f"{self.url}/{action}", json=body)
        response.raise_for_status()
        return response.json()


def dispatch(fleet, uses: dict[int, list[int]], day: str, key: str, at: str, network=None) -> dict:
    url = os.environ.get("BECKN_URL")
    local = LocalNetwork(fleet)
    network = network or (SandboxNetwork(url) if url else local)
    transaction, order = stable_id(key, "transaction"), stable_id(key, "order")
    slots: dict[int, list[int]] = {}
    for slot, chosen in uses.items():
        for i in chosen:
            slots.setdefault(i, []).append(slot)
    items = [
        {
            "beckn:orderedItem": fleet[i].id,
            "beckn:requestedReduction": fleet[i].capacity_kw,
            "beckn:requestedReductionUnit": "kW",
            "halfHours": used,
        }
        for i, used in sorted(slots.items())
    ]
    bodies = {
        "discover": {"text_search": "Demand flexibility", "date": day},
        "confirm": {"order_id": order, "beckn:orderItems": items},
        "status": {"order_id": order},
    }
    messages, via = [], network.name
    for action, message in bodies.items():
        body = {
            "context": {
                "version": "2.0.0",
                "action": action,
                "domain": DOMAIN,
                "timestamp": f"{day}T{at}:00Z",
                "transaction_id": transaction,
                "message_id": stable_id(key, action),
                "ttl": "PT30S",
            },
            "message": message,
        }
        try:
            reply = network.post(action, body)
        except (httpx.HTTPError, ValueError):
            network, via = local, "local stand-in, because the sandbox did not answer"
            reply = network.post(action, body)
        messages.append({"action": action, "request": body, "reply": reply})
    return {"via": via, "order_id": order, "messages": messages}
