import hashlib
import json
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx

from app.config import settings
from app.tms.rate_limiter import bucket
from app.tms.reconcile import recorded


class TMSError(Exception):
    def __init__(self, status=502):
        self.status = status
        super().__init__(f"TMS status {status}")


def write_key(awb, action, payload):
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{awb}:{action}:{body}".encode()).hexdigest()


def retry_after(value):
    try:
        return max(0, float(value))
    except ValueError:
        try:
            return max(
                0,
                (
                    parsedate_to_datetime(value) - datetime.now(timezone.utc)
                ).total_seconds(),
            )
        except (TypeError, ValueError, OverflowError):
            return 2


class TMSClient:
    def __init__(self, key=None, transport=None):
        self._key = settings.tms_api_key if key is None else key
        self.tenant = hashlib.sha256(self._key.encode()).hexdigest()
        self.limit = bucket(self.tenant, settings.tms_rate_per_min)
        self.transport = transport

    def request(self, path, *, params=None, payload=None, awb="", action=""):
        headers = {"Authorization": f"Bearer {self._key}"}
        if payload is not None:
            headers["Idempotency-Key"] = write_key(awb, action, payload)
        with httpx.Client(
            base_url=settings.tms_base_url,
            timeout=settings.tms_timeout_seconds,
            transport=self.transport,
            headers=headers,
        ) as http:
            for attempt in range(5):
                self.limit.acquire()
                try:
                    response = (
                        http.get(path, params=params)
                        if payload is None
                        else http.post(path, json=payload)
                    )
                    status = response.status_code
                    if response.is_success:
                        return response.json() if response.content else {}
                    if status == 429:
                        self.limit.pause(
                            retry_after(response.headers.get("Retry-After", "2"))
                        )
                        continue
                    if status < 500:
                        raise TMSError(status)
                except (httpx.TransportError, ValueError):
                    status = 502
                if awb and payload is not None:
                    snapshot = self.shipment(awb)
                    if recorded(snapshot, action, payload, headers["Idempotency-Key"]):
                        return {"reconciled": True}
                if attempt < 4:
                    time.sleep(0.25 * 2**attempt + random.uniform(0, 0.2))
            raise TMSError(status)

    def events(self, awb=None):
        page = 1
        while page is not None:
            params = dict(status="open", page=page, per_page=50)
            if awb:
                params["awb"] = awb
            data = self.request("/v1/ndr", params=params)
            yield from data.get("items", data.get("events", data.get("data", [])))
            page = data.get("next_page")

    def shipment(self, awb):
        return self.request("/v1/shipments/" + quote(awb, safe=""))

    def find(self, awb):
        event = next((e for e in self.events(awb) if e["awb"] == awb), None)
        if event and not (event.get("customer") and event.get("address")):
            data = self.shipment(awb)
            return {**data.get("shipment", data), **event}
        return event

    def serviceable(self, pin):
        try:
            return (
                self.request("/v1/pincodes/" + quote(pin, safe="")).get("serviceable")
                is True
            )
        except TMSError as exc:
            if exc.status in (400, 404, 422):
                return False
            raise

    def writer(self, action, p, local_key):
        """Callback exclusively for apply_outcome."""
        awb = p["awb"]
        route, body = {
            "reattempt": (
                "reattempt",
                dict(
                    date=p["new_slot_date"],
                    slot=p["new_slot_window"],
                    note="Customer confirmed",
                ),
            ),
            "address_update": (
                "address",
                dict(
                    line1=p["address_line"],
                    landmark=p["landmark"],
                    city=p["city"],
                    pincode=p["pincode"],
                ),
            ),
            "prepaid": ("payment-mode", {"mode": "prepaid"}),
            "rto": ("rto", {"reason": "Customer confirmed refusal"}),
            "opt_out": ("opt-out", {}),
        }["address_update" if action == "redirect" else action]
        try:
            result = self.request(
                f"/v1/shipments/{quote(awb, safe='')}/{route}",
                awb=awb,
                action=route,
                payload=body,
            )
            return 200, {"reconciled": bool(result.get("reconciled"))}
        except TMSError as exc:
            return exc.status, {"ok": False}
