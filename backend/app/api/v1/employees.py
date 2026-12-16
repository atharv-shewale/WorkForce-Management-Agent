from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.wfm import Employee, EmployeeSkill, LeaveRequest, Skill, User
from app.schemas.wfm import EmployeeCreate, EmployeeUpdate, LeaveRequestCreate
from app.services.audit import record_audit_log

router = APIRouter(prefix="/employees", tags=["Employee & Leave Management"])

MANAGERS = ["Super Admin", "Workforce Manager", "Service Desk Manager", "Team Lead"]
PRIVACY_UNMASKED_ROLES = {"Super Admin", "Workforce Manager", "Service Desk Manager"}


def _mask_phone(phone: str) -> str:
    if len(phone) <= 4:
        return "****"
    return f"***-***-{phone[-4:]}"


def _serialize_employee(emp: Employee, viewer: User | None = None) -> dict:
    is_privileged = viewer is None or viewer.role in PRIVACY_UNMASKED_ROLES
    is_self = viewer is not None and viewer.employee_id == emp.id

    return {
        "id": emp.id,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
        "designation": emp.designation,
        "email": emp.email if (is_privileged or is_self or viewer.role == "Team Lead") else "[Protected]",
        "contact_number": emp.contact_number if (is_privileged or is_self) else _mask_phone(emp.contact_number),
        "joining_date": emp.joining_date.isoformat(),
        "employment_status": emp.employment_status,
        "assigned_shift_id": emp.assigned_shift_id,
        "assigned_shift_code": emp.assigned_shift.code if emp.assigned_shift else None,
        "assigned_shift_name": emp.assigned_shift.name if emp.assigned_shift else None,
        "weekly_off_preferences": emp.weekly_off_preferences or [],
        "max_working_hours": emp.max_working_hours,
        "shift_eligibility": emp.shift_eligibility or ["M", "E", "N"],
        "leave_status": emp.leave_status,
        "productivity_multiplier": emp.productivity_multiplier,
        "ramp_up_pct": emp.ramp_up_pct,
        "overtime_eligible": emp.overtime_eligible,
        "on_call_eligible": emp.on_call_eligible,
        "hourly_rate_usd": emp.hourly_rate_usd if is_privileged else None,
        "max_concurrent_tasks": emp.max_concurrent_tasks,
        "pii_masked": not (is_privileged or is_self),
        "skills": [
            {
                "id": sl.skill.id,
                "code": sl.skill.code,
                "name": sl.skill.name,
                "channel": sl.skill.channel,
                "proficiency_level": sl.proficiency_level,
            }
            for sl in emp.skill_links
        ],
    }


@router.get("")
def list_employees(
    search: str | None = None,
    status_filter: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Employee).options(
        joinedload(Employee.assigned_shift),
        joinedload(Employee.skill_links).joinedload(EmployeeSkill.skill),
    )
    if status_filter:
        q = q.filter(Employee.employment_status == status_filter)
    employees = q.order_by(Employee.employee_code).all()
    if search:
        s = search.lower()
        employees = [
            e
            for e in employees
            if s in e.employee_code.lower() or s in e.full_name.lower() or s in e.designation.lower()
        ]
    return [_serialize_employee(e, current_user) for e in employees]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGERS)),
):
    if db.query(Employee).filter((Employee.employee_code == payload.employee_code) | (Employee.email == payload.email)).first():
        raise HTTPException(status_code=400, detail="Employee ID or email already exists")

    emp = Employee(
        employee_code=payload.employee_code,
        full_name=payload.full_name,
        designation=payload.designation,
        email=payload.email,
        contact_number=payload.contact_number,
        joining_date=payload.joining_date,
        employment_status=payload.employment_status,
        assigned_shift_id=payload.assigned_shift_id,
        weekly_off_preferences=payload.weekly_off_preferences,
        max_working_hours=payload.max_working_hours,
        shift_eligibility=payload.shift_eligibility,
        leave_status=payload.leave_status,
        productivity_multiplier=payload.productivity_multiplier,
        ramp_up_pct=payload.ramp_up_pct,
        overtime_eligible=payload.overtime_eligible,
        on_call_eligible=payload.on_call_eligible,
        hourly_rate_usd=payload.hourly_rate_usd,
        max_concurrent_tasks=payload.max_concurrent_tasks,
    )
    db.add(emp)
    db.flush()

    if payload.skill_ids:
        valid_skills = db.query(Skill).filter(Skill.id.in_(payload.skill_ids)).all()
        for sk in valid_skills:
            db.add(EmployeeSkill(employee_id=emp.id, skill_id=sk.id, proficiency_level=4))

    record_audit_log(
        db,
        action="EMPLOYEE_CREATED",
        entity_type="Employee",
        entity_id=emp.id,
        user_id=current_user.id,
        username=current_user.username,
        details={"employee_code": emp.employee_code, "full_name": emp.full_name},
    )
    db.commit()
    emp = (
        db.query(Employee)
        .options(joinedload(Employee.assigned_shift), joinedload(Employee.skill_links).joinedload(EmployeeSkill.skill))
        .filter(Employee.id == emp.id)
        .first()
    )
    return _serialize_employee(emp, current_user)


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
def bulk_import_employees(
    items: list[EmployeeCreate],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGERS)),
):
    created = 0
    skipped = 0
    for payload in items:
        exists = db.query(Employee).filter(
            (Employee.employee_code == payload.employee_code) | (Employee.email == payload.email)
        ).first()
        if exists:
            skipped += 1
            continue
        emp = Employee(
            employee_code=payload.employee_code,
            full_name=payload.full_name,
            designation=payload.designation,
            email=payload.email,
            contact_number=payload.contact_number,
            joining_date=payload.joining_date,
            employment_status=payload.employment_status,
            assigned_shift_id=payload.assigned_shift_id,
            weekly_off_preferences=payload.weekly_off_preferences,
            max_working_hours=payload.max_working_hours,
            shift_eligibility=payload.shift_eligibility,
            leave_status=payload.leave_status,
            productivity_multiplier=payload.productivity_multiplier,
            ramp_up_pct=payload.ramp_up_pct,
            overtime_eligible=payload.overtime_eligible,
            on_call_eligible=payload.on_call_eligible,
            hourly_rate_usd=payload.hourly_rate_usd,
            max_concurrent_tasks=payload.max_concurrent_tasks,
        )
        db.add(emp)
        db.flush()
        if payload.skill_ids:
            valid_skills = db.query(Skill).filter(Skill.id.in_(payload.skill_ids)).all()
            for sk in valid_skills:
                db.add(EmployeeSkill(employee_id=emp.id, skill_id=sk.id, proficiency_level=4))
        created += 1

    record_audit_log(
        db,
        action="EMPLOYEES_BULK_IMPORTED",
        entity_type="Employee",
        user_id=current_user.id,
        username=current_user.username,
        details={"created": created, "skipped": skipped},
    )
    db.commit()
    return {"created": created, "skipped": skipped}


@router.put("/{employee_id}")
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGERS)),
):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    data = payload.model_dump(exclude_unset=True)
    skill_ids = data.pop("skill_ids", None)
    for k, v in data.items():
        setattr(emp, k, v)

    if skill_ids is not None:
        db.query(EmployeeSkill).filter(EmployeeSkill.employee_id == emp.id).delete()
        valid_skills = db.query(Skill).filter(Skill.id.in_(skill_ids)).all()
        for sk in valid_skills:
            db.add(EmployeeSkill(employee_id=emp.id, skill_id=sk.id, proficiency_level=4))

    record_audit_log(
        db,
        action="EMPLOYEE_UPDATED",
        entity_type="Employee",
        entity_id=emp.id,
        user_id=current_user.id,
        username=current_user.username,
        details={"employee_code": emp.employee_code, "fields": list(data.keys())},
    )
    db.commit()
    emp = (
        db.query(Employee)
        .options(joinedload(Employee.assigned_shift), joinedload(Employee.skill_links).joinedload(EmployeeSkill.skill))
        .filter(Employee.id == emp.id)
        .first()
    )
    return _serialize_employee(emp, current_user)


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
def bulk_import_employees(
    items: list[EmployeeCreate],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGERS)),
):
    created = 0
    skipped = 0
    for payload in items:
        exists = db.query(Employee).filter(
            (Employee.employee_code == payload.employee_code) | (Employee.email == payload.email)
        ).first()
        if exists:
            skipped += 1
            continue
        emp = Employee(
            employee_code=payload.employee_code,
            full_name=payload.full_name,
            designation=payload.designation,
            email=payload.email,
            contact_number=payload.contact_number,
            joining_date=payload.joining_date,
            employment_status=payload.employment_status,
            assigned_shift_id=payload.assigned_shift_id,
            weekly_off_preferences=payload.weekly_off_preferences,
            max_working_hours=payload.max_working_hours,
            shift_eligibility=payload.shift_eligibility,
            leave_status=payload.leave_status,
            productivity_multiplier=payload.productivity_multiplier,
            ramp_up_pct=payload.ramp_up_pct,
            overtime_eligible=payload.overtime_eligible,
            on_call_eligible=payload.on_call_eligible,
            hourly_rate_usd=payload.hourly_rate_usd,
            max_concurrent_tasks=payload.max_concurrent_tasks,
        )
        db.add(emp)
        db.flush()
        if payload.skill_ids:
            valid_skills = db.query(Skill).filter(Skill.id.in_(payload.skill_ids)).all()
            for sk in valid_skills:
                db.add(EmployeeSkill(employee_id=emp.id, skill_id=sk.id, proficiency_level=4))
        created += 1

    record_audit_log(
        db,
        action="EMPLOYEES_BULK_IMPORTED",
        entity_type="Employee",
        user_id=current_user.id,
        username=current_user.username,
        details={"created": created, "skipped": skipped},
    )
    db.commit()
    return {"created": created, "skipped": skipped}


@router.delete("/{employee_id}")
def delete_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Super Admin", "Workforce Manager", "Service Desk Manager"])),
):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    code = emp.employee_code
    db.delete(emp)
    record_audit_log(
        db,
        action="EMPLOYEE_DELETED",
        entity_type="Employee",
        entity_id=employee_id,
        user_id=current_user.id,
        username=current_user.username,
        details={"employee_code": code},
    )
    db.commit()
    return {"status": "deleted", "employee_code": code}


@router.get("/leaves/list")
def list_leaves(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    leaves = (
        db.query(LeaveRequest)
        .options(joinedload(LeaveRequest.employee))
        .order_by(LeaveRequest.start_date.desc())
        .all()
    )
    return [
        {
            "id": l.id,
            "employee_id": l.employee_id,
            "employee_code": l.employee.employee_code if l.employee else None,
            "employee_name": l.employee.full_name if l.employee else None,
            "start_date": l.start_date.isoformat(),
            "end_date": l.end_date.isoformat(),
            "leave_type": l.leave_type,
            "status": l.status,
            "reason": l.reason,
        }
        for l in leaves
    ]


@router.post("/leaves", status_code=status.HTTP_201_CREATED)
def create_leave(
    payload: LeaveRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="End date cannot be earlier than start date")
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    leave_status = payload.status if current_user.role in MANAGERS else "pending"
    leave = LeaveRequest(
        employee_id=payload.employee_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        leave_type=payload.leave_type,
        status=leave_status,
        reason=payload.reason,
        approved_by=current_user.id if leave_status == "approved" else None,
    )
    db.add(leave)
    if leave_status == "approved":
        emp.leave_status = "Scheduled Leave"
    record_audit_log(
        db,
        action="LEAVE_CREATED",
        entity_type="LeaveRequest",
        entity_id=leave.id,
        user_id=current_user.id,
        username=current_user.username,
        details={"employee_code": emp.employee_code, "start": payload.start_date.isoformat(), "end": payload.end_date.isoformat(), "status": leave_status},
    )
    db.commit()
    db.refresh(leave)
    return {
        "id": leave.id,
        "employee_id": leave.employee_id,
        "employee_code": emp.employee_code,
        "employee_name": emp.full_name,
        "start_date": leave.start_date.isoformat(),
        "end_date": leave.end_date.isoformat(),
        "leave_type": leave.leave_type,
        "status": leave.status,
        "reason": leave.reason,
    }


@router.put("/leaves/{leave_id}/status")
def update_leave_status(
    leave_id: int,
    status_value: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(MANAGERS)),
):
    if status_value not in ("approved", "rejected", "pending"):
        raise HTTPException(status_code=400, detail="Invalid leave status")
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="Leave request not found")
    leave.status = status_value
    leave.approved_by = current_user.id if status_value == "approved" else None
    db.commit()
    return {"id": leave.id, "status": leave.status}
