from typing import Any

from sqlalchemy.orm import Session, joinedload

from app.models.wfm import (
    AhtConfiguration,
    Employee,
    FinancialConfig,
    OperationalConfig,
    OvertimeRequest,
    RosterVersion,
    ShiftAssignment,
    ShrinkageConfiguration,
    WorkloadVolume,
)
from app.services.calculator import (
    ChannelInput,
    calculate_from_db,
    compute_interval_shift_floors,
    compute_workforce_metrics,
)
from app.services.erlang import simulate_hourly_operations


def calculate_monthly_financials(
    db: Session,
    *,
    headcount_override: int | None = None,
    overtime_hours_override: float | None = None,
    new_hires_count: int = 0,
    total_interactions: int | None = None,
    custom_rates: dict[str, float] | None = None,
) -> dict[str, Any]:
    fin = db.query(FinancialConfig).filter(FinancialConfig.is_active.is_(True)).first()
    op = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    active_emps = db.query(Employee).filter(Employee.employment_status.in_(["Active", "Probation"])).all()

    rates = {
        "base_hourly_rate": fin.base_hourly_rate if fin else 24.0,
        "overtime_multiplier": fin.overtime_multiplier if fin else 1.5,
        "night_allowance_pct": fin.night_allowance_pct if fin else 15.0,
        "weekend_allowance_pct": fin.weekend_allowance_pct if fin else 20.0,
        "benefits_overhead_pct": fin.benefits_overhead_pct if fin else 22.0,
        "recruitment_cost_per_hire": fin.recruitment_cost_per_hire if fin else 2500.0,
        "training_cost_per_hire": fin.training_cost_per_hire if fin else 1800.0,
        **(custom_rates or {}),
    }

    hc = headcount_override if headcount_override is not None else len(active_emps)
    weekly_hours = op.weekly_working_hours if op else 40.0
    monthly_hours_per_agent = weekly_hours * (52.0 / 12.0)

    if headcount_override is None and active_emps:
        avg_rate = sum(e.hourly_rate_usd for e in active_emps) / len(active_emps)
    else:
        avg_rate = rates["base_hourly_rate"]

    base_labor_cost = hc * monthly_hours_per_agent * avg_rate
    benefits_cost = base_labor_cost * (rates["benefits_overhead_pct"] / 100.0)

    # Night & Weekend shift exposure from active roster (or 24x7 balanced 1/3 night & 2/7 weekend ratio)
    latest_roster = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift))
        .order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc())
        .first()
    )
    night_share = 1.0 / 3.0
    weekend_share = 2.0 / 7.0
    if latest_roster and latest_roster.assignments and headcount_override is None:
        shift_assigns = [a for a in latest_roster.assignments if a.assignment_type == "shift"]
        if shift_assigns:
            night_share = sum(1 for a in shift_assigns if a.shift and a.shift.code == "N") / len(shift_assigns)
            weekend_share = sum(1 for a in shift_assigns if a.day_of_week >= 5) / len(shift_assigns)

    night_allowance_cost = base_labor_cost * night_share * (rates["night_allowance_pct"] / 100.0)
    weekend_allowance_cost = base_labor_cost * weekend_share * (rates["weekend_allowance_pct"] / 100.0)

    if overtime_hours_override is not None:
        ot_hours = overtime_hours_override
    else:
        ot_hours = sum(
            r.hours for r in db.query(OvertimeRequest).filter(OvertimeRequest.status == "approved").all()
        )
    overtime_cost = ot_hours * avg_rate * rates["overtime_multiplier"]

    recruitment_cost = max(0, new_hires_count) * rates["recruitment_cost_per_hire"]
    training_cost = max(0, new_hires_count) * rates["training_cost_per_hire"]

    recurring_monthly_cost = (
        base_labor_cost
        + benefits_cost
        + night_allowance_cost
        + weekend_allowance_cost
        + overtime_cost
    )
    total_monthly_cost = recurring_monthly_cost + recruitment_cost + training_cost

    if total_interactions is None:
        total_interactions = sum(
            v.monthly_volume for v in db.query(WorkloadVolume).filter(WorkloadVolume.is_active.is_(True)).all()
        )

    cost_per_interaction = (recurring_monthly_cost / total_interactions) if total_interactions > 0 else 0.0

    return {
        "headcount": hc,
        "avg_hourly_rate": round(avg_rate, 2),
        "overtime_hours": round(ot_hours, 2),
        "new_hires_count": new_hires_count,
        "base_labor_cost": round(base_labor_cost, 2),
        "benefits_cost": round(benefits_cost, 2),
        "night_allowance_cost": round(night_allowance_cost, 2),
        "weekend_allowance_cost": round(weekend_allowance_cost, 2),
        "overtime_cost": round(overtime_cost, 2),
        "recruitment_cost": round(recruitment_cost, 2),
        "training_cost": round(training_cost, 2),
        "recurring_monthly_cost": round(recurring_monthly_cost, 2),
        "total_monthly_cost": round(total_monthly_cost, 2),
        "cost_per_interaction": round(cost_per_interaction, 2),
    }


def run_what_if_simulation(
    db: Session,
    *,
    scenario_name: str = "Custom What-If",
    volume_increase_pct: float = 0.0,
    aht_increase_pct: float = 0.0,
    shrinkage_delta_pp: float = 0.0,
    attrition_agents: int = 0,
    absenteeism_spike_pp: float = 0.0,
    new_client_calls: int = 0,
    new_client_emails: int = 0,
    new_client_tickets: int = 0,
    extra_agents_per_shift: int = 0,
    target_sl_pct: float = 80.0,
    target_asa_seconds: float = 20.0,
) -> dict[str, Any]:
    """
    Management Intelligence What-If Engine calculating impact on:
    - Required Headcount
    - Shift Coverage %
    - Voice Service Level (Erlang C)
    - Operational Cost (Monthly & Cost/Interaction)
    """
    baseline = calculate_from_db(db, save_snapshot=False)
    baseline_fin = calculate_monthly_financials(db)

    vols = {v.channel: v.monthly_volume for v in db.query(WorkloadVolume).filter(WorkloadVolume.is_active.is_(True)).all()}
    ahts = {a.channel: a.aht_minutes for a in db.query(AhtConfiguration).filter(AhtConfiguration.is_active.is_(True)).all()}
    op = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    shrink_cfg = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()

    vol_mult = 1.0 + (volume_increase_pct / 100.0)
    aht_mult = 1.0 + (aht_increase_pct / 100.0)

    sim_calls = max(0, round(vols.get("calls", 2000) * vol_mult) + new_client_calls)
    sim_emails = max(0, round(vols.get("emails", 4000) * vol_mult) + new_client_emails)
    sim_tickets = max(0, round(vols.get("tickets", 4000) * vol_mult) + new_client_tickets)

    sim_call_aht = max(1.0, ahts.get("calls", 7.0) * aht_mult)
    sim_email_aht = max(1.0, ahts.get("emails", 7.0) * aht_mult)
    sim_ticket_aht = max(1.0, ahts.get("tickets", 10.0) * aht_mult)

    base_shrink = shrink_cfg.total_shrinkage_pct if shrink_cfg else 30.0
    sim_shrink = min(85.0, max(0.0, base_shrink + shrinkage_delta_pp + absenteeism_spike_pp))

    remaining_staff = max(0, baseline["active_employees"] - attrition_agents)
    req_per_shift = (op.required_agents_per_shift if op else 2) + extra_agents_per_shift

    sim_hourly = simulate_hourly_operations(
        monthly_calls=sim_calls,
        monthly_emails=sim_emails,
        monthly_tickets=sim_tickets,
        call_aht_minutes=sim_call_aht,
        email_aht_minutes=sim_email_aht,
        ticket_aht_minutes=sim_ticket_aht,
        target_sl_pct=target_sl_pct,
        target_asa_seconds=target_asa_seconds,
        shrinkage_pct=sim_shrink,
        scheduled_agents_by_shift={
            "M": max(1, round(remaining_staff / 3)),
            "E": max(1, round(remaining_staff / 3)),
            "N": max(1, remaining_staff - 2 * round(remaining_staff / 3)),
        },
    )

    sim_shift_floors = compute_interval_shift_floors(
        monthly_calls=sim_calls,
        monthly_emails=sim_emails,
        monthly_tickets=sim_tickets,
        call_aht_minutes=sim_call_aht,
        email_aht_minutes=sim_email_aht,
        ticket_aht_minutes=sim_ticket_aht,
        target_sl_pct=target_sl_pct,
        target_asa_seconds=target_asa_seconds,
        shrinkage_pct=sim_shrink,
    )

    sim_metrics = compute_workforce_metrics(
        [
            ChannelInput("calls", "Incoming Calls", sim_calls, sim_call_aht),
            ChannelInput("emails", "Emails", sim_emails, sim_email_aht),
            ChannelInput("tickets", "Tickets", sim_tickets, sim_ticket_aht),
        ],
        weekly_working_hours=op.weekly_working_hours if op else 40.0,
        weekly_working_days=op.weekly_working_days if op else 5,
        num_shifts=op.num_shifts if op else 3,
        shrinkage_pct=sim_shrink,
        required_agents_per_shift=req_per_shift,
        safety_buffer_agents=op.safety_buffer_agents if op else 0,
        active_employees_count=remaining_staff,
        interval_shift_floors=sim_shift_floors,
    )

    hires_needed = max(0, sim_metrics["recommended_headcount"] - remaining_staff)
    # Estimate coverage % at current remaining staff vs recommended requirement
    shift_slots_needed = req_per_shift * (op.num_shifts if op else 3) * 7
    shift_slots_avail = remaining_staff * (op.weekly_working_days if op else 5)
    projected_coverage_pct = round(min(100.0, (shift_slots_avail / max(1, shift_slots_needed)) * 100.0), 2)

    sim_fin = calculate_monthly_financials(
        db,
        headcount_override=sim_metrics["recommended_headcount"],
        new_hires_count=hires_needed + attrition_agents,
        total_interactions=sim_calls + sim_emails + sim_tickets,
    )

    return {
        "scenario_name": scenario_name,
        "baseline": {
            "recommended_headcount": baseline["recommended_headcount"],
            "active_employees": baseline["active_employees"],
            "workload_hours": baseline["total_workload_hours"],
            "shrinkage_pct": baseline["shrinkage_pct"],
            "monthly_cost": baseline_fin["recurring_monthly_cost"],
        },
        "simulated": {
            "total_volume": sim_calls + sim_emails + sim_tickets,
            "workload_hours": sim_metrics["total_workload_hours"],
            "shrinkage_pct": sim_shrink,
            "remaining_staff": remaining_staff,
            "workload_headcount": sim_metrics["workload_based_headcount"],
            "coverage_headcount": sim_metrics["coverage_based_headcount"],
            "interval_headcount": sim_metrics["interval_based_headcount"],
            "recommended_headcount": sim_metrics["recommended_headcount"],
            "additional_hires_needed": hires_needed,
            "projected_shift_coverage_pct": projected_coverage_pct,
            "projected_voice_sl_pct": sim_hourly["summary"]["avg_projected_sl_pct"],
            "peak_voice_agents": sim_hourly["summary"]["peak_voice_agents_required"],
            "end_of_day_backlog": sim_hourly["summary"]["total_end_of_day_backlog"],
            "financials": sim_fin,
        },
        "deltas": {
            "headcount_delta": sim_metrics["recommended_headcount"] - baseline["recommended_headcount"],
            "workload_hours_delta": round(sim_metrics["total_workload_hours"] - baseline["total_workload_hours"], 2),
            "monthly_cost_delta": round(sim_fin["total_monthly_cost"] - baseline_fin["recurring_monthly_cost"], 2),
        },
    }
