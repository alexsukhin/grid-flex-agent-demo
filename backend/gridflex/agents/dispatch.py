"""Finds devices, sends them the order and asks what was delivered, in Beckn-style messages.

Messages go to a local stand-in unless BECKN_URL is set. If that sandbox fails, the stand-in
answers instead and the log says so.
"""

import os
import uuid

import httpx

from ..data import slot_time
from ..feeder import ISSUED, LIMIT_KW, SETTLED
from ..fleet import Device
from ..log import Log
from ..words import count, listing, number, pounds
from .network import LocalNetwork, SandboxNetwork
from .optimisation import Choice
from .prediction import Prediction

NAMESPACE = uuid.UUID("5f0c2d5e-6d0b-4c53-9b0e-3f6f1f1d6a10")
DOMAIN = "beckn.one:DEG:demand-flexibility:1.0"
PARTY = "ev-charging.sandbox1.com"  # the example participant from the hackathon sandbox


def place(name: str) -> str:
    """"EV chargers, Mill Road" reads better in a list as "Mill Road (EV chargers)"."""
    kind, where = name.split(", ")
    return f"{where} ({kind})"


class DispatchAgent:
    name = "dispatch"

    def __init__(self, log: Log, fleet: list[Device], day: str, key: str, network=None):
        self.log, self.fleet, self.day, self.key = log, fleet, day, key
        self.local = LocalNetwork(fleet)
        url = os.environ.get("BECKN_URL")
        self.network = network or (SandboxNetwork(url) if url else self.local)
        self.order_id = f"order-{self.stable_id('order')}"

    def discover(self) -> list[Device]:
        """Ask who could help. Only devices named in the reply can be chosen."""
        message = {"text_search": "Grid flexibility windows", "date": self.day}
        asked = "Asked the network which devices could help."
        reply = self.exchange("discover", message, ISSUED, asked)
        found = self.read_devices(reply)
        if not found and self.network is not self.local:
            self.use_local("The sandbox listed none of these devices", ISSUED)
            reply = self.local.post("discover", self.body("discover", message, ISSUED))
            found = self.read_devices(reply)
        total = number(sum(d.capacity_kw for d in found))
        text = f"{count(len(found), 'device')} replied, with {total} kW between them."
        self.log.add(ISSUED, self.name, "discover_received", text, reply)
        return found

    def read_devices(self, reply: dict) -> list[Device]:
        known = {d.id: d for d in self.fleet}
        try:
            catalogs = reply["message"]["catalogs"]
            ids = [item["beckn:id"] for catalog in catalogs for item in catalog["beckn:items"]]
        except (KeyError, TypeError):
            return []
        return [known[i] for i in ids if i in known]

    def confirm(self, choice: Choice, prediction: Prediction) -> None:
        devices = count(len(choice.orders), "device")
        terms = (
            f"offering {pounds(choice.offered_gbp)}"
            if choice.paid
            else "at the highest priority, with no payment"
        )
        message = {"order": self.order(choice, prediction)}
        reply = self.exchange("confirm", message, ISSUED, f"Sent the order to {devices}, {terms}.")
        self.log.add(ISSUED, self.name, "confirm_received", "The order was confirmed.", reply)

    def order(self, choice: Choice, prediction: Prediction) -> dict:
        items = []
        for line, (device, slots) in enumerate(choice.orders, 1):
            activation = {
                "@type": "beckn:DemandFlexibilityActivation",
                "beckn:requestedReduction": device.capacity_kw,
                "beckn:requestedReductionUnit": "kW",
                "halfHours": [slot_time(s) for s in slots],
            }
            if choice.paid:
                activation["pricePencePerKWh"] = device.price_p
            items.append(
                {
                    "@type": "beckn:OrderItem",
                    "beckn:lineId": f"activation-{line}",
                    "beckn:orderedItem": device.id,
                    "beckn:orderItemAttributes": activation,
                }
            )
        order = {
            "@type": "beckn:Order",
            "beckn:id": self.order_id,
            "beckn:orderStatus": "PENDING",
            "beckn:orderItems": items,
            "beckn:fulfillment": {
                "@type": "beckn:Fulfillment",
                "beckn:mode": "DEMAND_RESPONSE",
                "beckn:deliveryAttributes": {
                    "@type": "beckn:DemandFlexibilityEvent",
                    "beckn:eventId": f"df-event-{self.stable_id('event')}",
                    "beckn:eventType": "peak_demand_surge",
                    "beckn:eventSeverity": "medium" if choice.paid else "high",
                    "beckn:eventStartTime": self.clock(ISSUED),
                    "beckn:eventEndTime": self.clock(SETTLED),
                    "beckn:totalRequestedReduction": round(max(prediction.need_kw.values())),
                    "beckn:totalRequestedReductionUnit": "kW",
                },
            },
            "beckn:orderAttributes": {
                "@type": "beckn:DemandFlexibilityOrder",
                "beckn:orderType": "resource_activation" if choice.paid else "emergency_curtailment",
                "beckn:priority": "normal" if choice.paid else "highest",
            },
        }
        if choice.paid:
            order["beckn:payment"] = {
                "@type": "beckn:Payment",
                "beckn:status": "PENDING",
                "beckn:paymentAttributes": {
                    "@type": "beckn:DemandFlexibilityIncentive",
                    "beckn:totalEstimatedIncentive": round(choice.offered_gbp, 2),
                    "beckn:currency": "GBP",
                },
            }
        return order

    def report(self, slot: int, uses: list[dict], after_kw: float) -> None:
        """Log one half hour of the evening: who was called and who answered."""
        missed = [place(u["name"]) for u in uses if not u["responded"]]
        answered = f"No answer from {listing(missed)}" if missed else "All answered"
        off = number(sum(u["kw"] for u in uses if u["responded"]))
        room = LIMIT_KW - after_kw
        side = "under" if room >= 0 else "over"
        self.log.add(
            slot,
            self.name,
            "devices_called",
            f"Called {count(len(uses), 'device')}. {answered}. {off} kW came off, "
            f"leaving load {number(abs(room))} kW {side} the limit.",
            {"called": [{"id": u["id"], "kw": u["kw"], "answered": u["responded"]} for u in uses]},
            warning=bool(missed),
        )

    def settle(self, summary: dict, paid: bool) -> None:
        self.local.delivered = {
            "deliveredKWh": summary["removed_kwh"],
            "requestsAnswered": summary["asked"] - summary["missed"],
            "requestsMissed": summary["missed"],
        }
        if paid:
            due = {"beckn:status": "DUE", "amount": summary["cost_gbp"], "beckn:currency": "GBP"}
            self.local.delivered["beckn:payment"] = due
        message = {"order_id": self.order_id}
        reply = self.exchange("status", message, SETTLED, "Asked what was delivered.")
        money = (
            f"{pounds(summary['cost_gbp'])} is due to the owners."
            if paid
            else "Nothing is due, because it was an emergency."
        )
        text = f"{number(summary['removed_kwh'])} kWh was delivered. {money}"
        self.log.add(SETTLED, self.name, "status_received", text, reply)

    # Messages

    def stable_id(self, part: str) -> str:
        """The same run always produces the same ids."""
        return str(uuid.uuid5(NAMESPACE, f"{self.key}|{part}"))

    def clock(self, slot: int) -> str:
        return f"{self.day}T{slot_time(slot)}:00Z"

    def body(self, action: str, message: dict, slot: int) -> dict:
        context = {
            "version": "2.0.0",
            "action": action,
            "domain": DOMAIN,
            "timestamp": self.clock(slot),
            "transaction_id": self.stable_id("transaction"),
            "message_id": self.stable_id(action),
            "bap_id": PARTY,
            "bap_uri": f"https://{PARTY}/bap",
            "bpp_id": PARTY,
            "bpp_uri": f"https://{PARTY}/bpp",
            "ttl": "PT30S",
        }
        return {"context": context, "message": message}

    def exchange(self, action: str, message: dict, slot: int, text: str) -> dict:
        body = self.body(action, message, slot)
        self.log.add(slot, self.name, f"{action}_sent", text, body)
        try:
            return self.network.post(action, body)
        except (httpx.HTTPError, ValueError):
            self.use_local("The sandbox did not answer", slot)
            return self.network.post(action, body)

    def use_local(self, why: str, slot: int) -> None:
        self.network = self.local
        text = f"{why}, so the local stand-in replied."
        self.log.add(slot, self.name, "stand_in_used", text, warning=True)
