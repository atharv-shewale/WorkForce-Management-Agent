from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.wfm import Employee, RosterVersion, Shift, ShiftAssignment, User
from app.services.calculator import calculate_from_db
from app.services.forecasting import run_forecast_projection

router = APIRouter(prefix="/dashboard", tags=["Executive Dashboard"])


@router.get("/summary")
def get_dashboard_summary(
    roster_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    calc = calculate_from_db(db, save_snapshot=False)
    all_employees = db.query(Employee).options(joinedload(Employee.assigned_shift)).all()
    active_employees = [e for e in all_employees if e.employment_status in ("Active", "Probation")]
    available_today = [e for e in active_employees if e.leave_status == "Available"]

    roster_query = db.query(RosterVersion).options(
        joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift)
    )
    if roster_id:
        roster = roster_query.filter(RosterVersion.id == roster_id).first()
    elif start_date and end_date:
        roster = (
            roster_query.filter(
                RosterVersion.week_start_date <= end_date,
                RosterVersion.week_end_date >= start_date,
            )
            .order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc())
            .first()
        )
    else:
        roster = (
            roster_query.order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc())
            .first()
        )

    validation = (roster.validation_summary_json or {}) if roster else {}
    coverage_pct = validation.get("coverage_percentage", 0.0)

    # Chart 1 & 2: Channel volumes & workload hours
    channel_volume_chart = [
        {"channel": c["display_name"], "volume": c["monthly_volume"], "workload_hours": c["workload_hours"], "share_pct": c["share_pct"]}
        for c in calc["channels"]
    ]

    # Chart 3: Employee distribution by shift (based on active roster or primary shift)
    shifts = db.query(Shift).filter(Shift.is_active.is_(True)).order_by(Shift.sort_order).all()
    shift_counts = {s.name: 0 for s in shifts}
    if roster and roster.assignments:
        for a in roster.assignments:
            if a.assignment_type == "shift" and a.shift:
                shift_counts[a.shift.name] = shift_counts.get(a.shift.name, 0) + 1
        # Convert weekly shift-days to average daily headcount per shift
        employee_shift_dist = [
            {"shift": k, "assigned_shifts_week": v, "avg_daily_agents": round(v / 7.0, 2)}
            for k, v in shift_counts.items()
        ]
    else:
        for e in active_employees:
            if e.assigned_shift:
                shift_counts[e.assigned_shift.name] = shift_counts.get(e.assigned_shift.name, 0) + 1
        employee_shift_dist = [{"shift": k, "assigned_shifts_week": v * 5, "avg_daily_agents": v} for k, v in shift_counts.items()]

    # Chart 4: Daily staffing coverage
    daily_coverage_chart = []
    shift_shortage_agg = {s.name: {"shift": s.name, "required": 0, "scheduled": 0, "shortage": 0} for s in shifts}
    for d in validation.get("daily_coverage", []):
        row = {
            "day": f"{d['day_name']} ({d['date'][5:]})",
            "scheduled": d["total_scheduled"],
            "required": d["total_required"],
            "off_or_leave": d["off_or_leave"],
            "shortage": d["shortage_total"],
        }
        for scode, sinfo in d.get("shifts", {}).items():
            sname = sinfo["shift_name"]
            row[sname] = sinfo["scheduled"]
            if sname in shift_shortage_agg:
                shift_shortage_agg[sname]["required"] += sinfo["required"]
                shift_shortage_agg[sname]["scheduled"] += sinfo["scheduled"]
                shift_shortage_agg[sname]["shortage"] += sinfo["shortage"]
        daily_coverage_chart.append(row)

    # Chart 5: Weekly off distribution across Mon..Sun
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    off_dist = {d: 0 for d in day_names}
    if roster:
        for a in roster.assignments:
            if a.assignment_type == "off":
                off_dist[day_names[a.day_of_week]] += 1
    weekly_off_chart = [{"day": d, "weekly_offs": cnt} for d, cnt in off_dist.items()]

    # Chart 6: Monthly headcount requirement derived strictly from live DB volumes/AHT/shrinkage
    ch_map = {c["channel"]: c for c in calc["channels"]}
    proj = run_forecast_projection(
        name="Current Config Baseline",
        call_volume=ch_map.get("calls", {}).get("monthly_volume", 0),
        email_volume=ch_map.get("emails", {}).get("monthly_volume", 0),
        ticket_volume=ch_map.get("tickets", {}).get("monthly_volume", 0),
        call_aht=ch_map.get("calls", {}).get("aht_minutes", 7.0) or 7.0,
        email_aht=ch_map.get("emails", {}).get("aht_minutes", 7.0) or 7.0,
        ticket_aht=ch_map.get("tickets", {}).get("aht_minutes", 10.0) or 10.0,
        monthly_growth_pct=0.0,
        shrinkage_pct=calc["shrinkage_pct"],
        working_days_per_week=calc["weekly_working_days"],
        weekend_workload_pct=20.0,
        horizon_months=6,
        current_headcount=len(active_employees),
    )
    monthly_headcount_chart = [
        {
            "month": p["month_label"],
            "workload_headcount": p["workload_headcount"],
            "coverage_headcount": p["coverage_headcount"],
            "recommended_headcount": p["recommended_headcount"],
            "current_staff": len(active_employees),
        }
        for p in proj["projections"]
    ]

    # Chart 7: Workload vs available capacity
    workload_vs_capacity = [
        {
            "metric": "Monthly Hours",
            "required_workload": calc["total_workload_hours"],
            "available_capacity": calc["available_monthly_capacity_hours"],
            "gross_capacity": round(len(active_employees) * calc["gross_monthly_hours_per_agent"], 2),
        }
    ]

    # Chart 8: Shift-wise staffing shortage
    shift_shortage_chart = list(shift_shortage_agg.values())

    return {
        "kpis": {
            "total_employees": len(all_employees),
            "required_headcount": calc["recommended_headcount"],
            "workload_headcount": calc["workload_based_headcount"],
            "coverage_headcount": calc["coverage_based_headcount"],
            "available_employees": len(available_today),
            "monthly_interaction_volume": calc["total_monthly_volume"],
            "monthly_workload_hours": calc["total_workload_hours"],
            "productive_capacity_per_agent": calc["productive_capacity_per_agent"],
            "shrinkage_percentage": calc["shrinkage_pct"],
            "staffing_gap": calc["staffing_gap_agents"],
            "shift_coverage_percentage": coverage_pct,
        },
        "active_roster": {
            "id": roster.id,
            "title": roster.title,
            "week_start_date": roster.week_start_date.isoformat(),
            "week_end_date": roster.week_end_date.isoformat(),
            "status": roster.status,
        }
        if roster
        else None,
        "charts": {
            "channel_volume": channel_volume_chart,
            "workload_distribution": channel_volume_chart,
            "employee_shift_distribution": employee_shift_dist,
            "daily_staffing_coverage": daily_coverage_chart,
            "weekly_off_distribution": weekly_off_chart,
            "monthly_headcount_requirement": monthly_headcount_chart,
            "workload_vs_capacity": workload_vs_capacity,
            "shift_wise_shortage": shift_shortage_chart,
        },
    }
