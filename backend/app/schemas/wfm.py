from datetime import date
from typing import Any

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=128)
    password: str = Field(min_length=6)
    role: str
    employee_id: int | None = None


class UserOut(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: str
    is_active: bool
    employee_id: int | None = None

    model_config = {"from_attributes": True}


class ShiftOut(BaseModel):
    id: int
    code: str
    name: str
    start_time: str
    end_time: str
    duration_hours: float
    min_required_agents: int
    color_hex: str
    sort_order: int
    is_active: bool

    model_config = {"from_attributes": True}


class ShiftUpdate(BaseModel):
    name: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    duration_hours: float | None = Field(default=None, gt=0, le=24)
    min_required_agents: int | None = Field(default=None, ge=0, le=100)
    color_hex: str | None = None
    is_active: bool | None = None


class OperationalConfigUpdate(BaseModel):
    support_model: str = "24x7"
    num_shifts: int = Field(default=3, ge=1, le=6)
    shift_duration_hours: float = Field(default=8.0, gt=0, le=24)
    weekly_working_days: int = Field(default=5, ge=1, le=7)
    weekly_offs: int = Field(default=2, ge=0, le=6)
    weekly_working_hours: float = Field(default=40.0, gt=0, le=80)
    agent_deployment: str = "Shared / Cross-skilled"
    weekend_coverage_required: bool = True
    business_working_days: str = "Monday-Friday"
    weekend_days: str = "Saturday and Sunday"
    min_rest_hours: float = Field(default=11.0, ge=0, le=24)
    max_consecutive_days: int = Field(default=6, ge=1, le=7)
    safety_buffer_agents: int = Field(default=0, ge=0, le=100)
    required_agents_per_shift: int = Field(default=2, ge=1, le=100)
    max_consecutive_nights: int = Field(default=3, ge=1, le=7)
    forbid_night_to_morning: bool = True
    forbid_evening_to_morning: bool = True
    max_weekly_overtime_hours: float = Field(default=8.0, ge=0, le=40)
    queue_switch_penalty_pct: float = Field(default=6.0, ge=0, le=50)
    interval_minutes: int = Field(default=60)
    weight_shift_consistency: int = Field(default=80, ge=0, le=1000)
    weight_weekend_fairness: int = Field(default=25, ge=0, le=1000)
    weight_preferences: int = Field(default=25, ge=0, le=1000)
    weight_skill_coverage: int = Field(default=500, ge=0, le=2000)
    weight_night_fatigue: int = Field(default=40, ge=0, le=1000)


class VolumeUpdateItem(BaseModel):
    channel: str
    monthly_volume: int = Field(ge=0)
    weekend_workload_pct: float = Field(default=20.0, ge=0, le=100)


class AhtUpdateItem(BaseModel):
    channel: str
    aht_minutes: float = Field(gt=0)
    target_sla_seconds: int = Field(default=20, ge=1)
    target_sla_pct: float = Field(default=80.0, ge=1, le=100)
    max_occupancy_pct: float = Field(default=85.0, ge=10, le=100)


class ShrinkageUpdate(BaseModel):
    name: str = "Configured Shrinkage"
    planned_leave_pct: float = Field(ge=0, lt=100)
    breaks_pct: float = Field(ge=0, lt=100)
    training_meetings_pct: float = Field(ge=0, lt=100)
    unplanned_absence_pct: float = Field(ge=0, lt=100)
    total_shrinkage_pct: float | None = Field(default=None, ge=0, lt=100)


class EmployeeCreate(BaseModel):
    employee_code: str = Field(min_length=2, max_length=32)
    full_name: str = Field(min_length=2, max_length=128)
    designation: str = "Service Desk Analyst"
    email: EmailStr
    contact_number: str
    joining_date: date
    employment_status: str = "Active"
    assigned_shift_id: int | None = None
    weekly_off_preferences: list[int] = Field(default_factory=list)
    max_working_hours: float = Field(default=40.0, gt=0, le=80)
    shift_eligibility: list[str] = Field(default_factory=lambda: ["M", "E", "N"])
    leave_status: str = "Available"
    skill_ids: list[int] = Field(default_factory=list)
    productivity_multiplier: float = Field(default=1.0, gt=0.1, le=3.0)
    ramp_up_pct: float = Field(default=100.0, ge=10, le=100)
    overtime_eligible: bool = True
    on_call_eligible: bool = False
    hourly_rate_usd: float = Field(default=24.0, gt=0)
    max_concurrent_tasks: int = Field(default=2, ge=1, le=10)


class EmployeeUpdate(BaseModel):
    full_name: str | None = None
    designation: str | None = None
    email: EmailStr | None = None
    contact_number: str | None = None
    joining_date: date | None = None
    employment_status: str | None = None
    assigned_shift_id: int | None = None
    weekly_off_preferences: list[int] | None = None
    max_working_hours: float | None = Field(default=None, gt=0, le=80)
    shift_eligibility: list[str] | None = None
    leave_status: str | None = None
    skill_ids: list[int] | None = None
    productivity_multiplier: float | None = Field(default=None, gt=0.1, le=3.0)
    ramp_up_pct: float | None = Field(default=None, ge=10, le=100)
    overtime_eligible: bool | None = None
    on_call_eligible: bool | None = None
    hourly_rate_usd: float | None = Field(default=None, gt=0)
    max_concurrent_tasks: int | None = Field(default=None, ge=1, le=10)


class LeaveRequestCreate(BaseModel):
    employee_id: int
    start_date: date
    end_date: date
    leave_type: str = "Annual Leave"
    status: str = "approved"
    reason: str | None = None


class CalculatorSimulateRequest(BaseModel):
    call_volume: int = Field(default=2000, ge=0)
    email_volume: int = Field(default=4000, ge=0)
    ticket_volume: int = Field(default=4000, ge=0)
    call_aht: float = Field(default=7.0, gt=0)
    email_aht: float = Field(default=7.0, gt=0)
    ticket_aht: float = Field(default=10.0, gt=0)
    weekly_working_hours: float = Field(default=40.0, gt=0)
    weekly_working_days: int = Field(default=5, ge=1, le=7)
    num_shifts: int = Field(default=3, ge=1, le=6)
    shrinkage_pct: float = Field(default=30.0, ge=0, lt=100)
    required_agents_per_shift: int = Field(default=2, ge=1)
    safety_buffer_agents: int = Field(default=0, ge=0)


class ErlangRequest(BaseModel):
    monthly_calls: int = Field(default=2000, ge=0)
    monthly_emails: int = Field(default=4000, ge=0)
    monthly_tickets: int = Field(default=4000, ge=0)
    call_aht_minutes: float = Field(default=7.0, gt=0)
    email_aht_minutes: float = Field(default=7.0, gt=0)
    ticket_aht_minutes: float = Field(default=10.0, gt=0)
    target_sl_pct: float = Field(default=80.0, ge=1, le=100)
    target_asa_seconds: float = Field(default=20.0, ge=1)
    max_occupancy_pct: float = Field(default=85.0, ge=10, le=100)
    max_abandonment_pct: float = Field(default=5.0, ge=0.1, le=50)
    shrinkage_pct: float = Field(default=30.0, ge=0, lt=100)
    peak_day_multiplier: float = Field(default=1.25, ge=0.5, le=3.0)
    scheduled_agents_by_shift: dict[str, int] | None = None
    hourly_weights: list[float] | None = None


class RosterGenerateRequest(BaseModel):
    week_start_date: date
    weeks_count: int = Field(default=1, ge=1, le=5)
    title_prefix: str | None = None


class AssignmentUpdateRequest(BaseModel):
    employee_id: int
    work_date: date
    assignment_type: str
    shift_code: str | None = None
    notes: str | None = None
    force_save: bool = False


class ShiftSwapRequest(BaseModel):
    requester_id: int
    target_employee_id: int
    swap_date: date


class RosterDuplicateRequest(BaseModel):
    target_week_start: date


class ForecastScenarioCreate(BaseModel):
    name: str
    description: str | None = None
    call_volume: int = Field(default=2000, ge=0)
    email_volume: int = Field(default=4000, ge=0)
    ticket_volume: int = Field(default=4000, ge=0)
    call_aht: float = Field(default=7.0, gt=0)
    email_aht: float = Field(default=7.0, gt=0)
    ticket_aht: float = Field(default=10.0, gt=0)
    monthly_growth_pct: float = Field(default=5.0, ge=-50, le=200)
    shrinkage_pct: float = Field(default=30.0, ge=0, lt=100)
    working_days_per_week: int = Field(default=5, ge=1, le=7)
    weekend_workload_pct: float = Field(default=20.0, ge=0, le=100)
    horizon_months: int = Field(default=6, ge=1, le=24)


# --- Enterprise Schemas ---

class PublicHolidayCreate(BaseModel):
    holiday_date: date
    name: str
    demand_multiplier: float = Field(default=0.65, gt=0, le=3.0)


class HistoricalDemandItem(BaseModel):
    record_date: date
    interval_index: int = Field(default=0, ge=0, le=47)
    channel: str
    actual_volume: int = Field(ge=0)
    forecast_volume: int = Field(default=0, ge=0)
    actual_aht_minutes: float = Field(default=7.0, gt=0)


class ItsmTicketCreate(BaseModel):
    ticket_key: str
    channel: str = "tickets"
    subject: str
    priority: str = "P3"
    severity: str = "Sev3"
    is_major_incident: bool = False
    response_sla_minutes: int = Field(default=30, ge=1)
    resolution_sla_minutes: int = Field(default=240, ge=1)
    actual_handling_minutes: float = Field(default=10.0, ge=0)
    elapsed_resolution_minutes: float = Field(default=0.0, ge=0)
    assigned_employee_id: int | None = None


class ItsmTicketUpdate(BaseModel):
    status: str | None = None
    priority: str | None = None
    severity: str | None = None
    is_major_incident: bool | None = None
    actual_handling_minutes: float | None = None
    elapsed_resolution_minutes: float | None = None
    assigned_employee_id: int | None = None
    reopen: bool = False


class MajorIncidentReassignRequest(BaseModel):
    ticket_id: int
    employee_id: int
    from_channel: str = "emails/tickets"
    to_role: str = "Major Incident Bridge"
    notes: str | None = None


class PresenceUpdateRequest(BaseModel):
    employee_id: int
    state: str
    active_channel: str | None = None
    shift_code: str | None = None
    notes: str | None = None


class OvertimeCreateRequest(BaseModel):
    employee_id: int
    work_date: date
    hours: float = Field(gt=0, le=16)
    request_type: str = "overtime"
    reason: str | None = None


class CrossTrainingCreateRequest(BaseModel):
    employee_id: int
    target_skill_id: int
    progress_pct: float = Field(default=0.0, ge=0, le=100)
    status: str = "in_progress"
    target_date: date | None = None


class FinancialConfigUpdate(BaseModel):
    name: str = "Standard Service Desk Rate Card"
    base_hourly_rate: float = Field(gt=0)
    overtime_multiplier: float = Field(ge=1.0, le=3.0)
    night_allowance_pct: float = Field(ge=0, le=100)
    weekend_allowance_pct: float = Field(ge=0, le=100)
    benefits_overhead_pct: float = Field(ge=0, le=100)
    recruitment_cost_per_hire: float = Field(ge=0)
    training_cost_per_hire: float = Field(ge=0)


class WhatIfRequest(BaseModel):
    scenario_name: str = "Executive What-If Simulation"
    volume_increase_pct: float = Field(default=0.0, ge=-80, le=500)
    aht_increase_pct: float = Field(default=0.0, ge=-50, le=300)
    shrinkage_delta_pp: float = Field(default=0.0, ge=-25, le=50)
    attrition_agents: int = Field(default=0, ge=0, le=100)
    absenteeism_spike_pp: float = Field(default=0.0, ge=0, le=50)
    new_client_calls: int = Field(default=0, ge=0)
    new_client_emails: int = Field(default=0, ge=0)
    new_client_tickets: int = Field(default=0, ge=0)
    extra_agents_per_shift: int = Field(default=0, ge=0, le=20)
    target_sl_pct: float = Field(default=80.0, ge=10, le=100)
    target_asa_seconds: float = Field(default=20.0, ge=1, le=300)
