import math
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.wfm import Employee, EmployeeSkill, RosterVersion, Shift, ShiftAssignment, User, WorkforceCalculation
from app.schemas.wfm import CalculatorSimulateRequest, ErlangRequest
from app.services.calculator import (
    ChannelInput,
    calculate_from_db,
    compute_interval_shift_floors,
    compute_workforce_metrics,
)
from app.services.erlang import simulate_hourly_operations

router = APIRouter(prefix="/calculator", tags=["Workforce Calculation & Erlang C"])


@router.get("/live")
def get_live_calculation(
    save_snapshot: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return calculate_from_db(db, save_snapshot=save_snapshot, user_id=current_user.id)


@router.post("/simulate")
def simulate_calculation(
    payload: CalculatorSimulateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    active_count = db.query(Employee).filter(Employee.employment_status.in_(["Active", "Probation"])).count()
    channels = [
        ChannelInput("calls", "Incoming Calls", payload.call_volume, payload.call_aht),
        ChannelInput("emails", "Emails", payload.email_volume, payload.email_aht),
        ChannelInput("tickets", "Tickets", payload.ticket_volume, payload.ticket_aht),
    ]
    return compute_workforce_metrics(
        channels,
        weekly_working_hours=payload.weekly_working_hours,
        weekly_working_days=payload.weekly_working_days,
        num_shifts=payload.num_shifts,
        shrinkage_pct=payload.shrinkage_pct,
        required_agents_per_shift=payload.required_agents_per_shift,
        safety_buffer_agents=payload.safety_buffer_agents,
        active_employees_count=active_count,
    )


@router.post("/calculate-plan")
def calculate_complete_plan(
    payload: CalculatorSimulateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    employees = (
        db.query(Employee)
        .options(
            joinedload(Employee.assigned_shift),
            joinedload(Employee.skill_links).joinedload(EmployeeSkill.skill),
        )
        .filter(Employee.employment_status.in_(["Active", "Probation"]))
        .order_by(Employee.employee_code)
        .all()
    )
    shifts = db.query(Shift).filter(Shift.is_active.is_(True)).order_by(Shift.sort_order).all()
    latest_roster = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift))
        .order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc())
        .first()
    )

    channels = [
        ChannelInput("calls", "Incoming Calls", payload.call_volume, payload.call_aht),
        ChannelInput("emails", "Emails", payload.email_volume, payload.email_aht),
        ChannelInput("tickets", "Tickets", payload.ticket_volume, payload.ticket_aht),
    ]
    shift_floors = compute_interval_shift_floors(
        monthly_calls=payload.call_volume,
        monthly_emails=payload.email_volume,
        monthly_tickets=payload.ticket_volume,
        call_aht_minutes=payload.call_aht,
        email_aht_minutes=payload.email_aht,
        ticket_aht_minutes=payload.ticket_aht,
        shrinkage_pct=payload.shrinkage_pct,
    )

    actual_rostered_emps = None
    actual_rostered_hours = None
    rostered_by_emp: dict[int, list[str]] = {}
    rostered_slots_by_shift: dict[str, int] = {s.code: 0 for s in shifts}

    if latest_roster and latest_roster.assignments:
        sched_ids = {a.employee_id for a in latest_roster.assignments if a.assignment_type == "shift"}
        actual_rostered_emps = len(sched_ids)
        actual_rostered_hours = sum(
            (a.shift.duration_hours if a.shift else 8.0)
            for a in latest_roster.assignments
            if a.assignment_type == "shift"
        )
        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for a in sorted(latest_roster.assignments, key=lambda x: x.work_date):
            tag = a.shift.code if a.assignment_type == "shift" and a.shift else a.assignment_type.upper()
            rostered_by_emp.setdefault(a.employee_id, []).append(f"{day_names[a.day_of_week]}:{tag}")
            if a.assignment_type == "shift" and a.shift:
                rostered_slots_by_shift[a.shift.code] = rostered_slots_by_shift.get(a.shift.code, 0) + 1

    calc = compute_workforce_metrics(
        channels,
        weekly_working_hours=payload.weekly_working_hours,
        weekly_working_days=payload.weekly_working_days,
        num_shifts=len(shifts) or payload.num_shifts,
        shrinkage_pct=payload.shrinkage_pct,
        required_agents_per_shift=payload.required_agents_per_shift,
        safety_buffer_agents=payload.safety_buffer_agents,
        active_employees_count=len(employees),
        actual_rostered_employees=actual_rostered_emps,
        actual_rostered_weekly_hours=actual_rostered_hours,
        interval_shift_floors=shift_floors,
    )

    skill_map = {
        "calls": "Voice / Call Support",
        "emails": "Email Support",
        "tickets": "Ticket Management",
    }
    cap = calc["productive_capacity_per_agent_exact"] or 1.0
    channel_needs = []
    for ch in calc["channels"]:
        req_skill = skill_map.get(ch["channel"], "Cross-Skilled")
        skilled_emps = [
            e.employee_code
            for e in employees
            if req_skill in {sl.skill.name for sl in e.skill_links}
        ]
        fte = ch["workload_hours_exact"] / cap
        channel_needs.append(
            {
                "channel": ch["channel"],
                "display_name": ch["display_name"],
                "monthly_volume": ch["monthly_volume"],
                "aht_minutes": ch["aht_minutes"],
                "workload_hours": ch["workload_hours"],
                "share_pct": ch["share_pct"],
                "fte_needed": round(fte, 2),
                "required_skill": req_skill,
                "skilled_employees_count": len(skilled_emps),
            }
        )

    # Distribute recommended headcount across shifts proportional to shift floor / demand
    rec_hc = calc["recommended_headcount"]
    total_floor = sum(shift_floors.get(s.code, 1) for s in shifts) or len(shifts) or 1
    shift_needs = []
    allocated_sum = 0
    for idx, s in enumerate(shifts):
        if idx == len(shifts) - 1:
            pool_target = max(0, rec_hc - allocated_sum)
        else:
            pool_target = round(rec_hc * (shift_floors.get(s.code, 1) / total_floor))
            allocated_sum += pool_target

        assigned_pool = [e for e in employees if e.assigned_shift_id == s.id]
        rostered_avg = round(rostered_slots_by_shift.get(s.code, 0) / 7.0, 2)
        shift_needs.append(
            {
                "shift_code": s.code,
                "shift_name": s.name,
                "window": f"{s.start_time}–{s.end_time}",
                "min_daily_required": max(s.min_required_agents, payload.required_agents_per_shift),
                "interval_floor_agents": shift_floors.get(s.code, 1),
                "recommended_pool_size": pool_target,
                "currently_assigned_pool": len(assigned_pool),
                "assigned_employee_codes": [e.employee_code for e in assigned_pool],
                "rostered_daily_avg": rostered_avg,
                "shortfall": max(0, pool_target - len(assigned_pool)),
            }
        )

    assigned_staff = [
        {
            "employee_id": e.id,
            "employee_code": e.employee_code,
            "full_name": e.full_name,
            "designation": e.designation,
            "primary_shift": f"{e.assigned_shift.name} ({e.assigned_shift.code})" if e.assigned_shift else "Flexible",
            "skills": [sl.skill.name for sl in e.skill_links],
            "weekly_schedule": " | ".join(rostered_by_emp.get(e.id, [])) or "Not yet scheduled in roster",
            "employment_status": e.employment_status,
        }
        for e in employees
    ]

    return {
        "calculation": calc,
        "channel_needs": channel_needs,
        "shift_needs": shift_needs,
        "assigned_staff": assigned_staff,
        "roster_title": latest_roster.title if latest_roster else None,
    }


@router.get("/history")
def get_calculation_history(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.query(WorkforceCalculation).order_by(WorkforceCalculation.created_at.desc()).limit(20).all()
    return [
        {
            "id": r.id,
            "calculation_name": r.calculation_name,
            "total_monthly_volume": r.total_monthly_volume,
            "total_workload_hours": r.total_workload_hours,
            "productive_capacity_per_agent": r.productive_capacity_per_agent,
            "workload_based_headcount": r.workload_based_headcount,
            "coverage_based_headcount": r.coverage_based_headcount,
            "recommended_headcount": r.recommended_headcount,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/erlang")
def analyze_hourly_erlang(
    payload: ErlangRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    data = payload.model_dump()
    if data.get("scheduled_agents_by_shift") is None:
        counts = {"M": 0, "E": 0, "N": 0}
        latest_roster = (
            db.query(RosterVersion)
            .options(joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift))
            .order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc())
            .first()
        )
        if latest_roster and latest_roster.assignments:
            totals = {"M": 0, "E": 0, "N": 0}
            for a in latest_roster.assignments:
                if a.assignment_type == "shift" and a.shift and a.shift.code in totals:
                    totals[a.shift.code] += 1
            counts = {k: round(v / 7) for k, v in totals.items()}
        data["scheduled_agents_by_shift"] = counts
    return simulate_hourly_operations(**data)
