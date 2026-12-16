"""Where Beckn-style messages go: a stand-in inside this program, or a real sandbox."""

import httpx

from ..fleet import Device


class LocalNetwork:
    """Answers for the simulated devices. Nothing leaves the program."""

    name = "local stand-in"

    def __init__(self, fleet: list[Device]):
        self.fleet = fleet
        self.delivered: dict = {}  # set once the evening has been replayed

    def post(self, action: str, body: dict) -> dict:
        if action == "discover":
            message = {"catalogs": [{"beckn:items": [self.item(d) for d in self.fleet]}]}
        elif action == "confirm":
            order = {"beckn:id": body["message"]["order"]["beckn:id"], "beckn:orderStatus": "CONFIRMED"}
            message = {"order": order}
        else:
            order = {"beckn:id": body["message"]["order_id"], "beckn:orderStatus": "COMPLETE"}
            message = {"order": order | self.delivered}
        return {"context": body["context"] | {"action": f"on_{action}"}, "message": message}

    @staticmethod
    def item(device: Device) -> dict:
        return {
            "@type": "beckn:Item",
            "beckn:id": device.id,
            "beckn:descriptor": {"schema:name": device.name},
            "beckn:itemAttributes": {
                "capacityKW": device.capacity_kw,
                "pricePencePerKWh": device.price_p,
                "responseTimeSeconds": device.response_s,
                "maxHalfHours": device.max_slots,
                "reliability": device.reliability,
            },
        }


class SandboxNetwork:
    name = "Beckn sandbox"

    def __init__(self, url: str, client: httpx.Client | None = None):
        self.url = url.rstrip("/")
        self.client = client or httpx.Client(timeout=8)

    def post(self, action: str, body: dict) -> dict:
        response = self.client.post(f"{self.url}/{action}", json=body)
        response.raise_for_status()
        return response.json()
