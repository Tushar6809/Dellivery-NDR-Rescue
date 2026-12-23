from sqlalchemy import func
from sqlmodel import Session, select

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
    total_ndrs = session.exec(select(func.count(NDREvent.id))).one() or 0
    contacted = session.exec(select(func.count(Conversation.id))).one() or 0
    resolved = (
        session.exec(
            select(func.count(Conversation.id)).where(Conversation.state == "RESOLVED")
        ).one()
        or 0
    )

    rescued_pct = round((resolved / contacted) * 100, 1) if contacted > 0 else 0.0

    resolved_rows = session.exec(
        select(Conversation.started_at, Conversation.closed_at).where(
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
                TimelineEvent.type == "TMS_WRITE_FAILED"
            )
        ).one()
        or 0
    )
    reconciliations = (
        session.exec(
            select(func.count(TimelineEvent.id)).where(
                TimelineEvent.type == "TMS_WRITE_RECONCILED"
            )
        ).one()
        or 0
    )
    escalations = (
        session.exec(
            select(func.count(NDREvent.id)).where(NDREvent.state == "ESCALATED")
        ).one()
        or 0
    )
    opt_outs = session.exec(select(func.count(OptOut.phone))).one() or 0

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
