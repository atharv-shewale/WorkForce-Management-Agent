import math
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.models.wfm import (
    AhtConfiguration,
    DemandIntervalProfile,
    HistoricalDemandRecord,
    OperationalConfig,
    PublicHoliday,
    SeasonalFactor,
    ShrinkageConfiguration,
    WorkloadVolume,
)
from app.services.erlang import DEFAULT_HOURLY_CALL_WEIGHTS, erlang_c_metrics, solve_required_voice_agents


def build_default_interval_weights(interval_minutes: int = 60) -> list[dict[str, float]]:
    """Build 24 (60-min) or 48 (30-min) normalized interval weights."""
    if interval_minutes == 60:
        return [
            {
                "interval_index": i,
                "call_weight": round(DEFAULT_HOURLY_CALL_WEIGHTS[i], 5),
                "email_weight": round(0.5 * DEFAULT_HOURLY_CALL_WEIGHTS[i] + 0.5 / 24.0, 5),
                "ticket_weight": round(0.6 * DEFAULT_HOURLY_CALL_WEIGHTS[i] + 0.4 / 24.0, 5),
            }
            for i in range(24)
        ]

    # 30-minute resolution (48 intervals)
    rows = []
    for i in range(48):
        hr = i // 2
        w_call = DEFAULT_HOURLY_CALL_WEIGHTS[hr] / 2.0
        w_email = (0.5 * DEFAULT_HOURLY_CALL_WEIGHTS[hr] + 0.5 / 24.0) / 2.0
        w_ticket = (0.6 * DEFAULT_HOURLY_CALL_WEIGHTS[hr] + 0.4 / 24.0) / 2.0
        rows.append(
            {
                "interval_index": i,
                "call_weight": round(w_call, 5),
                "email_weight": round(w_email, 5),
                "ticket_weight": round(w_ticket, 5),
            }
        )
    return rows


def generate_interval_demand_plan(
    db: Session,
    *,
    target_date: date,
    interval_minutes: int = 60,
    peak_multiplier: float = 1.0,
) -> dict[str, Any]:
    """
    Generate 30-min or 60-min interval demand & staffing requirements accounting for:
    - Weekday vs Weekend pattern
    - Public holidays
    - Monthly seasonality factor
    - Peak-hour multiplier
    - Erlang C voice + async email/ticket backlog + queue switching penalty
    """
    op_cfg = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    shrink_cfg = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()
    vols = {v.channel: v for v in db.query(WorkloadVolume).filter(WorkloadVolume.is_active.is_(True)).all()}
    ahts = {a.channel: a for a in db.query(AhtConfiguration).filter(AhtConfiguration.is_active.is_(True)).all()}

    is_weekend = target_date.weekday() >= 5
    day_type = "weekend" if is_weekend else "weekday"
    holiday = (
        db.query(PublicHoliday)
        .filter(PublicHoliday.holiday_date == target_date, PublicHoliday.is_active.is_(True))
        .first()
    )
    seasonal = db.query(SeasonalFactor).filter(SeasonalFactor.month_number == target_date.month).first()

    holiday_mult = holiday.demand_multiplier if holiday else 1.0
    seasonal_mult = seasonal.multiplier if seasonal else 1.0

    # Weekend vs weekday volume allocation using weekend_workload_pct
    def _daily_channel_volume(ch_key: str, default_mo: int) -> float:
        row = vols.get(ch_key)
        mo_vol = row.monthly_volume if row else default_mo
        wknd_pct = (row.weekend_workload_pct if row else 20.0) / 100.0
        if is_weekend:
            # ~8.57 weekend days/month
            return (mo_vol * wknd_pct) / 8.57 * holiday_mult * seasonal_mult * peak_multiplier
        # ~21.43 weekday days/month
        return (mo_vol * (1.0 - wknd_pct)) / 21.43 * holiday_mult * seasonal_mult * peak_multiplier

    daily_calls = _daily_channel_volume("calls", 2000)
    daily_emails = _daily_channel_volume("emails", 4000)
    daily_tickets = _daily_channel_volume("tickets", 4000)

    profiles = (
        db.query(DemandIntervalProfile)
        .filter(
            DemandIntervalProfile.interval_minutes == interval_minutes,
            DemandIntervalProfile.day_type == day_type,
        )
        .order_by(DemandIntervalProfile.interval_index)
        .all()
    )
    if not profiles:
        weights_list = build_default_interval_weights(interval_minutes)
    else:
        weights_list = [
            {
                "interval_index": p.interval_index,
                "call_weight": p.call_weight,
                "email_weight": p.email_weight,
                "ticket_weight": p.ticket_weight,
            }
            for p in profiles
        ]

    c_sum = sum(w["call_weight"] for w in weights_list) or 1.0
    e_sum = sum(w["email_weight"] for w in weights_list) or 1.0
    t_sum = sum(w["ticket_weight"] for w in weights_list) or 1.0

    call_aht_min = ahts["calls"].aht_minutes if "calls" in ahts else 7.0
    email_aht_min = ahts["emails"].aht_minutes if "emails" in ahts else 7.0
    ticket_aht_min = ahts["tickets"].aht_minutes if "tickets" in ahts else 10.0
    target_sl = ahts["calls"].target_sla_pct if "calls" in ahts else 80.0
    target_asa = float(ahts["calls"].target_sla_seconds) if "calls" in ahts else 20.0
    max_occ = ahts["calls"].max_occupancy_pct if "calls" in ahts else 85.0
    shrink_pct = shrink_cfg.total_shrinkage_pct if shrink_cfg else 30.0
    eff_factor = max(0.1, 1.0 - shrink_pct / 100.0)
    switch_penalty = (op_cfg.queue_switch_penalty_pct if op_cfg else 6.0) / 100.0

    intervals_per_hour = 60.0 / interval_minutes
    intervals_out = []

    for w in weights_list:
        idx = w["interval_index"]
        total_min = idx * interval_minutes
        hh, mm = divmod(total_min, 60)
        shift_code = "M" if 6 <= hh < 14 else ("E" if 14 <= hh < 22 else "N")

        c_arr = daily_calls * (w["call_weight"] / c_sum)
        e_arr = daily_emails * (w["email_weight"] / e_sum)
        t_arr = daily_tickets * (w["ticket_weight"] / t_sum)

        # Convert interval arrival to equivalent hourly arrival rate for Erlang C
        calls_per_hr_rate = c_arr * intervals_per_hour
        voice_res = solve_required_voice_agents(
            calls_per_hour=calls_per_hr_rate,
            aht_seconds=call_aht_min * 60.0,
            target_sl_pct=target_sl,
            target_asa_seconds=target_asa,
            max_occupancy_pct=max_occ,
        )

        # Async workload hours in this interval (adjusted for multitasking queue switching penalty)
        interval_hours = interval_minutes / 60.0
        async_work_hours = (e_arr * email_aht_min + t_arr * ticket_aht_min) / 60.0
        async_agents_needed = async_work_hours / (interval_hours * (1.0 - switch_penalty))
        total_productive_needed = max(
            voice_res["required_agents"],
            math.ceil(voice_res["traffic_erlangs"] / 0.85 + async_agents_needed),
        )
        total_rostered_needed = math.ceil(total_productive_needed / eff_factor)

        intervals_out.append(
            {
                "interval_index": idx,
                "time_label": f"{hh:02d}:{mm:02d}",
                "shift_code": shift_code,
                "calls": round(c_arr, 2),
                "emails": round(e_arr, 2),
                "tickets": round(t_arr, 2),
                "voice_erlangs": voice_res["traffic_erlangs"],
                "required_voice_agents": voice_res["required_agents"],
                "required_async_agents": round(async_agents_needed, 2),
                "required_productive_total": total_productive_needed,
                "required_rostered_total": total_rostered_needed,
                "projected_sl_pct": voice_res["service_level_pct"],
            }
        )

    return {
        "target_date": target_date.isoformat(),
        "day_type": day_type,
        "interval_minutes": interval_minutes,
        "holiday_name": holiday.name if holiday else None,
        "holiday_multiplier": holiday_mult,
        "seasonal_label": seasonal.label if seasonal else "Standard",
        "seasonal_multiplier": seasonal_mult,
        "peak_multiplier": peak_multiplier,
        "daily_totals": {
            "calls": round(daily_calls, 1),
            "emails": round(daily_emails, 1),
            "tickets": round(daily_tickets, 1),
            "peak_rostered_agents": max(r["required_rostered_total"] for r in intervals_out),
            "peak_voice_agents": max(r["required_voice_agents"] for r in intervals_out),
        },
        "intervals": intervals_out,
    }


def compare_forecast_vs_actual(db: Session, channel: str | None = None) -> dict[str, Any]:
    q = db.query(HistoricalDemandRecord).order_by(HistoricalDemandRecord.record_date, HistoricalDemandRecord.interval_index)
    if channel:
        q = q.filter(HistoricalDemandRecord.channel == channel)
    records = q.all()
    if not records:
        return {"count": 0, "mape_pct": 0.0, "mae": 0.0, "bias_pct": 0.0, "rows": []}

    abs_errors = []
    pct_errors = []
    signed_errors = []
    rows = []
    for r in records:
        err = r.actual_volume - r.forecast_volume
        abs_err = abs(err)
        abs_errors.append(abs_err)
        signed_errors.append(err)
        if r.actual_volume > 0:
            pct_errors.append(abs_err / r.actual_volume * 100.0)
        rows.append(
            {
                "id": r.id,
                "record_date": r.record_date.isoformat(),
                "interval_index": r.interval_index,
                "channel": r.channel,
                "forecast_volume": r.forecast_volume,
                "actual_volume": r.actual_volume,
                "variance": err,
                "actual_aht_minutes": r.actual_aht_minutes,
            }
        )

    total_actual = sum(r.actual_volume for r in records) or 1
    return {
        "count": len(records),
        "mae": round(sum(abs_errors) / len(records), 2),
        "mape_pct": round(sum(pct_errors) / len(pct_errors), 2) if pct_errors else 0.0,
        "bias_pct": round(sum(signed_errors) / total_actual * 100.0, 2),
        "rows": rows,
    }
