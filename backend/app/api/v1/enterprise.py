from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.wfm import (
    AgentPresenceSession,
    CrossTrainingRecord,
    Employee,
    FinancialConfig,
    ForecastScenario,
    HistoricalDemandRecord,
    ItsmTicket,
    MajorIncidentReassignment,
    OperationalConfig,
    OvertimeRequest,
    PublicHoliday,
    SeasonalFactor,
    Skill,
    User,
)
from app.services.calculator import calculate_from_db
from app.services.forecasting import run_forecast_projection
from app.schemas.wfm import (
    CrossTrainingCreateRequest,
    FinancialConfigUpdate,
    HistoricalDemandItem,
    ItsmTicketCreate,
    ItsmTicketUpdate,
    MajorIncidentReassignRequest,
    OvertimeCreateRequest,
    PresenceUpdateRequest,
    PublicHolidayCreate,
    WhatIfRequest,
)
from app.services.audit import record_audit_log
from app.services.demand import compare_forecast_vs_actual, generate_interval_demand_plan
from app.services.financial import calculate_monthly_financials, run_what_if_simulation
from app.services.operations import find_absence_replacements, get_command_centre_snapshot

router = APIRouter(prefix="/enterprise", tags=["Enterprise Operations, ITSM, Financial & Resilience"])

MANAGERS = ["Super Admin", "Workforce Manager", "Service Desk Manager", "Team Lead"]
FINANCE_ROLES = ["Super Admin", "Workforce Manager", "Service Desk Manager"]


# --- B. Advanced Demand Engine ---

@router.get("/demand/intervals")
def get_interval_demand(
    target_date: date | None = None,
    interval_minutes: int = 60,
    peak_multiplier: float = 1.0,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if interval_minutes not in (30, 60):
        raise HTTPException(status_code=400, detail="interval_minutes must be 30 or 60")
    return generate_interval_demand_plan(
        db,
        target_date=target_date or date.today(),
        interval_minutes=interval_minutes,
        peak_multiplier=peak_multiplier,
    )


@router.get("/demand/holidays")
def list_holidays(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.query(PublicHoliday).order_by(PublicHoliday.holiday_date).all()
    return [
        {"id": h.id, "holiday_date": h.holiday_date.isoformat(), "name": h.name, "demand_multiplier": h.demand_multiplier, "is_active": h.is_active}
        for h in rows
    ]


@router.post("/demand/holidays", status_code=status.HTTP_201_CREATED)
def add_holiday(
    payload: PublicHolidayCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(FINANCE_ROLES)),
):
    if db.query(PublicHoliday).filter(PublicHoliday.holiday_date == payload.holiday_date).first():
        raise HTTPException(status_code=400, detail="Holiday already exists for this date")
    h = PublicHoliday(**payload.model_dump())
    db.add(h)
    record_audit_log(db, action="HOLIDAY_ADDED", entity_type="PublicHoliday", user_id=current_user.id, username=current_user.username, details={"date": payload.holiday_date.isoformat(), "name": payload.name})
    db.commit()
    db.refresh(h)
    return {"id": h.id, "holiday_date": h.holiday_date.isoformat(), "name": h.name, "demand_multiplier": h.demand_multiplier}


@router.get("/demand/seasonal")
def list_seasonal_factors(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return [
        {"id": s.id, "month_number": s.month_number, "label": s.label, "multiplier": s.multiplier}
        for s in db.query(SeasonalFactor).order_by(SeasonalFactor.month_number).all()
    ]


@router.post("/demand/historical-import", status_code=status.HTTP_201_CREATED)
def import_historical_demand(
    items: list[HistoricalDemandItem],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGERS)),
):
    for item in items:
        db.add(HistoricalDemandRecord(**item.model_dump()))
    record_audit_log(db, action="HISTORICAL_DEMAND_IMPORTED", entity_type="HistoricalDemandRecord", user_id=current_user.id, username=current_user.username, details={"records_count": len(items)})
    db.commit()
    return {"imported": len(items)}


@router.get("/demand/forecast-vs-actual")
def get_forecast_vs_actual(
    channel: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return compare_forecast_vs_actual(db, channel=channel)


# --- E. ITSM Integration & Major Incident Reassignment ---

@router.get("/itsm/tickets")
def list_itsm_tickets(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    tickets = db.query(ItsmTicket).options(joinedload(ItsmTicket.assigned_employee)).order_by(ItsmTicket.created_at.desc()).all()
    reassignments = db.query(MajorIncidentReassignment).filter(MajorIncidentReassignment.is_active.is_(True)).all()
    return {
        "tickets": [
            {
                "id": t.id,
                "ticket_key": t.ticket_key,
                "channel": t.channel,
                "subject": t.subject,
                "priority": t.priority,
                "severity": t.severity,
                "status": t.status,
                "is_major_incident": t.is_major_incident,
                "reopen_count": t.reopen_count,
                "response_sla_minutes": t.response_sla_minutes,
                "resolution_sla_minutes": t.resolution_sla_minutes,
                "actual_handling_minutes": t.actual_handling_minutes,
                "elapsed_resolution_minutes": t.elapsed_resolution_minutes,
                "assigned_employee_id": t.assigned_employee_id,
                "assigned_employee_code": t.assigned_employee.employee_code if t.assigned_employee else None,
                "sla_breach_risk": t.status != "Resolved" and t.elapsed_resolution_minutes >= t.resolution_sla_minutes * 0.75,
                "created_at": t.created_at.isoformat(),
            }
            for t in tickets
        ],
        "reassignments": [
            {
                "id": r.id,
                "ticket_id": r.ticket_id,
                "employee_id": r.employee_id,
                "from_channel": r.from_channel,
                "to_role": r.to_role,
                "notes": r.notes,
                "created_at": r.created_at.isoformat(),
            }
            for r in reassignments
        ],
    }


@router.post("/itsm/tickets", status_code=status.HTTP_201_CREATED)
def create_itsm_ticket(
    payload: ItsmTicketCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if db.query(ItsmTicket).filter(ItsmTicket.ticket_key == payload.ticket_key).first():
        raise HTTPException(status_code=400, detail="Ticket key already exists")
    t = ItsmTicket(**payload.model_dump())
    db.add(t)
    record_audit_log(db, action="ITSM_TICKET_CREATED", entity_type="ItsmTicket", user_id=current_user.id, username=current_user.username, details={"ticket_key": payload.ticket_key, "priority": payload.priority})
    db.commit()
    db.refresh(t)
    return {"id": t.id, "ticket_key": t.ticket_key, "status": t.status}


@router.patch("/itsm/tickets/{ticket_id}")
def update_itsm_ticket(
    ticket_id: int,
    payload: ItsmTicketUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    t = db.query(ItsmTicket).filter(ItsmTicket.id == ticket_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Ticket not found")
    data = payload.model_dump(exclude_unset=True)
    reopen = data.pop("reopen", False)
    if reopen:
        t.reopen_count += 1
        t.status = "Reopened"
        t.resolved_at = None
    for k, v in data.items():
        setattr(t, k, v)
    if payload.status == "In Progress" and not t.first_response_at:
        t.first_response_at = datetime.now(timezone.utc)
    if payload.status == "Resolved":
        t.resolved_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": t.id, "status": t.status, "reopen_count": t.reopen_count}


@router.post("/itsm/major-incident-reassign")
def reassign_major_incident_staff(
    payload: MajorIncidentReassignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGERS)),
):
    t = db.query(ItsmTicket).filter(ItsmTicket.id == payload.ticket_id).first()
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not t or not emp:
        raise HTTPException(status_code=404, detail="Ticket or Employee not found")
    t.is_major_incident = True
    t.assigned_employee_id = emp.id
    r = MajorIncidentReassignment(**payload.model_dump())
    db.add(r)
    sess = db.query(AgentPresenceSession).filter(AgentPresenceSession.employee_id == emp.id).first()
    if sess:
        sess.state = "Handling Ticket"
        sess.active_channel = "major_incident"
        sess.notes = f"Reassigned to {t.ticket_key}"
    record_audit_log(db, action="MAJOR_INCIDENT_REASSIGNMENT", entity_type="ItsmTicket", entity_id=t.id, user_id=current_user.id, username=current_user.username, details={"employee_code": emp.employee_code, "ticket_key": t.ticket_key})
    db.commit()
    return {"status": "reassigned", "ticket_key": t.ticket_key, "employee_code": emp.employee_code}


# --- F. Real-Time Operations Command Centre ---

@router.get("/command-centre")
def command_centre(
    target_date: date | None = None,
    shift_code: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return get_command_centre_snapshot(db, target_date=target_date, shift_code=shift_code)


@router.put("/command-centre/presence")
def update_agent_presence(
    payload: PresenceUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    valid_states = {"Logged In", "Available", "On Call", "Handling Ticket", "On Break", "Training", "Absent", "Offline"}
    if payload.state not in valid_states:
        raise HTTPException(status_code=400, detail=f"Invalid presence state. Must be one of {sorted(valid_states)}")
    # Agents can only update their own session; managers can update any
    if current_user.role == "Agent" and current_user.employee_id != payload.employee_id:
        raise HTTPException(status_code=403, detail="Agents can only update their own live presence status")

    sess = db.query(AgentPresenceSession).filter(AgentPresenceSession.employee_id == payload.employee_id).first()
    if not sess:
        sess = AgentPresenceSession(employee_id=payload.employee_id)
        db.add(sess)
    sess.state = payload.state
    sess.active_channel = payload.active_channel
    if payload.shift_code:
        sess.shift_code = payload.shift_code
    if payload.state in ("Logged In", "Available") and not sess.logged_in_at:
        sess.logged_in_at = datetime.now(timezone.utc)
    if payload.state == "Offline":
        sess.logged_in_at = None
    sess.notes = payload.notes
    db.commit()
    return {"employee_id": payload.employee_id, "state": sess.state}


# --- G. Workforce Resilience ---

@router.get("/resilience/replacements")
def get_absence_replacements(
    target_date: date,
    shift_code: str = "M",
    required_skill: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return find_absence_replacements(db, target_date=target_date, shift_code=shift_code, required_skill=required_skill)


@router.get("/resilience/overtime")
def list_overtime_requests(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.query(OvertimeRequest).options(joinedload(OvertimeRequest.employee)).order_by(OvertimeRequest.created_at.desc()).all()
    return [
        {
            "id": o.id,
            "employee_id": o.employee_id,
            "employee_code": o.employee.employee_code if o.employee else None,
            "employee_name": o.employee.full_name if o.employee else None,
            "work_date": o.work_date.isoformat(),
            "hours": o.hours,
            "request_type": o.request_type,
            "reason": o.reason,
            "status": o.status,
        }
        for o in rows
    ]


@router.post("/resilience/overtime", status_code=status.HTTP_201_CREATED)
def create_overtime_request(
    payload: OvertimeCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    if not emp.overtime_eligible and payload.request_type == "overtime":
        raise HTTPException(status_code=400, detail=f"{emp.employee_code} is marked not overtime-eligible")
    op = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    max_ot = op.max_weekly_overtime_hours if op else 8.0
    if payload.hours > max_ot:
        raise HTTPException(status_code=400, detail=f"Requested hours ({payload.hours}h) exceed weekly overtime cap ({max_ot}h)")

    req_status = "approved" if current_user.role in FINANCE_ROLES else "pending"
    ot = OvertimeRequest(
        **payload.model_dump(),
        status=req_status,
        approved_by=current_user.id if req_status == "approved" else None,
    )
    db.add(ot)
    record_audit_log(db, action="OVERTIME_REQUESTED", entity_type="OvertimeRequest", user_id=current_user.id, username=current_user.username, details={"employee_code": emp.employee_code, "hours": payload.hours, "status": req_status})
    db.commit()
    db.refresh(ot)
    return {"id": ot.id, "status": ot.status}


@router.put("/resilience/overtime/{ot_id}/status")
def update_overtime_status(
    ot_id: int,
    status_value: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(FINANCE_ROLES)),
):
    if status_value not in ("approved", "rejected", "pending"):
        raise HTTPException(status_code=400, detail="Invalid status")
    ot = db.query(OvertimeRequest).filter(OvertimeRequest.id == ot_id).first()
    if not ot:
        raise HTTPException(status_code=404, detail="Overtime request not found")
    ot.status = status_value
    ot.approved_by = current_user.id if status_value == "approved" else None
    db.commit()
    return {"id": ot.id, "status": ot.status}


@router.get("/resilience/cross-training")
def list_cross_training(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.query(CrossTrainingRecord).options(joinedload(CrossTrainingRecord.employee), joinedload(CrossTrainingRecord.target_skill)).all()
    return [
        {
            "id": r.id,
            "employee_id": r.employee_id,
            "employee_code": r.employee.employee_code if r.employee else None,
            "employee_name": r.employee.full_name if r.employee else None,
            "target_skill_id": r.target_skill_id,
            "target_skill_name": r.target_skill.name if r.target_skill else None,
            "progress_pct": r.progress_pct,
            "status": r.status,
            "target_date": r.target_date.isoformat() if r.target_date else None,
        }
        for r in rows
    ]


@router.post("/resilience/cross-training", status_code=status.HTTP_201_CREATED)
def create_cross_training(
    payload: CrossTrainingCreateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(MANAGERS)),
):
    rec = CrossTrainingRecord(**payload.model_dump())
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "status": rec.status}


# --- H. Financial Planning & J. What-If Management Intelligence ---

@router.get("/financial/summary")
def get_financial_summary(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(FINANCE_ROLES)),
):
    fin = db.query(FinancialConfig).filter(FinancialConfig.is_active.is_(True)).first()
    calc = calculate_from_db(db, save_snapshot=False)
    current = calculate_monthly_financials(db)
    recommended = calculate_monthly_financials(
        db,
        headcount_override=calc["recommended_headcount"],
        new_hires_count=max(0, calc["recommended_headcount"] - calc["active_employees"]),
        total_interactions=calc["total_monthly_volume"],
    )
    scenarios = [
        {"scenario": f"Current Active Staff ({current['headcount']} agents)", **current},
        {"scenario": f"Recommended Staffing ({calc['recommended_headcount']} agents)", **recommended},
    ]
    for sc in db.query(ForecastScenario).order_by(ForecastScenario.id).all():
        proj = run_forecast_projection(
            name=sc.name,
            call_volume=sc.call_volume,
            email_volume=sc.email_volume,
            ticket_volume=sc.ticket_volume,
            call_aht=sc.call_aht,
            email_aht=sc.email_aht,
            ticket_aht=sc.ticket_aht,
            monthly_growth_pct=sc.monthly_growth_pct,
            shrinkage_pct=sc.shrinkage_pct,
            working_days_per_week=sc.working_days_per_week,
            weekend_workload_pct=sc.weekend_workload_pct,
            horizon_months=sc.horizon_months,
            current_headcount=calc["active_employees"],
        )
        final_hc = proj["final_headcount"]
        final_vol = proj["projections"][-1]["total_volume"]
        scenarios.append(
            {
                "scenario": sc.name,
                **calculate_monthly_financials(
                    db,
                    headcount_override=final_hc,
                    new_hires_count=max(0, final_hc - calc["active_employees"]),
                    total_interactions=final_vol,
                ),
            }
        )
    return {
        "config": {
            "name": fin.name,
            "base_hourly_rate": fin.base_hourly_rate,
            "overtime_multiplier": fin.overtime_multiplier,
            "night_allowance_pct": fin.night_allowance_pct,
            "weekend_allowance_pct": fin.weekend_allowance_pct,
            "benefits_overhead_pct": fin.benefits_overhead_pct,
            "recruitment_cost_per_hire": fin.recruitment_cost_per_hire,
            "training_cost_per_hire": fin.training_cost_per_hire,
        }
        if fin
        else None,
        "current": current,
        "scenario_comparisons": scenarios,
    }


@router.put("/financial/config")
def update_financial_config(
    payload: FinancialConfigUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(FINANCE_ROLES)),
):
    fin = db.query(FinancialConfig).filter(FinancialConfig.is_active.is_(True)).first()
    if not fin:
        fin = FinancialConfig(is_active=True)
        db.add(fin)
    for k, v in payload.model_dump().items():
        setattr(fin, k, v)
    record_audit_log(db, action="FINANCIAL_CONFIG_UPDATED", entity_type="FinancialConfig", user_id=current_user.id, username=current_user.username, details=payload.model_dump())
    db.commit()
    return {"status": "updated"}


@router.post("/what-if")
def execute_what_if(
    payload: WhatIfRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return run_what_if_simulation(db, **payload.model_dump())
