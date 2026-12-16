from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.wfm import (
    AhtConfiguration,
    OperationalConfig,
    Shift,
    ShrinkageConfiguration,
    Skill,
    User,
    WorkloadVolume,
)
from app.schemas.wfm import (
    AhtUpdateItem,
    OperationalConfigUpdate,
    ShiftOut,
    ShiftUpdate,
    ShrinkageUpdate,
    VolumeUpdateItem,
)
from app.services.audit import record_audit_log

router = APIRouter(prefix="/config", tags=["Business & Shift Configuration"])

ADMIN_MANAGERS = ["Super Admin", "Workforce Manager", "Service Desk Manager"]


@router.get("/all")
def get_all_config(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    op = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    shifts = db.query(Shift).order_by(Shift.sort_order).all()
    volumes = db.query(WorkloadVolume).order_by(WorkloadVolume.id).all()
    ahts = db.query(AhtConfiguration).order_by(AhtConfiguration.id).all()
    shrink = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()
    skills = db.query(Skill).order_by(Skill.id).all()
    return {
        "operational": {
            "id": op.id,
            "support_model": op.support_model,
            "num_shifts": op.num_shifts,
            "shift_duration_hours": op.shift_duration_hours,
            "weekly_working_days": op.weekly_working_days,
            "weekly_offs": op.weekly_offs,
            "weekly_working_hours": op.weekly_working_hours,
            "agent_deployment": op.agent_deployment,
            "weekend_coverage_required": op.weekend_coverage_required,
            "business_working_days": op.business_working_days,
            "weekend_days": op.weekend_days,
            "min_rest_hours": op.min_rest_hours,
            "max_consecutive_days": op.max_consecutive_days,
            "safety_buffer_agents": op.safety_buffer_agents,
            "required_agents_per_shift": op.required_agents_per_shift,
            "max_consecutive_nights": op.max_consecutive_nights,
            "forbid_night_to_morning": op.forbid_night_to_morning,
            "forbid_evening_to_morning": op.forbid_evening_to_morning,
            "max_weekly_overtime_hours": op.max_weekly_overtime_hours,
            "queue_switch_penalty_pct": op.queue_switch_penalty_pct,
            "interval_minutes": op.interval_minutes,
            "weight_shift_consistency": op.weight_shift_consistency,
            "weight_weekend_fairness": op.weight_weekend_fairness,
            "weight_preferences": op.weight_preferences,
            "weight_skill_coverage": op.weight_skill_coverage,
            "weight_night_fatigue": op.weight_night_fatigue,
        }
        if op
        else None,
        "shifts": [ShiftOut.model_validate(s) for s in shifts],
        "volumes": [
            {
                "id": v.id,
                "channel": v.channel,
                "display_name": v.display_name,
                "monthly_volume": v.monthly_volume,
                "weekend_workload_pct": v.weekend_workload_pct,
            }
            for v in volumes
        ],
        "ahts": [
            {
                "id": a.id,
                "channel": a.channel,
                "aht_minutes": a.aht_minutes,
                "target_sla_seconds": a.target_sla_seconds,
                "target_sla_pct": a.target_sla_pct,
                "max_occupancy_pct": a.max_occupancy_pct,
            }
            for a in ahts
        ],
        "shrinkage": {
            "id": shrink.id,
            "name": shrink.name,
            "total_shrinkage_pct": shrink.total_shrinkage_pct,
            "planned_leave_pct": shrink.planned_leave_pct,
            "breaks_pct": shrink.breaks_pct,
            "training_meetings_pct": shrink.training_meetings_pct,
            "unplanned_absence_pct": shrink.unplanned_absence_pct,
        }
        if shrink
        else None,
        "skills": [
            {"id": sk.id, "code": sk.code, "name": sk.name, "channel": sk.channel, "description": sk.description}
            for sk in skills
        ],
    }


@router.put("/operational")
def update_operational_config(
    payload: OperationalConfigUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_MANAGERS)),
):
    if payload.interval_minutes not in (30, 60):
        raise HTTPException(status_code=400, detail="interval_minutes must be 30 or 60")
    op = db.query(OperationalConfig).filter(OperationalConfig.is_active.is_(True)).first()
    if not op:
        op = OperationalConfig()
        db.add(op)
    for field, val in payload.model_dump().items():
        setattr(op, field, val)
    record_audit_log(
        db,
        action="OPERATIONAL_CONFIG_UPDATED",
        entity_type="OperationalConfig",
        entity_id=op.id,
        user_id=current_user.id,
        username=current_user.username,
        details=payload.model_dump(),
    )
    db.commit()
    db.refresh(op)
    return {"status": "updated", "operational": payload.model_dump()}


@router.put("/shifts/{shift_id}", response_model=ShiftOut)
def update_shift(
    shift_id: int,
    payload: ShiftUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_MANAGERS)),
):
    sh = db.query(Shift).filter(Shift.id == shift_id).first()
    if not sh:
        raise HTTPException(status_code=404, detail="Shift not found")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(sh, k, v)
    record_audit_log(
        db,
        action="SHIFT_UPDATED",
        entity_type="Shift",
        entity_id=sh.id,
        user_id=current_user.id,
        username=current_user.username,
        details=updates,
    )
    db.commit()
    db.refresh(sh)
    return sh


@router.put("/volumes")
def update_volumes(
    items: list[VolumeUpdateItem],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_MANAGERS)),
):
    for item in items:
        row = db.query(WorkloadVolume).filter(WorkloadVolume.channel == item.channel).first()
        if not row:
            raise HTTPException(status_code=404, detail=f"Channel '{item.channel}' not found")
        row.monthly_volume = item.monthly_volume
        row.weekend_workload_pct = item.weekend_workload_pct
    record_audit_log(
        db,
        action="WORKLOAD_VOLUMES_UPDATED",
        entity_type="WorkloadVolume",
        user_id=current_user.id,
        username=current_user.username,
        details={"items": [i.model_dump() for i in items]},
    )
    db.commit()
    return {"status": "updated"}


@router.put("/aht")
def update_ahts(
    items: list[AhtUpdateItem],
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_MANAGERS)),
):
    for item in items:
        row = db.query(AhtConfiguration).filter(AhtConfiguration.channel == item.channel).first()
        if not row:
            raise HTTPException(status_code=404, detail=f"AHT channel '{item.channel}' not found")
        row.aht_minutes = item.aht_minutes
        row.target_sla_seconds = item.target_sla_seconds
        row.target_sla_pct = item.target_sla_pct
        row.max_occupancy_pct = item.max_occupancy_pct
    record_audit_log(
        db,
        action="AHT_CONFIG_UPDATED",
        entity_type="AhtConfiguration",
        user_id=current_user.id,
        username=current_user.username,
        details={"items": [i.model_dump() for i in items]},
    )
    db.commit()
    return {"status": "updated"}


@router.put("/shrinkage")
def update_shrinkage(
    payload: ShrinkageUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_MANAGERS)),
):
    shrink = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()
    if not shrink:
        shrink = ShrinkageConfiguration()
        db.add(shrink)
    total = (
        payload.total_shrinkage_pct
        if payload.total_shrinkage_pct is not None
        else round(
            payload.planned_leave_pct
            + payload.breaks_pct
            + payload.training_meetings_pct
            + payload.unplanned_absence_pct,
            2,
        )
    )
    if total >= 100:
        raise HTTPException(status_code=400, detail="Total shrinkage must be less than 100%")
    shrink.name = payload.name
    shrink.planned_leave_pct = payload.planned_leave_pct
    shrink.breaks_pct = payload.breaks_pct
    shrink.training_meetings_pct = payload.training_meetings_pct
    shrink.unplanned_absence_pct = payload.unplanned_absence_pct
    shrink.total_shrinkage_pct = total
    record_audit_log(
        db,
        action="SHRINKAGE_UPDATED",
        entity_type="ShrinkageConfiguration",
        entity_id=shrink.id,
        user_id=current_user.id,
        username=current_user.username,
        details={"total_shrinkage_pct": total},
    )
    db.commit()
    return {"status": "updated", "total_shrinkage_pct": total}
