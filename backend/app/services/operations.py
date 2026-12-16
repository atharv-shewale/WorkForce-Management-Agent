from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session, joinedload

from app.models.wfm import (
    AgentPresenceSession,
    Employee,
    EmployeeSkill,
    ItsmTicket,
    LeaveRequest,
    MajorIncidentReassignment,
    OperationalConfig,
    OvertimeRequest,
    RosterVersion,
    Shift,
    ShiftAssignment,
)
from app.services.roster_validator import compute_rest_hours


def current_shift_code(now: datetime | None = None) -> str:
    hr = (now or datetime.now()).hour
    if 6 <= hr < 14:
        return "M"
    if 14 <= hr < 22:
        return "E"
    return "N"


def get_command_centre_snapshot(db: Session, target_date: date | None = None, shift_code: str | None = None) -> dict[str, Any]:
    """
    Real-Time Operations Command Centre powered exclusively by persisted DB records:
    scheduled roster assignments, real AgentPresenceSession rows, and real ItsmTicket rows.
    Never injects simulated metrics as live operational data.
    """
    today = target_date or date.today()
    active_shift = shift_code or current_shift_code()

    employees = (
        db.query(Employee)
        .options(joinedload(Employee.skill_links).joinedload(EmployeeSkill.skill))
        .filter(Employee.employment_status.in_(["Active", "Probation"]))
        .order_by(Employee.employee_code)
        .all()
    )
    shifts = {s.code: s for s in db.query(Shift).filter(Shift.is_active.is_(True)).all()}
    sessions = {
        s.employee_id: s
        for s in db.query(AgentPresenceSession).all()
    }

    # Find roster covering today
    roster = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift))
        .filter(RosterVersion.week_start_date <= today, RosterVersion.week_end_date >= today)
        .order_by(RosterVersion.version_number.desc())
        .first()
    )

    scheduled_today_by_shift: dict[str, list[int]] = {"M": [], "E": [], "N": []}
    scheduled_emp_ids_current_shift: set[int] = set()
    scheduled_emp_ids_today: set[int] = set()

    if roster:
        for a in roster.assignments:
            if a.work_date == today and a.assignment_type == "shift" and a.shift:
                scheduled_today_by_shift.setdefault(a.shift.code, []).append(a.employee_id)
                scheduled_emp_ids_today.add(a.employee_id)
                if a.shift.code == active_shift:
                    scheduled_emp_ids_current_shift.add(a.employee_id)

    # Presence counts from real AgentPresenceSession records
    state_counts = {
        "Logged In": 0,
        "Available": 0,
        "On Call": 0,
        "Handling Ticket": 0,
        "On Break": 0,
        "Training": 0,
        "Absent": 0,
        "Offline": 0,
    }
    agent_live_rows = []
    for emp in employees:
        sess = sessions.get(emp.id)
        st = sess.state if sess else "Offline"
        state_counts[st] = state_counts.get(st, 0) + 1
        agent_live_rows.append(
            {
                "employee_id": emp.id,
                "employee_code": emp.employee_code,
                "full_name": emp.full_name,
                "scheduled_current_shift": emp.id in scheduled_emp_ids_current_shift,
                "scheduled_today": emp.id in scheduled_emp_ids_today,
                "state": st,
                "active_channel": sess.active_channel if sess else None,
                "shift_code": sess.shift_code if sess else active_shift,
                "updated_at": sess.updated_at.isoformat() if sess and sess.updated_at else None,
                "notes": sess.notes if sess else None,
            }
        )

    logged_in_count = (
        state_counts["Logged In"]
        + state_counts["Available"]
        + state_counts["On Call"]
        + state_counts["Handling Ticket"]
        + state_counts["On Break"]
        + state_counts["Training"]
    )
    available_count = state_counts["Available"] + state_counts["Logged In"]

    # Real ITSM queue & SLA telemetry
    all_tickets = db.query(ItsmTicket).order_by(ItsmTicket.created_at.desc()).all()
    open_tickets = [t for t in all_tickets if t.status in ("Open", "In Progress", "Escalated", "Reopened")]
    pending_emails = [t for t in open_tickets if t.channel == "emails"]
    active_calls = [t for t in open_tickets if t.channel == "calls"]
    major_incidents = [t for t in open_tickets if t.is_major_incident]
    sla_risks = [
        t
        for t in open_tickets
        if t.elapsed_resolution_minutes >= t.resolution_sla_minutes * 0.75 or t.priority == "P1"
    ]

    # Shift coverage & shortage against shift minimum requirements
    shift_status = []
    total_required_today = 0
    total_scheduled_today = 0
    total_shortage_today = 0
    for scode in ("M", "E", "N"):
        sh = shifts.get(scode)
        req = sh.min_required_agents if sh else 2
        sched = len(scheduled_today_by_shift.get(scode, []))
        shortage = max(0, req - sched)
        total_required_today += req
        total_scheduled_today += sched
        total_shortage_today += shortage
        shift_status.append(
            {
                "shift_code": scode,
                "shift_name": sh.name if sh else scode,
                "required": req,
                "scheduled": sched,
                "shortage": shortage,
                "is_current": scode == active_shift,
            }
        )

    shift_coverage_pct = round(
        min(100.0, (total_scheduled_today / max(1, total_required_today)) * 100.0), 2
    )

    active_reassignments = (
        db.query(MajorIncidentReassignment)
        .filter(MajorIncidentReassignment.is_active.is_(True))
        .count()
    )

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data_source": "live_database",
        "simulated_data_used": False,
        "target_date": today.isoformat(),
        "current_shift_code": active_shift,
        "roster_linked": roster.title if roster else None,
        "metrics": {
            "scheduled_agents_current_shift": len(scheduled_emp_ids_current_shift),
            "scheduled_agents_today": len(scheduled_emp_ids_today),
            "logged_in_agents": logged_in_count,
            "available_agents": available_count,
            "agents_on_break": state_counts["On Break"],
            "absenteeism_count": state_counts["Absent"],
            "active_voice_queue": len(active_calls),
            "pending_emails": len(pending_emails),
            "open_tickets": len([t for t in open_tickets if t.channel == "tickets"]),
            "total_open_items": len(open_tickets),
            "major_incidents_active": len(major_incidents),
            "major_incident_reassignments": active_reassignments,
            "sla_risks_count": len(sla_risks),
            "shift_coverage_pct": shift_coverage_pct,
            "staffing_shortages": total_shortage_today,
        },
        "shift_status": shift_status,
        "agents": agent_live_rows,
        "sla_risk_items": [
            {
                "id": t.id,
                "ticket_key": t.ticket_key,
                "channel": t.channel,
                "subject": t.subject,
                "priority": t.priority,
                "severity": t.severity,
                "status": t.status,
                "is_major_incident": t.is_major_incident,
                "elapsed_resolution_minutes": t.elapsed_resolution_minutes,
                "resolution_sla_minutes": t.resolution_sla_minutes,
                "actual_handling_minutes": t.actual_handling_minutes,
            }
            for t in sla_risks
        ],
    }


def find_absence_replacements(
    db: Session,
    *,
    target_date: date,
    shift_code: str,
    required_skill: str | None = None,
) -> list[dict[str, Any]]:
    """
    Recommend eligible, rested, non-conflicting backup / on-call employees
    to cover an unplanned absence or emergency staffing gap.
    """
    op_cfg = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    min_rest = op_cfg.min_rest_hours if op_cfg else 11.0
    max_ot = op_cfg.max_weekly_overtime_hours if op_cfg else 8.0
    shifts = {s.code: s for s in db.query(Shift).all()}
    target_shift = shifts.get(shift_code)

    employees = (
        db.query(Employee)
        .options(joinedload(Employee.skill_links).joinedload(EmployeeSkill.skill))
        .filter(Employee.employment_status.in_(["Active", "Probation"]))
        .order_by(Employee.employee_code)
        .all()
    )

    # Check approved leaves on target_date
    leaves = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.status == "approved",
            LeaveRequest.start_date <= target_date,
            LeaveRequest.end_date >= target_date,
        )
        .all()
    )
    on_leave_ids = {l.employee_id for l in leaves}

    # Check roster assignments around target_date (yesterday, today, tomorrow)
    prev_day = target_date - timedelta(days=1)
    next_day = target_date + timedelta(days=1)
    assigns = (
        db.query(ShiftAssignment)
        .options(joinedload(ShiftAssignment.shift))
        .filter(ShiftAssignment.work_date.in_([prev_day, target_date, next_day]))
        .all()
    )
    assign_map: dict[tuple[int, date], ShiftAssignment] = {
        (a.employee_id, a.work_date): a for a in assigns
    }

    candidates = []
    for emp in employees:
        if emp.id in on_leave_ids:
            continue
        elig = emp.shift_eligibility or ["M", "E", "N"]
        if shift_code not in elig:
            continue

        today_a = assign_map.get((emp.id, target_date))
        if today_a and today_a.assignment_type == "shift":
            continue  # already scheduled on target_date

        emp_skills = [sl.skill.name for sl in emp.skill_links]
        if required_skill and required_skill not in emp_skills:
            continue

        # Check rest period against prev_day and next_day
        rest_ok = True
        rest_note = "Rest compliant"
        if target_shift:
            prev_a = assign_map.get((emp.id, prev_day))
            if prev_a and prev_a.assignment_type == "shift" and prev_a.shift:
                r_hrs = compute_rest_hours(prev_a.shift.start_time, prev_a.shift.end_time, target_shift.start_time)
                if r_hrs < min_rest:
                    rest_ok = False
                    rest_note = f"Only {r_hrs:.1f}h rest after {prev_a.shift.code}"
            next_a = assign_map.get((emp.id, next_day))
            if rest_ok and next_a and next_a.assignment_type == "shift" and next_a.shift:
                r_hrs = compute_rest_hours(target_shift.start_time, target_shift.end_time, next_a.shift.start_time)
                if r_hrs < min_rest:
                    rest_ok = False
                    rest_note = f"Only {r_hrs:.1f}h rest before {next_a.shift.code}"

        if not rest_ok:
            continue

        score = 0
        if emp.on_call_eligible:
            score += 40
        if emp.overtime_eligible:
            score += 20
        if today_a and today_a.assignment_type == "off":
            score += 15
        score += int(emp.productivity_multiplier * 20)

        candidates.append(
            {
                "employee_id": emp.id,
                "employee_code": emp.employee_code,
                "full_name": emp.full_name,
                "on_call_eligible": emp.on_call_eligible,
                "overtime_eligible": emp.overtime_eligible,
                "max_weekly_overtime_hours": max_ot,
                "productivity_multiplier": emp.productivity_multiplier,
                "skills": emp_skills,
                "rest_status": rest_note,
                "match_score": score,
            }
        )

    candidates.sort(key=lambda c: c["match_score"], reverse=True)
    return candidates
