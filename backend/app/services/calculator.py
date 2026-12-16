import math
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session, joinedload

from app.models.wfm import (
    AhtConfiguration,
    Employee,
    OperationalConfig,
    OvertimeRequest,
    RosterVersion,
    Shift,
    ShiftAssignment,
    ShrinkageConfiguration,
    WorkforceCalculation,
    WorkloadVolume,
)
from app.services.erlang import simulate_hourly_operations


@dataclass
class ChannelInput:
    channel: str
    display_name: str
    monthly_volume: int
    aht_minutes: float


def compute_workforce_metrics(
    channels: list[ChannelInput],
    *,
    weekly_working_hours: float = 40.0,
    weekly_working_days: int = 5,
    num_shifts: int = 3,
    shrinkage_pct: float = 30.0,
    planned_leave_pct: float = 10.0,
    breaks_pct: float = 10.0,
    training_meetings_pct: float = 5.0,
    unplanned_absence_pct: float = 5.0,
    required_agents_per_shift: int = 2,
    safety_buffer_agents: int = 0,
    active_employees_count: int = 0,
    actual_rostered_employees: int | None = None,
    actual_rostered_weekly_hours: float | None = None,
    approved_overtime_monthly_hours: float = 0.0,
    avg_productivity_multiplier: float = 1.0,
    queue_switch_penalty_pct: float = 0.0,
    interval_peak_concurrent_agents: int | None = None,
    interval_shift_floors: dict[str, int] | None = None,
) -> dict[str, Any]:
    if not (0 <= shrinkage_pct < 100):
        raise ValueError("Shrinkage percentage must be between 0 and 99.9")
    if weekly_working_hours <= 0 or weekly_working_days <= 0 or num_shifts <= 0:
        raise ValueError("Working hours, working days, and number of shifts must be positive")

    shrinkage_ratio = shrinkage_pct / 100.0
    effective_factor = 1.0 - shrinkage_ratio
    skill_efficiency = max(0.25, avg_productivity_multiplier * (1.0 - queue_switch_penalty_pct / 100.0))

    channel_breakdown = []
    total_volume = 0
    total_workload_exact = 0.0

    for item in channels:
        workload_exact = (item.monthly_volume * item.aht_minutes) / 60.0
        total_volume += item.monthly_volume
        total_workload_exact += workload_exact
        channel_breakdown.append(
            {
                "channel": item.channel,
                "display_name": item.display_name,
                "monthly_volume": item.monthly_volume,
                "aht_minutes": round(item.aht_minutes, 2),
                "workload_hours": round(workload_exact, 2),
                "workload_hours_exact": workload_exact,
            }
        )

    for row in channel_breakdown:
        row["share_pct"] = (
            round((row["workload_hours_exact"] / total_workload_exact) * 100, 2)
            if total_workload_exact > 0
            else 0.0
        )

    gross_monthly_hours_per_agent = weekly_working_hours * (52.0 / 12.0)
    productive_capacity_exact = gross_monthly_hours_per_agent * effective_factor * skill_efficiency

    # 1. Workload-based headcount
    raw_workload_headcount = (
        total_workload_exact / productive_capacity_exact if productive_capacity_exact > 0 else 0.0
    )
    workload_based_headcount = math.ceil(raw_workload_headcount - 1e-9) if raw_workload_headcount > 0 else 0

    # 2. Minimum 24x7 coverage headcount
    weekly_shift_slots_needed = required_agents_per_shift * num_shifts * 7
    effective_shifts_per_agent_week = weekly_working_days * effective_factor
    raw_coverage_headcount = (
        weekly_shift_slots_needed / effective_shifts_per_agent_week
        if effective_shifts_per_agent_week > 0
        else 0.0
    )
    coverage_based_headcount = math.ceil(raw_coverage_headcount - 1e-9) if raw_coverage_headcount > 0 else 0
    physical_min_headcount = math.ceil((weekly_shift_slots_needed / weekly_working_days) - 1e-9)

    # 3. Interval-based staffing requirement (derived from Erlang C + async intervals)
    if interval_shift_floors:
        weekly_interval_slots = sum(interval_shift_floors.values()) * 7
        interval_based_headcount = math.ceil(
            (weekly_interval_slots / max(0.1, effective_shifts_per_agent_week)) - 1e-9
        )
    elif interval_peak_concurrent_agents is not None:
        # Peak concurrent required agents across shifts scaled for 7 days / 5 workdays / shrinkage
        interval_based_headcount = math.ceil(
            ((interval_peak_concurrent_agents * num_shifts * 7) / max(0.1, effective_shifts_per_agent_week)) - 1e-9
        )
    else:
        interval_based_headcount = coverage_based_headcount

    # 4. Actual rostered staffing
    rostered_count = actual_rostered_employees if actual_rostered_employees is not None else active_employees_count

    base_recommended = max(workload_based_headcount, coverage_based_headcount, interval_based_headcount)
    recommended_headcount = base_recommended + max(0, safety_buffer_agents)

    # Hours Waterfall (no double-counting of offs, shrinkage, leave, breaks, training)
    # Paid hours = Active base hours + approved overtime
    paid_hours = round(active_employees_count * gross_monthly_hours_per_agent + approved_overtime_monthly_hours, 2)
    if actual_rostered_weekly_hours is not None:
        scheduled_hours = round(actual_rostered_weekly_hours * (52.0 / 12.0) + approved_overtime_monthly_hours, 2)
    else:
        scheduled_hours = paid_hours

    absence_ratio = min(0.95, (planned_leave_pct + unplanned_absence_pct) / 100.0)
    non_handling_shrink_ratio = min(0.95, (breaks_pct + training_meetings_pct) / 100.0)
    # Available hours = Scheduled hours minus leave/unplanned absence (attendance availability)
    available_hours = round(scheduled_hours * (1.0 - absence_ratio), 2)
    # Productive hours = Scheduled hours * (1 - total_shrinkage) * skill efficiency
    # (uses total shrinkage directly without subtracting leave twice)
    productive_hours = round(scheduled_hours * effective_factor * skill_efficiency, 2)
    handling_hours = round(total_workload_exact, 2)

    occupancy_pct = round(min(100.0, (handling_hours / productive_hours) * 100.0), 2) if productive_hours > 0 else 0.0
    utilization_pct = round(min(100.0, (handling_hours / paid_hours) * 100.0), 2) if paid_hours > 0 else 0.0

    # Concurrent staffing reality check
    gross_shifts_per_week = rostered_count * weekly_working_days
    effective_shifts_per_week = gross_shifts_per_week * effective_factor
    avg_gross_per_shift = gross_shifts_per_week / (num_shifts * 7) if num_shifts > 0 else 0.0
    avg_effective_per_shift = effective_shifts_per_week / (num_shifts * 7) if num_shifts > 0 else 0.0
    available_monthly_capacity = productive_hours
    capacity_gap_hours = available_monthly_capacity - total_workload_exact
    staffing_gap_headcount = recommended_headcount - rostered_count

    return {
        "channels": channel_breakdown,
        "total_monthly_volume": total_volume,
        "total_workload_hours": round(total_workload_exact, 2),
        "total_workload_hours_exact": total_workload_exact,
        "weekly_working_hours": weekly_working_hours,
        "weekly_working_days": weekly_working_days,
        "num_shifts": num_shifts,
        "shrinkage_pct": round(shrinkage_pct, 2),
        "gross_monthly_hours_per_agent": round(gross_monthly_hours_per_agent, 2),
        "productive_capacity_per_agent": round(productive_capacity_exact, 2),
        "productive_capacity_per_agent_exact": productive_capacity_exact,
        "raw_workload_headcount": round(raw_workload_headcount, 2),
        # Four independent headcount metrics
        "workload_based_headcount": workload_based_headcount,
        "coverage_based_headcount": coverage_based_headcount,
        "interval_based_headcount": interval_based_headcount,
        "actual_rostered_headcount": rostered_count,
        "four_pillars": {
            "workload_headcount": workload_based_headcount,
            "minimum_coverage_headcount": coverage_based_headcount,
            "interval_staffing_headcount": interval_based_headcount,
            "actual_rostered_headcount": rostered_count,
        },
        # Clear hours & efficiency waterfall
        "hours_waterfall": {
            "paid_hours": paid_hours,
            "scheduled_hours": scheduled_hours,
            "available_hours": available_hours,
            "productive_hours": productive_hours,
            "handling_hours": handling_hours,
            "occupancy_pct": occupancy_pct,
            "utilization_pct": utilization_pct,
            "shrinkage_breakdown": {
                "planned_leave_pct": planned_leave_pct,
                "breaks_pct": breaks_pct,
                "training_meetings_pct": training_meetings_pct,
                "unplanned_absence_pct": unplanned_absence_pct,
                "non_handling_shrink_pct": round(non_handling_shrink_ratio * 100.0, 2),
            },
            "queue_switch_penalty_pct": round(queue_switch_penalty_pct, 2),
            "avg_productivity_multiplier": round(avg_productivity_multiplier, 3),
        },
        "required_agents_per_shift": required_agents_per_shift,
        "weekly_shift_slots_needed": weekly_shift_slots_needed,
        "raw_coverage_headcount": round(raw_coverage_headcount, 2),
        "physical_min_headcount_no_shrinkage": physical_min_headcount,
        "safety_buffer_agents": safety_buffer_agents,
        "recommended_headcount": recommended_headcount,
        "active_employees": active_employees_count,
        "staffing_gap_agents": staffing_gap_headcount,
        "available_monthly_capacity_hours": round(available_monthly_capacity, 2),
        "capacity_gap_hours": round(capacity_gap_hours, 2),
        "concurrent_validation": {
            "gross_weekly_shifts_available": gross_shifts_per_week,
            "effective_weekly_shifts_after_shrinkage": round(effective_shifts_per_week, 2),
            "avg_gross_agents_per_shift": round(avg_gross_per_shift, 2),
            "avg_effective_agents_per_shift": round(avg_effective_per_shift, 2),
            "meets_minimum_shift_seats": avg_gross_per_shift >= required_agents_per_shift,
            "meets_effective_shift_seats": avg_effective_per_shift >= required_agents_per_shift,
            "explanation": (
                "Workforce requirement is validated across four independent pillars: (1) Monthly Workload Effort, "
                "(2) Minimum 24x7 Coverage Slots, (3) Peak Interval Erlang C / Async Demand, and (4) Actual Rostered Attendance. "
                "Hours waterfall separates Paid, Scheduled, Available, Productive, and Handling hours without double-counting."
            ),
        },
    }


def compute_interval_shift_floors(
    *,
    monthly_calls: int,
    monthly_emails: int,
    monthly_tickets: int,
    call_aht_minutes: float,
    email_aht_minutes: float,
    ticket_aht_minutes: float,
    target_sl_pct: float = 80.0,
    target_asa_seconds: float = 20.0,
    max_occupancy_pct: float = 85.0,
    shrinkage_pct: float = 30.0,
) -> dict[str, int]:
    """
    Compute average productive (pre-shrinkage) concurrent agents required per shift
    from 24-hour Erlang C voice + async email/ticket demand.
    Shrinkage is intentionally NOT applied here because compute_workforce_metrics
    applies (1 - shrinkage) once when converting shift slots to total headcount.
    """
    hourly_sim = simulate_hourly_operations(
        monthly_calls=monthly_calls,
        monthly_emails=monthly_emails,
        monthly_tickets=monthly_tickets,
        call_aht_minutes=call_aht_minutes,
        email_aht_minutes=email_aht_minutes,
        ticket_aht_minutes=ticket_aht_minutes,
        target_sl_pct=target_sl_pct,
        target_asa_seconds=target_asa_seconds,
        max_occupancy_pct=max_occupancy_pct,
        shrinkage_pct=shrinkage_pct,
        peak_day_multiplier=1.0,
    )
    shift_totals = {"M": 0.0, "E": 0.0, "N": 0.0}
    shift_hours = {"M": 0, "E": 0, "N": 0}
    for row in hourly_sim["hourly_profile"]:
        sc = row["shift_code"]
        async_hrs = (row["emails_arriving"] * email_aht_minutes + row["tickets_arriving"] * ticket_aht_minutes) / 60.0
        prod_needed = max(
            row["required_voice_agents"],
            math.ceil((row["traffic_erlangs"] + async_hrs) / max(0.25, max_occupancy_pct / 100.0)),
            1,
        )
        shift_totals[sc] += prod_needed
        shift_hours[sc] += 1

    return {
        sc: max(1, math.ceil((shift_totals[sc] / max(1, shift_hours[sc])) - 1e-9))
        for sc in ("M", "E", "N")
    }


def calculate_from_db(
    db: Session,
    save_snapshot: bool = False,
    user_id: int | None = None,
    name: str = "Live Calculation",
) -> dict[str, Any]:
    op_cfg = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    shrink_cfg = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()
    volumes = db.query(WorkloadVolume).filter(WorkloadVolume.is_active.is_(True)).all()
    ahts = {a.channel: a for a in db.query(AhtConfiguration).filter(AhtConfiguration.is_active.is_(True)).all()}
    shifts = db.query(Shift).filter(Shift.is_active.is_(True)).order_by(Shift.sort_order).all()
    active_emps = (
        db.query(Employee)
        .filter(Employee.employment_status.in_(["Active", "Probation"]))
        .all()
    )
    active_employees = len(active_emps)

    avg_prod = (
        sum((e.productivity_multiplier * (e.ramp_up_pct / 100.0)) for e in active_emps) / active_employees
        if active_employees > 0
        else 1.0
    )

    channels: list[ChannelInput] = []
    vol_by_ch = {}
    for vol in sorted(volumes, key=lambda v: v.id):
        aht_row = ahts.get(vol.channel)
        aht_minutes = aht_row.aht_minutes if aht_row else 7.0
        vol_by_ch[vol.channel] = (vol.monthly_volume, aht_minutes)
        channels.append(
            ChannelInput(
                channel=vol.channel,
                display_name=vol.display_name,
                monthly_volume=vol.monthly_volume,
                aht_minutes=aht_minutes,
            )
        )

    weekly_hours = op_cfg.weekly_working_hours if op_cfg else 40.0
    weekly_days = op_cfg.weekly_working_days if op_cfg else 5
    num_shifts = len(shifts) if shifts else (op_cfg.num_shifts if op_cfg else 3)
    shrinkage_pct = shrink_cfg.total_shrinkage_pct if shrink_cfg else 30.0
    req_per_shift = op_cfg.required_agents_per_shift if op_cfg else 2
    if shifts:
        req_per_shift = max(req_per_shift, min(s.min_required_agents for s in shifts))
    safety_buffer = op_cfg.safety_buffer_agents if op_cfg else 0
    switch_penalty = op_cfg.queue_switch_penalty_pct if op_cfg else 0.0

    # Derive interval-based staffing requirement from Erlang C / async simulation (no double shrinkage)
    calls_v, calls_aht = vol_by_ch.get("calls", (2000, 7.0))
    emails_v, emails_aht = vol_by_ch.get("emails", (4000, 7.0))
    tickets_v, tickets_aht = vol_by_ch.get("tickets", (4000, 10.0))
    call_sla = ahts.get("calls")
    shift_peaks = compute_interval_shift_floors(
        monthly_calls=calls_v,
        monthly_emails=emails_v,
        monthly_tickets=tickets_v,
        call_aht_minutes=calls_aht,
        email_aht_minutes=emails_aht,
        ticket_aht_minutes=tickets_aht,
        target_sl_pct=call_sla.target_sla_pct if call_sla else 80.0,
        target_asa_seconds=float(call_sla.target_sla_seconds) if call_sla else 20.0,
        max_occupancy_pct=call_sla.max_occupancy_pct if call_sla else 85.0,
        shrinkage_pct=shrinkage_pct,
    )

    # Actual rostered headcount & hours from latest roster
    latest_roster = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift))
        .order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc())
        .first()
    )
    actual_rostered_emps = None
    actual_rostered_weekly_hours = None
    if latest_roster and latest_roster.assignments:
        scheduled_emp_ids = {a.employee_id for a in latest_roster.assignments if a.assignment_type == "shift"}
        actual_rostered_emps = len(scheduled_emp_ids)
        actual_rostered_weekly_hours = sum(
            (a.shift.duration_hours if a.shift else 8.0)
            for a in latest_roster.assignments
            if a.assignment_type == "shift"
        )

    approved_ot_hours = sum(
        r.hours for r in db.query(OvertimeRequest).filter(OvertimeRequest.status == "approved").all()
    )

    result = compute_workforce_metrics(
        channels,
        weekly_working_hours=weekly_hours,
        weekly_working_days=weekly_days,
        num_shifts=num_shifts,
        shrinkage_pct=shrinkage_pct,
        planned_leave_pct=shrink_cfg.planned_leave_pct if shrink_cfg else 10.0,
        breaks_pct=shrink_cfg.breaks_pct if shrink_cfg else 10.0,
        training_meetings_pct=shrink_cfg.training_meetings_pct if shrink_cfg else 5.0,
        unplanned_absence_pct=shrink_cfg.unplanned_absence_pct if shrink_cfg else 5.0,
        required_agents_per_shift=req_per_shift,
        safety_buffer_agents=safety_buffer,
        active_employees_count=active_employees,
        actual_rostered_employees=actual_rostered_emps,
        actual_rostered_weekly_hours=actual_rostered_weekly_hours,
        approved_overtime_monthly_hours=approved_ot_hours,
        avg_productivity_multiplier=avg_prod,
        queue_switch_penalty_pct=switch_penalty,
        interval_shift_floors=shift_peaks,
    )
    result["interval_shift_peaks"] = shift_peaks

    if save_snapshot:
        snap = WorkforceCalculation(
            calculation_name=name,
            total_monthly_volume=result["total_monthly_volume"],
            total_workload_hours=result["total_workload_hours"],
            productive_capacity_per_agent=result["productive_capacity_per_agent"],
            workload_based_headcount=result["workload_based_headcount"],
            coverage_based_headcount=result["coverage_based_headcount"],
            recommended_headcount=result["recommended_headcount"],
            safety_buffer_agents=result["safety_buffer_agents"],
            snapshot_json=result,
            created_by=user_id,
        )
        db.add(snap)
        db.commit()

    return result
