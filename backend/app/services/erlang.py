import math
from typing import Any


DEFAULT_HOURLY_CALL_WEIGHTS = [
    0.015, 0.010, 0.008, 0.008, 0.012, 0.020,  # 00-05 (Night)
    0.035, 0.055, 0.075, 0.085, 0.085, 0.078,  # 06-11 (Morning)
    0.068, 0.072, 0.075, 0.068, 0.058, 0.048,  # 12-17 (Afternoon/Evening)
    0.038, 0.030, 0.024, 0.018, 0.012, 0.007,  # 18-23 (Evening/Night)
]


def erlang_c_metrics(
    calls_per_hour: float,
    aht_seconds: float,
    agents: int,
    target_asa_seconds: float = 20.0,
    patience_seconds: float = 120.0,
) -> dict[str, float]:
    """Compute overflow-safe Erlang C queueing metrics for a given agent count."""
    if calls_per_hour <= 0 or aht_seconds <= 0:
        return {
            "traffic_erlangs": 0.0,
            "prob_wait_pct": 0.0,
            "service_level_pct": 100.0,
            "asa_seconds": 0.0,
            "occupancy_pct": 0.0,
            "abandonment_rate_pct": 0.0,
        }

    traffic_a = (calls_per_hour * aht_seconds) / 3600.0
    if agents <= traffic_a:
        return {
            "traffic_erlangs": round(traffic_a, 3),
            "prob_wait_pct": 100.0,
            "service_level_pct": 0.0,
            "asa_seconds": 9999.0,
            "occupancy_pct": 100.0,
            "abandonment_rate_pct": 100.0,
        }

    # Overflow-safe Erlang B recursion -> Erlang C
    b = 1.0
    for k in range(1, agents + 1):
        b = (traffic_a * b) / (k + traffic_a * b)

    denom = agents - traffic_a * (1.0 - b)
    prob_wait = (agents * b) / denom if denom > 0 else 1.0
    prob_wait = max(0.0, min(1.0, prob_wait))

    sl = 1.0 - prob_wait * math.exp(-(agents - traffic_a) * (target_asa_seconds / aht_seconds))
    sl = max(0.0, min(1.0, sl))

    asa = (prob_wait * aht_seconds) / (agents - traffic_a)
    occupancy = traffic_a / agents
    abandonment = prob_wait * (1.0 - math.exp(-asa / max(1.0, patience_seconds)))

    return {
        "traffic_erlangs": round(traffic_a, 3),
        "prob_wait_pct": round(prob_wait * 100.0, 2),
        "service_level_pct": round(sl * 100.0, 2),
        "asa_seconds": round(asa, 2),
        "occupancy_pct": round(occupancy * 100.0, 2),
        "abandonment_rate_pct": round(abandonment * 100.0, 2),
    }


def solve_required_voice_agents(
    calls_per_hour: float,
    aht_seconds: float,
    target_sl_pct: float = 80.0,
    target_asa_seconds: float = 20.0,
    max_occupancy_pct: float = 85.0,
    max_abandonment_pct: float = 5.0,
    patience_seconds: float = 120.0,
) -> dict[str, Any]:
    if calls_per_hour <= 0:
        metrics = erlang_c_metrics(0, aht_seconds, 1, target_asa_seconds, patience_seconds)
        return {"required_agents": 1, **metrics}

    traffic_a = (calls_per_hour * aht_seconds) / 3600.0
    n = max(1, math.floor(traffic_a) + 1)
    while n < 500:
        metrics = erlang_c_metrics(calls_per_hour, aht_seconds, n, target_asa_seconds, patience_seconds)
        if (
            metrics["service_level_pct"] >= target_sl_pct
            and metrics["occupancy_pct"] <= max_occupancy_pct
            and metrics["abandonment_rate_pct"] <= max_abandonment_pct
        ):
            return {"required_agents": n, **metrics}
        n += 1

    metrics = erlang_c_metrics(calls_per_hour, aht_seconds, n, target_asa_seconds, patience_seconds)
    return {"required_agents": n, **metrics}


def simulate_hourly_operations(
    *,
    monthly_calls: int = 2000,
    monthly_emails: int = 4000,
    monthly_tickets: int = 4000,
    call_aht_minutes: float = 7.0,
    email_aht_minutes: float = 7.0,
    ticket_aht_minutes: float = 10.0,
    target_sl_pct: float = 80.0,
    target_asa_seconds: float = 20.0,
    max_occupancy_pct: float = 85.0,
    max_abandonment_pct: float = 5.0,
    shrinkage_pct: float = 30.0,
    hourly_weights: list[float] | None = None,
    scheduled_agents_by_shift: dict[str, int] | None = None,
    peak_day_multiplier: float = 1.25,
) -> dict[str, Any]:
    """
    24-hour operational demand & queueing simulation:
    - Voice calls via Erlang C with peak-day factor.
    - Emails & Tickets via hourly backlog & ageing carry-over model.
    - Compares required concurrent staff vs scheduled shift headcount (after shrinkage).
    """
    weights = hourly_weights if hourly_weights and len(hourly_weights) == 24 else DEFAULT_HOURLY_CALL_WEIGHTS
    weight_sum = sum(weights) or 1.0
    norm_weights = [w / weight_sum for w in weights]

    days_in_month = 30.0
    daily_calls = (monthly_calls / days_in_month) * peak_day_multiplier
    daily_emails = (monthly_emails / days_in_month) * peak_day_multiplier
    daily_tickets = (monthly_tickets / days_in_month) * peak_day_multiplier

    call_aht_sec = call_aht_minutes * 60.0
    effective_factor = max(0.1, 1.0 - shrinkage_pct / 100.0)
    shift_agents = scheduled_agents_by_shift or {"M": 3, "E": 3, "N": 2}

    email_backlog = 0.0
    ticket_backlog = 0.0
    hourly_rows = []

    peak_voice_agents = 0
    peak_total_agents = 0
    peak_hour = 0

    for hour in range(24):
        if 6 <= hour < 14:
            shift_code = "M"
        elif 14 <= hour < 22:
            shift_code = "E"
        else:
            shift_code = "N"

        w = norm_weights[hour]
        calls_hr = daily_calls * w
        emails_hr = daily_emails * w
        tickets_hr = daily_tickets * w

        voice_res = solve_required_voice_agents(
            calls_per_hour=calls_hr,
            aht_seconds=call_aht_sec,
            target_sl_pct=target_sl_pct,
            target_asa_seconds=target_asa_seconds,
            max_occupancy_pct=max_occupancy_pct,
            max_abandonment_pct=max_abandonment_pct,
        )
        req_voice = voice_res["required_agents"]

        # Async workload hours arriving this hour
        async_hours_needed = (emails_hr * email_aht_minutes + tickets_hr * ticket_aht_minutes) / 60.0
        req_async_agents = math.ceil(async_hours_needed / effective_factor) if async_hours_needed > 0 else 0
        # Minimum 1 concurrent agent for continuous 24x7 monitoring if any async backlog exists
        req_total_productive = max(req_voice, math.ceil((voice_res["traffic_erlangs"] + async_hours_needed) / 0.85))
        req_total_rostered = math.ceil(req_total_productive / effective_factor)

        scheduled_raw = shift_agents.get(shift_code, 2)
        scheduled_effective = round(scheduled_raw * effective_factor, 2)

        # Available async capacity in this hour after servicing voice traffic
        voice_hours_consumed = voice_res["traffic_erlangs"]
        available_async_hours = max(0.0, scheduled_effective - voice_hours_consumed)

        email_backlog += emails_hr
        ticket_backlog += tickets_hr

        # Priority split: 60% tickets (higher SLA sensitivity / ageing), 40% emails
        ticket_cap_items = (available_async_hours * 0.60 * 60.0) / max(1.0, ticket_aht_minutes)
        email_cap_items = (available_async_hours * 0.40 * 60.0) / max(1.0, email_aht_minutes)

        tickets_processed = min(ticket_backlog, ticket_cap_items)
        emails_processed = min(email_backlog, email_cap_items)
        ticket_backlog = max(0.0, ticket_backlog - tickets_processed)
        email_backlog = max(0.0, email_backlog - emails_processed)

        # Voice performance at actual scheduled effective agents (rounded floor min 1)
        actual_voice_pool = max(1, math.floor(scheduled_effective))
        actual_sl = erlang_c_metrics(calls_hr, call_aht_sec, actual_voice_pool, target_asa_seconds)

        if req_voice > peak_voice_agents:
            peak_voice_agents = req_voice
        if req_total_rostered > peak_total_agents:
            peak_total_agents = req_total_rostered
            peak_hour = hour

        hourly_rows.append(
            {
                "hour": hour,
                "hour_label": f"{hour:02d}:00",
                "shift_code": shift_code,
                "calls_arriving": round(calls_hr, 2),
                "emails_arriving": round(emails_hr, 2),
                "tickets_arriving": round(tickets_hr, 2),
                "traffic_erlangs": voice_res["traffic_erlangs"],
                "required_voice_agents": req_voice,
                "required_async_agents": req_async_agents,
                "required_total_rostered": req_total_rostered,
                "scheduled_raw_agents": scheduled_raw,
                "scheduled_effective_agents": scheduled_effective,
                "coverage_gap": round(scheduled_raw - req_total_rostered, 2),
                "target_met_sl_pct": voice_res["service_level_pct"],
                "projected_actual_sl_pct": actual_sl["service_level_pct"],
                "projected_asa_seconds": actual_sl["asa_seconds"],
                "projected_occupancy_pct": actual_sl["occupancy_pct"],
                "projected_abandonment_pct": actual_sl["abandonment_rate_pct"],
                "email_backlog_end": round(email_backlog, 2),
                "ticket_backlog_end": round(ticket_backlog, 2),
            }
        )

    # Ageing priority buckets based on end-of-day carry-over
    total_backlog = email_backlog + ticket_backlog
    ageing_buckets = [
        {"bucket": "0-4 hours (P1/P2 Active)", "emails": round(email_backlog * 0.55, 1), "tickets": round(ticket_backlog * 0.50, 1), "priority": "Normal"},
        {"bucket": "4-12 hours (Approaching SLA)", "emails": round(email_backlog * 0.30, 1), "tickets": round(ticket_backlog * 0.32, 1), "priority": "High"},
        {"bucket": "12-24 hours (Urgent)", "emails": round(email_backlog * 0.10, 1), "tickets": round(ticket_backlog * 0.13, 1), "priority": "Critical"},
        {"bucket": ">24 hours (SLA Breach Risk)", "emails": round(email_backlog * 0.05, 1), "tickets": round(ticket_backlog * 0.05, 1), "priority": "Escalated"},
    ]

    return {
        "summary": {
            "peak_hour": f"{peak_hour:02d}:00",
            "peak_voice_agents_required": peak_voice_agents,
            "peak_total_rostered_required": peak_total_agents,
            "avg_projected_sl_pct": round(sum(r["projected_actual_sl_pct"] for r in hourly_rows) / 24.0, 2),
            "avg_projected_occupancy_pct": round(sum(r["projected_occupancy_pct"] for r in hourly_rows) / 24.0, 2),
            "avg_projected_abandonment_pct": round(sum(r["projected_abandonment_pct"] for r in hourly_rows) / 24.0, 2),
            "end_of_day_email_backlog": round(email_backlog, 2),
            "end_of_day_ticket_backlog": round(ticket_backlog, 2),
            "total_end_of_day_backlog": round(total_backlog, 2),
        },
        "hourly_profile": hourly_rows,
        "ageing_buckets": ageing_buckets,
    }
