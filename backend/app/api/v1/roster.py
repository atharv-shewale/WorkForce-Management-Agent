from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.wfm import (
    Employee,
    EmployeeSkill,
    LeaveRequest,
    OperationalConfig,
    OvertimeRequest,
    RosterApproval,
    RosterVersion,
    Shift,
    ShiftAssignment,
    ShiftSwap,
    ShrinkageConfiguration,
    User,
    WeeklyOff,
)
from app.schemas.wfm import (
    AssignmentUpdateRequest,
    RosterDuplicateRequest,
    RosterGenerateRequest,
    ShiftSwapRequest,
)
from app.services.audit import record_audit_log
from app.services.reports import build_report_dataset, export_report_excel, export_report_pdf
from app.services.roster_engine import generate_optimal_roster
from app.services.roster_validator import validate_roster_schedule

router = APIRouter(prefix="/rosters", tags=["Shift Roster Management"])

ROSTER_MANAGERS = ["Super Admin", "Workforce Manager", "Service Desk Manager", "Team Lead"]


def _load_active_employees(db: Session) -> tuple[list[Employee], list[dict[str, Any]]]:
    emps = (
        db.query(Employee)
        .options(joinedload(Employee.skill_links).joinedload(EmployeeSkill.skill))
        .filter(Employee.employment_status.in_(["Active", "Probation"]))
        .order_by(Employee.employee_code)
        .all()
    )
    emp_dicts = [
        {
            "id": e.id,
            "employee_code": e.employee_code,
            "full_name": e.full_name,
            "designation": e.designation,
            "assigned_shift_id": e.assigned_shift_id,
            "weekly_off_preferences": e.weekly_off_preferences or [],
            "shift_eligibility": e.shift_eligibility or ["M", "E", "N"],
            "max_working_hours": e.max_working_hours,
            "overtime_eligible": e.overtime_eligible,
            "productivity_multiplier": e.productivity_multiplier,
            "ramp_up_pct": e.ramp_up_pct,
            "skills": [sl.skill.name for sl in e.skill_links],
        }
        for e in emps
    ]
    return emps, emp_dicts


def _load_active_shifts(db: Session) -> tuple[list[Shift], list[dict[str, Any]]]:
    shifts = db.query(Shift).filter(Shift.is_active.is_(True)).order_by(Shift.sort_order).all()
    shift_dicts = [
        {
            "id": s.id,
            "code": s.code,
            "name": s.name,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "duration_hours": s.duration_hours,
            "min_required_agents": s.min_required_agents,
            "color_hex": s.color_hex,
        }
        for s in shifts
    ]
    return shifts, shift_dicts


def _load_leaves_for_week(db: Session, week_start: date, week_end: date) -> dict[int, set[date]]:
    leaves = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.status == "approved",
            LeaveRequest.start_date <= week_end,
            LeaveRequest.end_date >= week_start,
        )
        .all()
    )
    out: dict[int, set[date]] = {}
    for l in leaves:
        cur = max(l.start_date, week_start)
        end = min(l.end_date, week_end)
        while cur <= end:
            out.setdefault(l.employee_id, set()).add(cur)
            cur += timedelta(days=1)
    return out


def _load_overtime_for_week(db: Session, week_start: date, week_end: date) -> dict[int, float]:
    ots = (
        db.query(OvertimeRequest)
        .filter(
            OvertimeRequest.status == "approved",
            OvertimeRequest.work_date >= week_start,
            OvertimeRequest.work_date <= week_end,
        )
        .all()
    )
    out: dict[int, float] = {}
    for o in ots:
        out[o.employee_id] = out.get(o.employee_id, 0.0) + o.hours
    return out


def _get_prev_week_context(db: Session, week_start: date) -> tuple[dict[int, dict[str, Any]], dict[int, int]]:
    prev_start = week_start - timedelta(days=7)
    prev_rv = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift))
        .filter(RosterVersion.week_start_date == prev_start)
        .order_by(RosterVersion.version_number.desc())
        .first()
    )
    tail: dict[int, dict[str, Any]] = {}
    if prev_rv:
        by_emp: dict[int, list[ShiftAssignment]] = {}
        for a in prev_rv.assignments:
            by_emp.setdefault(a.employee_id, []).append(a)
        for eid, assigns in by_emp.items():
            assigns_sorted = sorted(assigns, key=lambda x: x.work_date)
            consec = 0
            for a in reversed(assigns_sorted):
                if a.assignment_type == "shift":
                    consec += 1
                else:
                    break
            consec_nights = 0
            for a in reversed(assigns_sorted):
                if a.assignment_type == "shift" and a.shift and a.shift.code == "N":
                    consec_nights += 1
                else:
                    break
            last_a = assigns_sorted[-1] if assigns_sorted else None
            last_code = (
                last_a.shift.code
                if last_a and last_a.assignment_type == "shift" and last_a.shift
                else None
            )
            tail[eid] = {
                "consecutive_days_end": consec,
                "consecutive_nights_end": consec_nights,
                "last_shift_code": last_code,
            }

    recent_rosters = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments))
        .filter(RosterVersion.week_start_date < week_start)
        .order_by(RosterVersion.week_start_date.desc())
        .limit(4)
        .all()
    )
    wknd_counts: dict[int, int] = {}
    for rv in recent_rosters:
        for a in rv.assignments:
            if a.assignment_type == "shift" and a.day_of_week >= 5:
                wknd_counts[a.employee_id] = wknd_counts.get(a.employee_id, 0) + 1

    return tail, wknd_counts


def _serialize_roster(rv: RosterVersion, db: Session) -> dict[str, Any]:
    _, emp_dicts = _load_active_employees(db)
    shifts, shift_dicts = _load_active_shifts(db)
    shift_by_id = {s.id: s for s in shifts}

    week_dates = [rv.week_start_date + timedelta(days=i) for i in range(7)]
    by_emp: dict[int, dict[str, dict[str, Any]]] = {}
    for a in rv.assignments:
        sh = shift_by_id.get(a.shift_id) if a.shift_id else None
        by_emp.setdefault(a.employee_id, {})[a.work_date.isoformat()] = {
            "id": a.id,
            "work_date": a.work_date.isoformat(),
            "day_of_week": a.day_of_week,
            "assignment_type": a.assignment_type,
            "shift_id": a.shift_id,
            "shift_code": sh.code if sh else None,
            "shift_name": sh.name if sh else None,
            "color_hex": sh.color_hex if sh else None,
            "is_manual_override": a.is_manual_override,
            "notes": a.notes,
        }

    emp_rows = []
    for e in emp_dicts:
        eid = e["id"]
        cells = []
        worked = 0
        offs = 0
        leaves = 0
        for d in week_dates:
            cell = by_emp.get(eid, {}).get(
                d.isoformat(),
                {
                    "work_date": d.isoformat(),
                    "day_of_week": d.weekday(),
                    "assignment_type": "unassigned",
                    "shift_id": None,
                    "shift_code": None,
                    "shift_name": None,
                    "color_hex": None,
                    "is_manual_override": False,
                    "notes": None,
                },
            )
            if cell["assignment_type"] == "shift":
                worked += 1
            elif cell["assignment_type"] == "off":
                offs += 1
            elif cell["assignment_type"] == "leave":
                leaves += 1
            cells.append(cell)

        emp_rows.append(
            {
                "employee_id": eid,
                "employee_code": e["employee_code"],
                "full_name": e["full_name"],
                "designation": e["designation"],
                "skills": e["skills"],
                "worked_days": worked,
                "off_days": offs,
                "leave_days": leaves,
                "cells": cells,
            }
        )

    approvals = [
        {"action": ap.action, "comments": ap.comments, "created_at": ap.created_at.isoformat()}
        for ap in sorted(rv.approvals, key=lambda x: x.created_at, reverse=True)
    ]

    return {
        "id": rv.id,
        "week_start_date": rv.week_start_date.isoformat(),
        "week_end_date": rv.week_end_date.isoformat(),
        "version_number": rv.version_number,
        "title": rv.title,
        "status": rv.status,
        "is_locked": rv.is_locked,
        "solver_status": rv.solver_status,
        "optimization_score": rv.optimization_score,
        "week_dates": [
            {"date": d.isoformat(), "day_name": d.strftime("%a"), "is_weekend": idx >= 5}
            for idx, d in enumerate(week_dates)
        ],
        "shifts": shift_dicts,
        "rows": emp_rows,
        "validation": rv.validation_summary_json,
        "approvals": approvals,
        "created_at": rv.created_at.isoformat(),
    }


@router.get("")
def list_rosters(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rosters = (
        db.query(RosterVersion)
        .order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc())
        .all()
    )
    return [
        {
            "id": r.id,
            "week_start_date": r.week_start_date.isoformat(),
            "week_end_date": r.week_end_date.isoformat(),
            "version_number": r.version_number,
            "title": r.title,
            "status": r.status,
            "is_locked": r.is_locked,
            "solver_status": r.solver_status,
            "coverage_percentage": (r.validation_summary_json or {}).get("coverage_percentage", 0),
            "validation_score": (r.validation_summary_json or {}).get("validation_score", 100),
            "shortage_instances": (r.validation_summary_json or {}).get("shortage_instances", 0),
            "is_valid": (r.validation_summary_json or {}).get("is_valid", False),
            "created_at": r.created_at.isoformat(),
        }
        for r in rosters
    ]


@router.get("/{roster_id}")
def get_roster_detail(roster_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rv = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments), joinedload(RosterVersion.approvals))
        .filter(RosterVersion.id == roster_id)
        .first()
    )
    if not rv:
        raise HTTPException(status_code=404, detail="Roster version not found")
    return _serialize_roster(rv, db)


@router.post("/generate")
def generate_rosters(
    payload: RosterGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ROSTER_MANAGERS)),
):
    op_cfg = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    shrink_cfg = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()
    _, emp_dicts = _load_active_employees(db)
    _, shift_dicts = _load_active_shifts(db)

    weekly_days = op_cfg.weekly_working_days if op_cfg else 5
    min_rest = op_cfg.min_rest_hours if op_cfg else 11.0
    max_consec = op_cfg.max_consecutive_days if op_cfg else 6
    max_nights = op_cfg.max_consecutive_nights if op_cfg else 3
    forbid_nm = op_cfg.forbid_night_to_morning if op_cfg else True
    forbid_em = op_cfg.forbid_evening_to_morning if op_cfg else True
    max_ot = op_cfg.max_weekly_overtime_hours if op_cfg else 8.0
    shrink_pct = shrink_cfg.total_shrinkage_pct if shrink_cfg else 30.0
    weights = (
        {
            "shift_consistency": op_cfg.weight_shift_consistency,
            "weekend_fairness": op_cfg.weight_weekend_fairness,
            "preferences": op_cfg.weight_preferences,
            "skill_coverage": op_cfg.weight_skill_coverage,
            "night_fatigue": op_cfg.weight_night_fatigue,
        }
        if op_cfg
        else None
    )

    monday = payload.week_start_date - timedelta(days=payload.week_start_date.weekday())
    created_rosters = []

    for w_idx in range(payload.weeks_count):
        wk_start = monday + timedelta(days=w_idx * 7)
        wk_end = wk_start + timedelta(days=6)
        leaves = _load_leaves_for_week(db, wk_start, wk_end)
        prev_tail, hist_wknds = _get_prev_week_context(db, wk_start)

        res = generate_optimal_roster(
            employees=emp_dicts,
            shifts=shift_dicts,
            week_start=wk_start,
            leave_dates_by_emp=leaves,
            prev_week_tail=prev_tail,
            historical_weekend_shifts=hist_wknds,
            weekly_working_days=weekly_days,
            min_rest_hours=min_rest,
            max_consecutive_days=max_consec,
            max_consecutive_nights=max_nights,
            forbid_night_to_morning=forbid_nm,
            forbid_evening_to_morning=forbid_em,
            max_weekly_overtime_hours=max_ot,
            shrinkage_pct=shrink_pct,
            weights=weights,
        )

        if not res["feasible"]:
            db.rollback()
            raise HTTPException(
                status_code=422,
                detail={
                    "message": f"Cannot generate a valid roster for week {wk_start.isoformat()}",
                    "week_start_date": wk_start.isoformat(),
                    "solver_status": res["solver_status"],
                    "conflicts": res["conflicts"],
                },
            )

        existing_versions = db.query(RosterVersion).filter(RosterVersion.week_start_date == wk_start).count()
        title_base = payload.title_prefix or f"Week of {wk_start.isoformat()}"
        rv = RosterVersion(
            week_start_date=wk_start,
            week_end_date=wk_end,
            version_number=existing_versions + 1,
            title=f"{title_base} (v{existing_versions + 1})",
            status="draft",
            is_locked=False,
            solver_status=res["solver_status"],
            optimization_score=res["optimization_score"],
            validation_summary_json=res["validation"],
            created_by=current_user.id,
        )
        db.add(rv)
        db.flush()

        for a in res["assignments"]:
            db.add(
                ShiftAssignment(
                    roster_version_id=rv.id,
                    employee_id=a["employee_id"],
                    work_date=a["work_date"],
                    day_of_week=a["day_of_week"],
                    shift_id=a["shift_id"],
                    assignment_type=a["assignment_type"],
                    is_manual_override=False,
                )
            )
            if a["assignment_type"] == "off":
                db.add(WeeklyOff(roster_version_id=rv.id, employee_id=a["employee_id"], off_date=a["work_date"], is_weekend_off=a["day_of_week"] >= 5))

        db.add(RosterApproval(roster_version_id=rv.id, action="generated", actor_id=current_user.id, comments=f"Auto-generated via OR-Tools CP-SAT ({res['solver_status']})"))
        record_audit_log(
            db,
            action="ROSTER_GENERATED",
            entity_type="RosterVersion",
            entity_id=rv.id,
            user_id=current_user.id,
            username=current_user.username,
            details={"week_start": wk_start.isoformat(), "version": rv.version_number, "validation_score": res["validation"]["validation_score"]},
        )
        db.commit()
        created_rosters.append(rv.id)

    first_rv = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments), joinedload(RosterVersion.approvals))
        .filter(RosterVersion.id == created_rosters[0])
        .first()
    )
    return {"created_ids": created_rosters, "roster": _serialize_roster(first_rv, db)}


def _revalidate_and_persist(db: Session, rv: RosterVersion) -> dict[str, Any]:
    op_cfg = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    shrink_cfg = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()
    _, emp_dicts = _load_active_employees(db)
    shifts, shift_dicts = _load_active_shifts(db)
    shift_by_id = {s.id: s for s in shifts}

    week_dates = [rv.week_start_date + timedelta(days=i) for i in range(7)]
    leaves = _load_leaves_for_week(db, rv.week_start_date, rv.week_end_date)
    ot_by_emp = _load_overtime_for_week(db, rv.week_start_date, rv.week_end_date)
    prev_tail, hist_wknds = _get_prev_week_context(db, rv.week_start_date)

    assign_dicts = [
        {
            "employee_id": a.employee_id,
            "work_date": a.work_date,
            "assignment_type": a.assignment_type,
            "shift_id": a.shift_id,
            "shift_code": shift_by_id[a.shift_id].code if a.shift_id and a.shift_id in shift_by_id else None,
        }
        for a in rv.assignments
    ]

    return validate_roster_schedule(
        employees=emp_dicts,
        shifts=shift_dicts,
        assignments=assign_dicts,
        week_dates=week_dates,
        leave_dates_by_emp=leaves,
        prev_week_tail=prev_tail,
        historical_weekend_shifts=hist_wknds,
        approved_overtime_hours_by_emp=ot_by_emp,
        weekly_working_days=op_cfg.weekly_working_days if op_cfg else 5,
        min_rest_hours=op_cfg.min_rest_hours if op_cfg else 11.0,
        max_consecutive_days=op_cfg.max_consecutive_days if op_cfg else 6,
        max_consecutive_nights=op_cfg.max_consecutive_nights if op_cfg else 3,
        forbid_night_to_morning=op_cfg.forbid_night_to_morning if op_cfg else True,
        forbid_evening_to_morning=op_cfg.forbid_evening_to_morning if op_cfg else True,
        max_weekly_overtime_hours=op_cfg.max_weekly_overtime_hours if op_cfg else 8.0,
        shrinkage_pct=shrink_cfg.total_shrinkage_pct if shrink_cfg else 30.0,
    )


@router.put("/{roster_id}/assignment")
def update_single_assignment(
    roster_id: int,
    payload: AssignmentUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ROSTER_MANAGERS)),
):
    rv = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments), joinedload(RosterVersion.approvals))
        .filter(RosterVersion.id == roster_id)
        .first()
    )
    if not rv:
        raise HTTPException(status_code=404, detail="Roster not found")
    if rv.is_locked:
        raise HTTPException(status_code=400, detail="Roster is locked. Unlock before making manual modifications.")
    if not (rv.week_start_date <= payload.work_date <= rv.week_end_date):
        raise HTTPException(status_code=400, detail="Date is outside this roster week")
    if payload.assignment_type not in ("shift", "off", "leave", "unassigned"):
        raise HTTPException(status_code=400, detail="Invalid assignment type")

    target_shift = None
    if payload.assignment_type == "shift":
        if not payload.shift_code:
            raise HTTPException(status_code=400, detail="shift_code is required for shift assignment")
        target_shift = db.query(Shift).filter(Shift.code == payload.shift_code).first()
        if not target_shift:
            raise HTTPException(status_code=404, detail="Shift code not found")

    cell = next(
        (a for a in rv.assignments if a.employee_id == payload.employee_id and a.work_date == payload.work_date),
        None,
    )
    if not cell:
        cell = ShiftAssignment(
            roster_version_id=rv.id,
            employee_id=payload.employee_id,
            work_date=payload.work_date,
            day_of_week=payload.work_date.weekday(),
        )
        rv.assignments.append(cell)

    old_state = (cell.assignment_type, cell.shift_id, cell.is_manual_override, cell.notes)
    cell.assignment_type = payload.assignment_type
    cell.shift_id = target_shift.id if target_shift else None
    cell.is_manual_override = True
    cell.notes = payload.notes

    validation = _revalidate_and_persist(db, rv)
    if not validation["is_valid"] and not payload.force_save:
        cell.assignment_type, cell.shift_id, cell.is_manual_override, cell.notes = old_state
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Manual edit violates roster constraints",
                "violations": validation["hard_violations"],
                "warnings": validation["soft_warnings"],
            },
        )

    rv.validation_summary_json = validation
    db.query(WeeklyOff).filter(
        WeeklyOff.roster_version_id == rv.id,
        WeeklyOff.employee_id == payload.employee_id,
        WeeklyOff.off_date == payload.work_date,
    ).delete()
    if payload.assignment_type == "off":
        db.add(WeeklyOff(roster_version_id=rv.id, employee_id=payload.employee_id, off_date=payload.work_date, is_weekend_off=payload.work_date.weekday() >= 5, reason="Manual weekly off update"))

    record_audit_log(
        db,
        action="ROSTER_MANUAL_EDIT",
        entity_type="RosterVersion",
        entity_id=rv.id,
        user_id=current_user.id,
        username=current_user.username,
        details={"employee_id": payload.employee_id, "work_date": payload.work_date.isoformat(), "assignment_type": payload.assignment_type, "shift_code": payload.shift_code},
    )
    db.commit()
    db.refresh(rv)
    return _serialize_roster(rv, db)


@router.post("/{roster_id}/swap")
def swap_shifts(
    roster_id: int,
    payload: ShiftSwapRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ROSTER_MANAGERS)),
):
    rv = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments), joinedload(RosterVersion.approvals))
        .filter(RosterVersion.id == roster_id)
        .first()
    )
    if not rv:
        raise HTTPException(status_code=404, detail="Roster not found")
    if rv.is_locked:
        raise HTTPException(status_code=400, detail="Roster is locked. Unlock before swapping shifts.")
    if payload.requester_id == payload.target_employee_id:
        raise HTTPException(status_code=400, detail="Select two different employees to swap")

    a1 = next((a for a in rv.assignments if a.employee_id == payload.requester_id and a.work_date == payload.swap_date), None)
    a2 = next((a for a in rv.assignments if a.employee_id == payload.target_employee_id and a.work_date == payload.swap_date), None)
    if not a1 or not a2:
        raise HTTPException(status_code=404, detail="Assignments for swap date not found")

    old1 = (a1.assignment_type, a1.shift_id)
    old2 = (a2.assignment_type, a2.shift_id)
    a1.assignment_type, a1.shift_id = old2
    a2.assignment_type, a2.shift_id = old1
    a1.is_manual_override = True
    a2.is_manual_override = True

    validation = _revalidate_and_persist(db, rv)
    if not validation["is_valid"]:
        a1.assignment_type, a1.shift_id = old1
        a2.assignment_type, a2.shift_id = old2
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={"message": "Shift swap violates roster constraints", "violations": validation["hard_violations"]},
        )

    rv.validation_summary_json = validation
    shifts = {s.id: s.code for s in db.query(Shift).all()}
    db.add(
        ShiftSwap(
            roster_version_id=rv.id,
            requester_id=payload.requester_id,
            target_employee_id=payload.target_employee_id,
            swap_date=payload.swap_date,
            requester_shift_code=shifts.get(old1[1], old1[0].upper()),
            target_shift_code=shifts.get(old2[1], old2[0].upper()),
            status="approved",
            validation_notes="Validated against all 10 pre-publish rules",
        )
    )
    record_audit_log(db, action="SHIFT_SWAPPED", entity_type="RosterVersion", entity_id=rv.id, user_id=current_user.id, username=current_user.username, details={"requester_id": payload.requester_id, "target_employee_id": payload.target_employee_id, "swap_date": payload.swap_date.isoformat()})
    db.commit()
    db.refresh(rv)
    return _serialize_roster(rv, db)


@router.post("/{roster_id}/validate")
def run_prepublish_validation(
    roster_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rv = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments))
        .filter(RosterVersion.id == roster_id)
        .first()
    )
    if not rv:
        raise HTTPException(status_code=404, detail="Roster not found")
    val = _revalidate_and_persist(db, rv)
    rv.validation_summary_json = val
    db.commit()
    return val


@router.post("/{roster_id}/approve")
def approve_roster(
    roster_id: int,
    comments: str = "Approved for publication",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Super Admin", "Workforce Manager", "Service Desk Manager"])),
):
    rv = (
        db.query(RosterVersion)
        .options(joinedload(RosterVersion.assignments))
        .filter(RosterVersion.id == roster_id)
        .first()
    )
    if not rv:
        raise HTTPException(status_code=404, detail="Roster not found")
    val = _revalidate_and_persist(db, rv)
    rv.validation_summary_json = val
    if not val.get("can_publish", False):
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Pre-publish validation failed; resolve hard exceptions before approving/publishing.",
                "validation_score": val.get("validation_score", 0),
                "violations": val.get("hard_violations", []),
            },
        )
    rv.status = "approved"
    db.add(RosterApproval(roster_version_id=rv.id, action="approved", actor_id=current_user.id, comments=comments))
    record_audit_log(db, action="ROSTER_APPROVED", entity_type="RosterVersion", entity_id=rv.id, user_id=current_user.id, username=current_user.username, details={"validation_score": val["validation_score"]})
    db.commit()
    return {"id": rv.id, "status": rv.status, "validation_score": val["validation_score"]}


@router.post("/{roster_id}/lock")
def toggle_lock_roster(
    roster_id: int,
    locked: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Super Admin", "Workforce Manager", "Service Desk Manager"])),
):
    rv = db.query(RosterVersion).filter(RosterVersion.id == roster_id).first()
    if not rv:
        raise HTTPException(status_code=404, detail="Roster not found")
    rv.is_locked = locked
    rv.status = "locked" if locked else "approved"
    db.add(RosterApproval(roster_version_id=rv.id, action="locked" if locked else "unlocked", actor_id=current_user.id, comments="Roster locked" if locked else "Roster unlocked"))
    record_audit_log(db, action="ROSTER_LOCKED" if locked else "ROSTER_UNLOCKED", entity_type="RosterVersion", entity_id=rv.id, user_id=current_user.id, username=current_user.username)
    db.commit()
    return {"id": rv.id, "is_locked": rv.is_locked, "status": rv.status}


@router.post("/{roster_id}/duplicate")
def duplicate_roster(
    roster_id: int,
    payload: RosterDuplicateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ROSTER_MANAGERS)),
):
    src = db.query(RosterVersion).options(joinedload(RosterVersion.assignments)).filter(RosterVersion.id == roster_id).first()
    if not src:
        raise HTTPException(status_code=404, detail="Source roster not found")

    target_monday = payload.target_week_start - timedelta(days=payload.target_week_start.weekday())
    target_sunday = target_monday + timedelta(days=6)
    existing_v = db.query(RosterVersion).filter(RosterVersion.week_start_date == target_monday).count()

    clone = RosterVersion(
        week_start_date=target_monday,
        week_end_date=target_sunday,
        version_number=existing_v + 1,
        title=f"Week of {target_monday.isoformat()} (Duplicated from {src.week_start_date.isoformat()})",
        status="draft",
        is_locked=False,
        solver_status="DUPLICATED",
        optimization_score=src.optimization_score,
        created_by=current_user.id,
    )
    db.add(clone)
    db.flush()

    leaves = _load_leaves_for_week(db, target_monday, target_sunday)
    for a in src.assignments:
        new_date = target_monday + timedelta(days=a.day_of_week)
        emp_leaves = leaves.get(a.employee_id, set())
        atype = "leave" if new_date in emp_leaves else a.assignment_type
        sid = None if atype != "shift" else a.shift_id
        db.add(ShiftAssignment(roster_version_id=clone.id, employee_id=a.employee_id, work_date=new_date, day_of_week=a.day_of_week, shift_id=sid, assignment_type=atype, is_manual_override=False))
        if atype == "off":
            db.add(WeeklyOff(roster_version_id=clone.id, employee_id=a.employee_id, off_date=new_date, is_weekend_off=a.day_of_week >= 5))
    db.flush()
    clone = db.query(RosterVersion).options(joinedload(RosterVersion.assignments), joinedload(RosterVersion.approvals)).filter(RosterVersion.id == clone.id).first()
    clone.validation_summary_json = _revalidate_and_persist(db, clone)
    db.add(RosterApproval(roster_version_id=clone.id, action="duplicated", actor_id=current_user.id, comments=f"Copied from roster #{src.id}"))
    db.commit()
    return _serialize_roster(clone, db)


@router.get("/{roster_id}/export")
def export_roster(
    roster_id: int,
    format: str = "excel",
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    dataset = build_report_dataset(db, "employee_shift_roster", roster_id=roster_id)
    if format == "pdf":
        content = export_report_pdf(dataset)
        return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=roster_{roster_id}.pdf"})
    content = export_report_excel(dataset)
    return Response(content=content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename=roster_{roster_id}.xlsx"})
