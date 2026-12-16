from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(40), nullable=False, default="Agent")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    employee_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    employee: Mapped["Employee | None"] = relationship("Employee", back_populates="user_account")


class Shift(Base):
    __tablename__ = "shifts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)
    duration_hours: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    min_required_agents: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    color_hex: Mapped[str] = mapped_column(String(16), nullable=False, default="#2563eb")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="cross")
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

    employee_links: Mapped[list["EmployeeSkill"]] = relationship(
        "EmployeeSkill", back_populates="skill", cascade="all, delete-orphan"
    )


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    designation: Mapped[str] = mapped_column(String(100), nullable=False, default="Service Desk Analyst")
    email: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    contact_number: Mapped[str] = mapped_column(String(32), nullable=False)
    joining_date: Mapped[date] = mapped_column(Date, nullable=False)
    employment_status: Mapped[str] = mapped_column(String(32), nullable=False, default="Active")
    assigned_shift_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True
    )
    weekly_off_preferences: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    max_working_hours: Mapped[float] = mapped_column(Float, nullable=False, default=40.0)
    shift_eligibility: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=lambda: ["M", "E", "N"])
    leave_status: Mapped[str] = mapped_column(String(32), nullable=False, default="Available")

    # Enterprise Workforce Resilience & Productivity fields
    productivity_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    ramp_up_pct: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    overtime_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    on_call_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    hourly_rate_usd: Mapped[float] = mapped_column(Float, nullable=False, default=24.0)
    max_concurrent_tasks: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    assigned_shift: Mapped["Shift | None"] = relationship("Shift")
    skill_links: Mapped[list["EmployeeSkill"]] = relationship(
        "EmployeeSkill", back_populates="employee", cascade="all, delete-orphan"
    )
    leave_requests: Mapped[list["LeaveRequest"]] = relationship(
        "LeaveRequest", back_populates="employee", cascade="all, delete-orphan"
    )
    user_account: Mapped["User | None"] = relationship("User", back_populates="employee", uselist=False)


class EmployeeSkill(Base):
    __tablename__ = "employee_skills"
    __table_args__ = (UniqueConstraint("employee_id", "skill_id", name="uq_employee_skill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    skill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False
    )
    proficiency_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    employee: Mapped["Employee"] = relationship("Employee", back_populates="skill_links")
    skill: Mapped["Skill"] = relationship("Skill", back_populates="employee_links")


class OperationalConfig(Base):
    __tablename__ = "operational_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    support_model: Mapped[str] = mapped_column(String(32), nullable=False, default="24x7")
    num_shifts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    shift_duration_hours: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    weekly_working_days: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    weekly_offs: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    weekly_working_hours: Mapped[float] = mapped_column(Float, nullable=False, default=40.0)
    agent_deployment: Mapped[str] = mapped_column(String(64), nullable=False, default="Shared / Cross-skilled")
    weekend_coverage_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    business_working_days: Mapped[str] = mapped_column(String(64), nullable=False, default="Monday-Friday")
    weekend_days: Mapped[str] = mapped_column(String(64), nullable=False, default="Saturday and Sunday")
    min_rest_hours: Mapped[float] = mapped_column(Float, nullable=False, default=11.0)
    max_consecutive_days: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    safety_buffer_agents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    required_agents_per_shift: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    # Enterprise Optimization & Multitasking Controls
    max_consecutive_nights: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    forbid_night_to_morning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    forbid_evening_to_morning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    max_weekly_overtime_hours: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    queue_switch_penalty_pct: Mapped[float] = mapped_column(Float, nullable=False, default=6.0)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    weight_shift_consistency: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    weight_weekend_fairness: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    weight_preferences: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    weight_skill_coverage: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    weight_night_fatigue: Mapped[int] = mapped_column(Integer, nullable=False, default=40)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WorkloadVolume(Base):
    __tablename__ = "workload_volumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    period_label: Mapped[str] = mapped_column(String(32), nullable=False, default="Current Month")
    channel: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    monthly_volume: Mapped[int] = mapped_column(Integer, nullable=False)
    weekend_workload_pct: Mapped[float] = mapped_column(Float, nullable=False, default=20.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AhtConfiguration(Base):
    __tablename__ = "aht_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    aht_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    target_sla_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    target_sla_pct: Mapped[float] = mapped_column(Float, nullable=False, default=80.0)
    max_occupancy_pct: Mapped[float] = mapped_column(Float, nullable=False, default=85.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ShrinkageConfiguration(Base):
    __tablename__ = "shrinkage_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, default="Standard 30% Shrinkage")
    total_shrinkage_pct: Mapped[float] = mapped_column(Float, nullable=False, default=30.0)
    planned_leave_pct: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    breaks_pct: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    training_meetings_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    unplanned_absence_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WorkforceCalculation(Base):
    __tablename__ = "workforce_calculations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    calculation_name: Mapped[str] = mapped_column(String(128), nullable=False)
    total_monthly_volume: Mapped[int] = mapped_column(Integer, nullable=False)
    total_workload_hours: Mapped[float] = mapped_column(Float, nullable=False)
    productive_capacity_per_agent: Mapped[float] = mapped_column(Float, nullable=False)
    workload_based_headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    coverage_based_headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    recommended_headcount: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_buffer_agents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RosterVersion(Base):
    __tablename__ = "roster_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    week_start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    week_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    solver_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPTIMAL")
    optimization_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    validation_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    assignments: Mapped[list["ShiftAssignment"]] = relationship(
        "ShiftAssignment", back_populates="roster_version", cascade="all, delete-orphan"
    )
    weekly_off_records: Mapped[list["WeeklyOff"]] = relationship(
        "WeeklyOff", back_populates="roster_version", cascade="all, delete-orphan"
    )
    approvals: Mapped[list["RosterApproval"]] = relationship(
        "RosterApproval", back_populates="roster_version", cascade="all, delete-orphan"
    )


class ShiftAssignment(Base):
    __tablename__ = "shift_assignments"
    __table_args__ = (
        UniqueConstraint("roster_version_id", "employee_id", "work_date", name="uq_roster_emp_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    roster_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("roster_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    shift_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("shifts.id", ondelete="SET NULL"), nullable=True
    )
    assignment_type: Mapped[str] = mapped_column(String(24), nullable=False, default="shift")
    is_manual_override: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    roster_version: Mapped["RosterVersion"] = relationship("RosterVersion", back_populates="assignments")
    employee: Mapped["Employee"] = relationship("Employee")
    shift: Mapped["Shift | None"] = relationship("Shift")


class WeeklyOff(Base):
    __tablename__ = "weekly_offs"
    __table_args__ = (
        UniqueConstraint("roster_version_id", "employee_id", "off_date", name="uq_weekly_off_emp_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    roster_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("roster_versions.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    off_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_weekend_off: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reason: Mapped[str] = mapped_column(String(128), nullable=False, default="Scheduled Weekly Off")

    roster_version: Mapped["RosterVersion"] = relationship("RosterVersion", back_populates="weekly_off_records")
    employee: Mapped["Employee"] = relationship("Employee")


class LeaveRequest(Base):
    __tablename__ = "leave_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    leave_type: Mapped[str] = mapped_column(String(48), nullable=False, default="Annual Leave")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="approved")
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    employee: Mapped["Employee"] = relationship("Employee", back_populates="leave_requests")


class RosterApproval(Base):
    __tablename__ = "roster_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    roster_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("roster_versions.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    comments: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    roster_version: Mapped["RosterVersion"] = relationship("RosterVersion", back_populates="approvals")


class ShiftSwap(Base):
    __tablename__ = "shift_swaps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    roster_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("roster_versions.id", ondelete="CASCADE"), nullable=False
    )
    requester_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    target_employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    swap_date: Mapped[date] = mapped_column(Date, nullable=False)
    requester_shift_code: Mapped[str] = mapped_column(String(16), nullable=False)
    target_shift_code: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="approved")
    validation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ForecastScenario(Base):
    __tablename__ = "forecast_scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    call_volume: Mapped[int] = mapped_column(Integer, nullable=False, default=2000)
    email_volume: Mapped[int] = mapped_column(Integer, nullable=False, default=4000)
    ticket_volume: Mapped[int] = mapped_column(Integer, nullable=False, default=4000)
    call_aht: Mapped[float] = mapped_column(Float, nullable=False, default=7.0)
    email_aht: Mapped[float] = mapped_column(Float, nullable=False, default=7.0)
    ticket_aht: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    monthly_growth_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    shrinkage_pct: Mapped[float] = mapped_column(Float, nullable=False, default=30.0)
    working_days_per_week: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    weekend_workload_pct: Mapped[float] = mapped_column(Float, nullable=False, default=20.0)
    horizon_months: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    results_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Enterprise Enhancements (Sections B, E, F, G, H) ---

class DemandIntervalProfile(Base):
    __tablename__ = "demand_interval_profiles"
    __table_args__ = (
        UniqueConstraint("interval_minutes", "interval_index", "day_type", name="uq_demand_interval"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)  # 30 or 60
    interval_index: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..23 or 0..47
    day_type: Mapped[str] = mapped_column(String(16), nullable=False, default="weekday")  # weekday | weekend
    call_weight: Mapped[float] = mapped_column(Float, nullable=False)
    email_weight: Mapped[float] = mapped_column(Float, nullable=False)
    ticket_weight: Mapped[float] = mapped_column(Float, nullable=False)


class PublicHoliday(Base):
    __tablename__ = "public_holidays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    holiday_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    demand_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=0.65)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SeasonalFactor(Base):
    __tablename__ = "seasonal_factors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    month_number: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)  # 1..12
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)


class HistoricalDemandRecord(Base):
    __tablename__ = "historical_demand_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    record_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    interval_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    actual_volume: Mapped[int] = mapped_column(Integer, nullable=False)
    forecast_volume: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    actual_aht_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=7.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ItsmTicket(Base):
    __tablename__ = "itsm_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticket_key: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="tickets")
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    priority: Mapped[str] = mapped_column(String(8), nullable=False, default="P3")  # P1..P4
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="Sev3")  # Sev1..Sev4
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="Open")
    is_major_incident: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reopen_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    response_sla_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    resolution_sla_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=240)
    actual_handling_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    elapsed_resolution_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    assigned_employee_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    assigned_employee: Mapped["Employee | None"] = relationship("Employee")


class MajorIncidentReassignment(Base):
    __tablename__ = "major_incident_reassignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticket_id: Mapped[int] = mapped_column(Integer, ForeignKey("itsm_tickets.id", ondelete="CASCADE"), nullable=False)
    employee_id: Mapped[int] = mapped_column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False)
    from_channel: Mapped[str] = mapped_column(String(32), nullable=False, default="emails/tickets")
    to_role: Mapped[str] = mapped_column(String(64), nullable=False, default="Major Incident Bridge")
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentPresenceSession(Base):
    __tablename__ = "agent_presence_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="Offline")
    active_channel: Mapped[str | None] = mapped_column(String(32), nullable=True)
    shift_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    logged_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    employee: Mapped["Employee"] = relationship("Employee")


class OvertimeRequest(Base):
    __tablename__ = "overtime_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    hours: Mapped[float] = mapped_column(Float, nullable=False, default=4.0)
    request_type: Mapped[str] = mapped_column(String(32), nullable=False, default="overtime")
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    approved_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    employee: Mapped["Employee"] = relationship("Employee")


class CrossTrainingRecord(Base):
    __tablename__ = "cross_training_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    target_skill_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False
    )
    progress_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="in_progress")
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    employee: Mapped["Employee"] = relationship("Employee")
    target_skill: Mapped["Skill"] = relationship("Skill")


class FinancialConfig(Base):
    __tablename__ = "financial_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, default="Standard Service Desk Rate Card")
    base_hourly_rate: Mapped[float] = mapped_column(Float, nullable=False, default=24.0)
    overtime_multiplier: Mapped[float] = mapped_column(Float, nullable=False, default=1.5)
    night_allowance_pct: Mapped[float] = mapped_column(Float, nullable=False, default=15.0)
    weekend_allowance_pct: Mapped[float] = mapped_column(Float, nullable=False, default=20.0)
    benefits_overhead_pct: Mapped[float] = mapped_column(Float, nullable=False, default=22.0)
    recruitment_cost_per_hire: Mapped[float] = mapped_column(Float, nullable=False, default=2500.0)
    training_cost_per_hire: Mapped[float] = mapped_column(Float, nullable=False, default=1800.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
