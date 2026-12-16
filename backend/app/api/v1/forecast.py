from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.wfm import Employee, ForecastScenario, OperationalConfig, Shift, User
from app.schemas.wfm import ForecastScenarioCreate
from app.services.audit import record_audit_log
from app.services.forecasting import run_forecast_projection

router = APIRouter(prefix="/forecast", tags=["Workload Forecasting & Scenarios"])


@router.get("/scenarios")
def list_scenarios(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    scenarios = db.query(ForecastScenario).order_by(ForecastScenario.id).all()
    active_count = db.query(Employee).filter(Employee.employment_status.in_(["Active", "Probation"])).count()
    op = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    num_shifts = db.query(Shift).filter(Shift.is_active.is_(True)).count() or 3

    out = []
    for sc in scenarios:
        res = run_forecast_projection(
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
            current_headcount=active_count,
            weekly_working_hours=op.weekly_working_hours if op else 40.0,
            num_shifts=num_shifts,
            required_agents_per_shift=op.required_agents_per_shift if op else 2,
        )
        out.append(
            {
                "id": sc.id,
                "name": sc.name,
                "description": sc.description,
                "call_volume": sc.call_volume,
                "email_volume": sc.email_volume,
                "ticket_volume": sc.ticket_volume,
                "call_aht": sc.call_aht,
                "email_aht": sc.email_aht,
                "ticket_aht": sc.ticket_aht,
                "monthly_growth_pct": sc.monthly_growth_pct,
                "shrinkage_pct": sc.shrinkage_pct,
                "working_days_per_week": sc.working_days_per_week,
                "weekend_workload_pct": sc.weekend_workload_pct,
                "horizon_months": sc.horizon_months,
                "results": res,
            }
        )
    return out


@router.post("/simulate")
def simulate_forecast(
    payload: ForecastScenarioCreate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    active_count = db.query(Employee).filter(Employee.employment_status.in_(["Active", "Probation"])).count()
    op = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    num_shifts = db.query(Shift).filter(Shift.is_active.is_(True)).count() or 3
    return run_forecast_projection(
        **payload.model_dump(exclude={"description"}),
        current_headcount=active_count,
        weekly_working_hours=op.weekly_working_hours if op else 40.0,
        num_shifts=num_shifts,
        required_agents_per_shift=op.required_agents_per_shift if op else 2,
    )


@router.post("/scenarios", status_code=status.HTTP_201_CREATED)
def create_scenario(
    payload: ForecastScenarioCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Super Admin", "Workforce Manager", "Service Desk Manager"])),
):
    if db.query(ForecastScenario).filter(ForecastScenario.name == payload.name).first():
        raise HTTPException(status_code=400, detail="Scenario with this name already exists")
    active_count = db.query(Employee).filter(Employee.employment_status.in_(["Active", "Probation"])).count()
    res = run_forecast_projection(
        **payload.model_dump(exclude={"description"}),
        current_headcount=active_count,
    )
    sc = ForecastScenario(**payload.model_dump(), results_json=res)
    db.add(sc)
    record_audit_log(
        db,
        action="FORECAST_SCENARIO_CREATED",
        entity_type="ForecastScenario",
        user_id=current_user.id,
        username=current_user.username,
        details={"name": payload.name},
    )
    db.commit()
    db.refresh(sc)
    return {"id": sc.id, "name": sc.name, "results": res}


@router.delete("/scenarios/{scenario_id}")
def delete_scenario(
    scenario_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(["Super Admin", "Workforce Manager", "Service Desk Manager"])),
):
    sc = db.query(ForecastScenario).filter(ForecastScenario.id == scenario_id).first()
    if not sc:
        raise HTTPException(status_code=404, detail="Scenario not found")
    db.delete(sc)
    db.commit()
    return {"status": "deleted"}
