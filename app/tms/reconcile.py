EVENTS = {
    "reattempt": {"reattempt", "reattempt_scheduled", "rescheduled"},
    "address": {"address", "address_updated", "address_update"},
    "payment-mode": {
        "payment_mode",
        "payment_mode_changed",
        "payment_link_sent",
        "prepaid",
    },
    "rto": {"rto", "rto_confirmed", "rto_initiated"},
    "opt-out": {"opt_out", "opted_out"},
}


def recorded(shipment, action, payload, key):
    for event in shipment.get("timeline", []):
        if not isinstance(event, dict):
            continue
        detail = (
            event.get("payload") or event.get("data") or event.get("detail") or event
        )
        if not isinstance(detail, dict):
            detail = event
        token = event.get("idempotency_key") or detail.get("idempotency_key")
        if token:
            if token == key:
                return True
            continue
        kind = event.get("type") or event.get("action") or event.get("event") or ""
        if kind.lower().replace("-", "_") not in EVENTS[action]:
            continue
        # The sandbox also uses free-text detail and structured current state.
        if action == "payment-mode" and (
            shipment.get("payment_mode") == "PREPAID" or shipment.get("payment_link")
        ):
            return True
        if action == "rto" and "RTO" in shipment.get("status", ""):
            return True
        current = (
            shipment.get(
                {"address": "address", "reattempt": "next_attempt"}.get(action, "")
            )
            or {}
        )
        if current and all(
            current.get(k) == v for k, v in payload.items() if k != "note"
        ):
            return True
        if all(detail.get(k) == v for k, v in payload.items() if k != "note"):
            return True
    return False
