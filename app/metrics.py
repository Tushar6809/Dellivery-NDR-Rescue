from sqlalchemy import func
from sqlmodel import Session, select

from data.seed import DEMO_PREFIX
from app.models import Conversation, NDREvent, OptOut, TimelineEvent


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac, 2)


def compute_metrics(session: Session) -> dict:
    """Compute console KPIs and operational counters from SQL."""
    live_ndr = ~NDREvent.awb.startswith(DEMO_PREFIX)
    live_conversation = ~Conversation.awb.startswith(DEMO_PREFIX)
    live_event = ~TimelineEvent.awb.startswith(DEMO_PREFIX)
    total_ndrs = session.exec(select(func.count(NDREvent.id)).where(live_ndr)).one()
    contacted, resolved = session.exec(
        select(func.count(Conversation.id),
               func.count(Conversation.id).filter(Conversation.state == "RESOLVED"))
        .where(live_conversation)
    ).one()
    rescued_pct = round(100 * resolved / contacted, 1) if contacted else 0.0

    resolved_rows = session.exec(
        select(Conversation.started_at, Conversation.closed_at).where(
            live_conversation,
            Conversation.state == "RESOLVED",
            Conversation.closed_at.is_not(None),
        )
    ).all()
    durations_min = sorted(
        max(0.0, (closed_at - started_at).total_seconds() / 60.0)
        for started_at, closed_at in resolved_rows
        if started_at and closed_at
    )

    tms_write_failures = (
        session.exec(
            select(func.count(TimelineEvent.id)).where(
                live_event,
                TimelineEvent.type == "TMS_WRITE_FAILED"
            )
        ).one()
        or 0
    )
    reconciliations = (
        session.exec(
            select(func.count(TimelineEvent.id)).where(
                live_event,
                TimelineEvent.type == "TMS_WRITE_RECONCILED"
            )
        ).one()
        or 0
    )
    escalations = (
        session.exec(
            select(func.count(NDREvent.id)).where(live_ndr, NDREvent.state == "ESCALATED")
        ).one()
        or 0
    )
    opt_outs = session.exec(select(func.count(OptOut.phone)).where(
        ~OptOut.source_conversation_id.startswith(DEMO_PREFIX))).one() or 0

    return {
        "total_ndrs": total_ndrs,
        "contacted": contacted,
        "resolved": resolved,
        "rescued_pct": rescued_pct,
        "median_resolve_minutes": _percentile(durations_min, 0.5),
        "p90_resolve_minutes": _percentile(durations_min, 0.9),
        "tms_write_failures": tms_write_failures,
        "reconciliations": reconciliations,
        "escalations": escalations,
        "opt_outs": opt_outs,
    }
