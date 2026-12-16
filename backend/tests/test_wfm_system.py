from datetime import date, timedelta
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services.calculator import ChannelInput, compute_workforce_metrics
from app.services.erlang import erlang_c_metrics, simulate_hourly_operations, solve_required_voice_agents
from app.services.reports import REPORT_CATALOG
from app.services.roster_engine import generate_optimal_roster
from app.services.roster_validator import compute_rest_hours, validate_roster_schedule
from app.services.seed import seed_database


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_wfm.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    seed_database(db)
    db.close()

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _auth_headers(client: TestClient, username: str = "admin", password: str = "Admin@123") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_initial_acceptance_workforce_calculations():
    channels = [
        ChannelInput("calls", "Incoming Calls", 2000, 7.0),
        ChannelInput("emails", "Emails", 4000, 7.0),
        ChannelInput("tickets", "Tickets", 4000, 10.0),
    ]
    res = compute_workforce_metrics(
        channels,
        weekly_working_hours=40.0,
        weekly_working_days=5,
        num_shifts=3,
        shrinkage_pct=30.0,
        required_agents_per_shift=2,
        safety_buffer_agents=0,
        active_employees_count=12,
    )

    by_ch = {c["channel"]: c for c in res["channels"]}
    assert by_ch["calls"]["workload_hours"] == 233.33
    assert by_ch["emails"]["workload_hours"] == 466.67
    assert by_ch["tickets"]["workload_hours"] == 666.67
    assert res["total_workload_hours"] == 1366.67
    assert res["productive_capacity_per_agent"] == 121.33
    assert res["workload_based_headcount"] == 12
    assert res["coverage_based_headcount"] == 12
    assert res["recommended_headcount"] == 12
    assert res["concurrent_validation"]["avg_gross_agents_per_shift"] == 2.86
    assert res["concurrent_validation"]["avg_effective_agents_per_shift"] == 2.0

    # Section A: Four pillars & Hours Waterfall integrity (no double counting)
    assert set(res["four_pillars"].keys()) == {
        "workload_headcount",
        "minimum_coverage_headcount",
        "interval_staffing_headcount",
        "actual_rostered_headcount",
    }
    wf = res["hours_waterfall"]
    assert wf["paid_hours"] == 2080.0
    assert wf["scheduled_hours"] == 2080.0
    assert wf["available_hours"] < wf["paid_hours"]
    assert wf["productive_hours"] == round(2080.0 * 0.70, 2)
    assert wf["handling_hours"] == 1366.67
    assert 0 < wf["occupancy_pct"] <= 100
    assert 0 < wf["utilization_pct"] <= 100


def test_dynamic_aht_and_shrinkage_impact():
    channels = [
        ChannelInput("calls", "Incoming Calls", 2000, 10.0),
        ChannelInput("emails", "Emails", 4000, 10.0),
        ChannelInput("tickets", "Tickets", 4000, 12.0),
    ]
    res = compute_workforce_metrics(
        channels,
        weekly_working_hours=40.0,
        weekly_working_days=5,
        num_shifts=3,
        shrinkage_pct=35.0,
        required_agents_per_shift=3,
        safety_buffer_agents=2,
        active_employees_count=12,
    )
    assert res["productive_capacity_per_agent"] == 112.67
    assert res["coverage_based_headcount"] == 20
    assert res["recommended_headcount"] == 22


def test_ortools_roster_optimization_and_10_point_validation():
    employees = [
        {
            "id": i,
            "employee_code": f"M{i:03d}",
            "full_name": f"Agent {i}",
            "assigned_shift_id": ((i - 1) // 4) + 1,
            "weekly_off_preferences": [(i - 1) % 7, i % 7],
            "shift_eligibility": ["M", "E", "N"],
            "max_working_hours": 40.0,
            "skills": ["Voice / Call Support", "Email Support", "Ticket Management"],
        }
        for i in range(1, 13)
    ]
    shifts = [
        {"id": 1, "code": "M", "name": "Morning", "start_time": "06:00", "end_time": "14:00", "duration_hours": 8.0, "min_required_agents": 2},
        {"id": 2, "code": "E", "name": "Evening", "start_time": "14:00", "end_time": "22:00", "duration_hours": 8.0, "min_required_agents": 2},
        {"id": 3, "code": "N", "name": "Night", "start_time": "22:00", "end_time": "06:00", "duration_hours": 8.0, "min_required_agents": 2},
    ]
    wk_start = date(2026, 12, 14)
    leave_date = date(2026, 12, 16)

    res = generate_optimal_roster(
        employees=employees,
        shifts=shifts,
        week_start=wk_start,
        leave_dates_by_emp={1: {leave_date}},
        weekly_working_days=5,
        min_rest_hours=11.0,
        max_consecutive_days=6,
        max_consecutive_nights=3,
    )
    assert res["feasible"] is True
    val = res["validation"]
    assert val["is_valid"] is True
    assert val["can_publish"] is True
    assert val["validation_score"] >= 80
    assert len(val["checklist"]) == 10
    assert val["coverage_percentage"] == 100.0

    # Verify night fatigue cap (no employee has >3 consecutive nights)
    by_emp = {}
    for a in res["assignments"]:
        by_emp.setdefault(a["employee_id"], []).append(a)
    for eid, alist in by_emp.items():
        alist.sort(key=lambda x: x["work_date"])
        consec_n = 0
        for a in alist:
            consec_n = consec_n + 1 if a["shift_code"] == "N" else 0
            assert consec_n <= 3


def test_infeasible_roster_reports_exact_conflict():
    employees = [
        {
            "id": i,
            "employee_code": f"M{i:03d}",
            "full_name": f"Agent {i}",
            "shift_eligibility": ["M", "E", "N"],
            "skills": ["Voice / Call Support", "Email Support", "Ticket Management"],
        }
        for i in range(1, 13)
    ]
    shifts = [
        {"id": 1, "code": "M", "name": "Morning", "start_time": "06:00", "end_time": "14:00", "min_required_agents": 3},
        {"id": 2, "code": "E", "name": "Evening", "start_time": "14:00", "end_time": "22:00", "min_required_agents": 3},
        {"id": 3, "code": "N", "name": "Night", "start_time": "22:00", "end_time": "06:00", "min_required_agents": 3},
    ]
    res = generate_optimal_roster(
        employees=employees,
        shifts=shifts,
        week_start=date(2026, 12, 14),
        leave_dates_by_emp={},
    )
    assert res["feasible"] is False
    assert len(res["conflicts"]) >= 1
    assert "60" in res["conflicts"][0] and "63" in res["conflicts"][0]


def test_rest_period_night_fatigue_overlap_and_leave_validation():
    assert compute_rest_hours("22:00", "06:00", "06:00") == 0.0
    assert compute_rest_hours("22:00", "06:00", "14:00") == 8.0
    assert compute_rest_hours("14:00", "22:00", "06:00") == 8.0
    assert compute_rest_hours("06:00", "14:00", "06:00") == 16.0

    wk_dates = [date(2026, 12, 14) + timedelta(days=i) for i in range(7)]
    employees = [
        {
            "id": 1,
            "employee_code": "M001",
            "full_name": "Agent 1",
            "shift_eligibility": ["M", "E", "N"],
            "max_working_hours": 40.0,
            "overtime_eligible": False,
            "skills": ["Voice / Call Support"],
        }
    ]
    shifts = [
        {"id": 1, "code": "M", "name": "Morning", "start_time": "06:00", "end_time": "14:00", "duration_hours": 8.0, "min_required_agents": 1},
        {"id": 3, "code": "N", "name": "Night", "start_time": "22:00", "end_time": "06:00", "duration_hours": 8.0, "min_required_agents": 0},
    ]
    assignments = [
        {"employee_id": 1, "work_date": wk_dates[0], "assignment_type": "shift", "shift_code": "N"},
        {"employee_id": 1, "work_date": wk_dates[1], "assignment_type": "shift", "shift_code": "N"},
        {"employee_id": 1, "work_date": wk_dates[2], "assignment_type": "shift", "shift_code": "N"},
        {"employee_id": 1, "work_date": wk_dates[3], "assignment_type": "shift", "shift_code": "N"},  # 4th consecutive night
        {"employee_id": 1, "work_date": wk_dates[4], "assignment_type": "shift", "shift_code": "M"},  # N->M violation
        {"employee_id": 1, "work_date": wk_dates[4], "assignment_type": "shift", "shift_code": "N"},  # overlap
        {"employee_id": 1, "work_date": wk_dates[5], "assignment_type": "off", "shift_code": None},
        {"employee_id": 1, "work_date": wk_dates[6], "assignment_type": "off", "shift_code": None},
    ]
    val = validate_roster_schedule(
        employees=employees,
        shifts=shifts,
        assignments=assignments,
        week_dates=wk_dates,
        leave_dates_by_emp={1: {wk_dates[2]}},
        approved_overtime_hours_by_emp={1: 4.0},
        min_rest_hours=11.0,
        max_consecutive_nights=3,
    )
    v_types = {v["type"] for v in val["hard_violations"]}
    assert "OVERLAPPING_ASSIGNMENT" in v_types
    assert "REST_PERIOD_VIOLATION" in v_types
    assert "CONSECUTIVE_NIGHT_FATIGUE" in v_types
    assert "LEAVE_CONFLICT" in v_types
    assert "OVERTIME_LIMIT" in v_types
    assert val["can_publish"] is False
    assert val["validation_score"] < 50


def test_erlang_c_and_hourly_simulation():
    m = erlang_c_metrics(calls_per_hour=30, aht_seconds=420, agents=5, target_asa_seconds=20)
    assert 0 < m["service_level_pct"] <= 100
    solved = solve_required_voice_agents(calls_per_hour=30, aht_seconds=420, target_sl_pct=80.0, target_asa_seconds=20.0)
    assert solved["required_agents"] >= 4
    sim = simulate_hourly_operations()
    assert len(sim["hourly_profile"]) == 24
    assert len(sim["ageing_buckets"]) == 4


def test_api_workflow_and_exports(client: TestClient):
    headers = _auth_headers(client, "admin", "Admin@123")

    # Verify zero mock employees, tickets, or rosters exist on fresh seed
    assert len(client.get("/api/v1/employees", headers=headers).json()) == 0
    assert len(client.get("/api/v1/rosters", headers=headers).json()) == 0
    assert len(client.get("/api/v1/enterprise/itsm/tickets", headers=headers).json()["tickets"]) == 0

    # Onboard 12 real test employees via bulk endpoint & create an Agent user for RBAC check
    bulk_items = [
        {
            "employee_code": f"EMP{i:03d}",
            "full_name": f"Test Staff {i}",
            "designation": "Service Desk Analyst",
            "email": f"staff{i}@company.com",
            "contact_number": f"+1-555-02{i:02d}",
            "joining_date": "2026-01-01",
            "assigned_shift_id": ((i - 1) // 4) + 1,
            "skill_ids": [1, 2, 3],
        }
        for i in range(1, 13)
    ]
    assert client.post("/api/v1/employees/bulk", json=bulk_items, headers=headers).status_code == 201
    assert client.post(
        "/api/v1/auth/users",
        json={"username": "agent1", "email": "staff1@company.com", "full_name": "Test Staff 1", "password": "Agent@123", "role": "Agent", "employee_id": 1},
        headers=headers,
    ).status_code == 201

    calc_resp = client.get("/api/v1/calculator/live", headers=headers)
    assert calc_resp.status_code == 200
    calc = calc_resp.json()
    assert calc["total_workload_hours"] == 1366.67
    assert calc["workload_based_headcount"] == 12
    assert "four_pillars" in calc
    assert "hours_waterfall" in calc

    plan_resp = client.post(
        "/api/v1/calculator/calculate-plan",
        json={"call_volume": 2000, "email_volume": 4000, "ticket_volume": 4000, "call_aht": 7, "email_aht": 7, "ticket_aht": 10},
        headers=headers,
    )
    assert plan_resp.status_code == 200
    plan_json = plan_resp.json()
    assert len(plan_json["shift_needs"]) == 3
    assert len(plan_json["channel_needs"]) == 3
    assert len(plan_json["assigned_staff"]) == 12

    dash_resp = client.get("/api/v1/dashboard/summary", headers=headers)
    assert dash_resp.status_code == 200
    assert dash_resp.json()["kpis"]["total_employees"] == 12

    gen_resp = client.post("/api/v1/rosters/generate", json={"week_start_date": "2026-12-21", "weeks_count": 2}, headers=headers)
    assert gen_resp.status_code == 200, gen_resp.text
    roster_id = gen_resp.json()["roster"]["id"]

    assert client.post(f"/api/v1/rosters/{roster_id}/approve", headers=headers).status_code == 200
    lock_resp = client.post(f"/api/v1/rosters/{roster_id}/lock?locked=true", headers=headers)
    assert lock_resp.status_code == 200 and lock_resp.json()["is_locked"] is True

    edit_locked = client.put(f"/api/v1/rosters/{roster_id}/assignment", json={"employee_id": 1, "work_date": "2026-12-21", "assignment_type": "off"}, headers=headers)
    assert edit_locked.status_code == 400

    agent_headers = _auth_headers(client, "agent1", "Agent@123")
    assert client.post("/api/v1/rosters/generate", json={"week_start_date": "2027-01-04", "weeks_count": 1}, headers=agent_headers).status_code == 403

    for item in REPORT_CATALOG:
        key = item["key"]
        xlsx = client.get(f"/api/v1/reports/{key}/download?format=excel", headers=headers)
        assert xlsx.status_code == 200
        wb = openpyxl.load_workbook(BytesIO(xlsx.content))
        assert "Report" in wb.sheetnames
        pdf = client.get(f"/api/v1/reports/{key}/download?format=pdf", headers=headers)
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_enterprise_demand_itsm_command_centre_financial_resilience_and_privacy(client: TestClient):
    admin_h = _auth_headers(client, "admin", "Admin@123")

    # Seed explicit test employees + Agent user + Holiday (zero mock data preloaded)
    bulk_items = [
        {
            "employee_code": f"EMP{i:03d}",
            "full_name": f"Test Staff {i}",
            "designation": "Service Desk Analyst",
            "email": f"staff{i}@company.com",
            "contact_number": f"+1-555-02{i:02d}",
            "joining_date": "2026-01-01",
            "assigned_shift_id": ((i - 1) // 4) + 1,
            "skill_ids": [1, 2, 3],
        }
        for i in range(1, 13)
    ]
    assert client.post("/api/v1/employees/bulk", json=bulk_items, headers=admin_h).status_code == 201
    assert client.post(
        "/api/v1/auth/users",
        json={"username": "agent1", "email": "staff1@company.com", "full_name": "Test Staff 1", "password": "Agent@123", "role": "Agent", "employee_id": 1},
        headers=admin_h,
    ).status_code == 201
    agent_h = _auth_headers(client, "agent1", "Agent@123")

    assert client.post(
        "/api/v1/enterprise/demand/holidays",
        json={"holiday_date": "2026-12-25", "name": "Christmas Day", "demand_multiplier": 0.5},
        headers=admin_h,
    ).status_code == 201

    # 1. Section B: 30-min intervals, holiday & historical comparison
    d30 = client.get("/api/v1/enterprise/demand/intervals?interval_minutes=30&target_date=2026-12-25", headers=admin_h)
    assert d30.status_code == 200
    d30_json = d30.json()
    assert len(d30_json["intervals"]) == 48
    assert d30_json["holiday_name"] == "Christmas Day"

    imp = client.post(
        "/api/v1/enterprise/demand/historical-import",
        json=[{"record_date": "2026-12-10", "interval_index": 9, "channel": "calls", "actual_volume": 15, "forecast_volume": 12, "actual_aht_minutes": 7.5}],
        headers=admin_h,
    )
    assert imp.status_code == 201
    fva = client.get("/api/v1/enterprise/demand/forecast-vs-actual?channel=calls", headers=admin_h)
    assert fva.status_code == 200 and fva.json()["count"] >= 1

    # 2. Section F: Command Centre (live DB only, no simulated data) + presence check-in
    cc_before = client.get("/api/v1/enterprise/command-centre", headers=admin_h).json()
    assert cc_before["simulated_data_used"] is False
    assert cc_before["data_source"] == "live_database"
    assert cc_before["metrics"]["logged_in_agents"] == 0

    pres = client.put(
        "/api/v1/enterprise/command-centre/presence",
        json={"employee_id": 1, "state": "Available", "active_channel": "calls", "shift_code": "M"},
        headers=agent_h,
    )
    assert pres.status_code == 200
    cc_after = client.get("/api/v1/enterprise/command-centre", headers=admin_h).json()
    assert cc_after["metrics"]["logged_in_agents"] == 1
    assert cc_after["metrics"]["available_agents"] == 1

    # 3. Section E: ITSM ticket lifecycle & major incident reassignment
    t_resp = client.post(
        "/api/v1/enterprise/itsm/tickets",
        json={
            "ticket_key": "INC-9999",
            "channel": "tickets",
            "subject": "DB Primary Failover",
            "priority": "P1",
            "severity": "Sev1",
            "is_major_incident": True,
            "actual_handling_minutes": 45.0,
            "elapsed_resolution_minutes": 110.0,
        },
        headers=admin_h,
    )
    assert t_resp.status_code == 201
    tid = t_resp.json()["id"]
    re_resp = client.post(
        "/api/v1/enterprise/itsm/major-incident-reassign",
        json={"ticket_id": tid, "employee_id": 2, "from_channel": "emails", "to_role": "Major Incident Bridge"},
        headers=admin_h,
    )
    assert re_resp.status_code == 200

    # 4. Section G: Resilience - absence replacement & overtime limit enforcement
    repl = client.get("/api/v1/enterprise/resilience/replacements?target_date=2026-12-16&shift_code=N", headers=admin_h)
    assert repl.status_code == 200
    ot_bad = client.post(
        "/api/v1/enterprise/resilience/overtime",
        json={"employee_id": 1, "work_date": "2026-12-16", "hours": 14.0, "request_type": "overtime"},
        headers=admin_h,
    )
    assert ot_bad.status_code == 400

    ot_ok = client.post(
        "/api/v1/enterprise/resilience/overtime",
        json={"employee_id": 1, "work_date": "2026-12-16", "hours": 4.0, "request_type": "overtime", "reason": "P1 bridge"},
        headers=admin_h,
    )
    assert ot_ok.status_code == 201

    # 5. Section H & J: Financial Summary & 8-Lever What-If Simulation
    fin = client.get("/api/v1/enterprise/financial/summary", headers=admin_h)
    assert fin.status_code == 200
    assert fin.json()["current"]["total_monthly_cost"] > 0
    assert len(fin.json()["scenario_comparisons"]) >= 2

    whatif = client.post(
        "/api/v1/enterprise/what-if",
        json={
            "scenario_name": "Attrition + Client Onboarding",
            "volume_increase_pct": 15.0,
            "aht_increase_pct": 10.0,
            "shrinkage_delta_pp": 5.0,
            "attrition_agents": 2,
            "new_client_calls": 500,
            "new_client_tickets": 1000,
        },
        headers=admin_h,
    )
    assert whatif.status_code == 200
    wi_json = whatif.json()
    assert wi_json["deltas"]["headcount_delta"] > 0
    assert wi_json["deltas"]["monthly_cost_delta"] > 0

    # 6. Section I: Employee PII privacy controls (Agent cannot view other agents' phone/rate)
    emps_as_agent = client.get("/api/v1/employees", headers=agent_h).json()
    m001 = next(e for e in emps_as_agent if e["employee_code"] == "EMP001")
    m002 = next(e for e in emps_as_agent if e["employee_code"] == "EMP002")
    assert m001["pii_masked"] is False
    assert m002["pii_masked"] is True
    assert m002["contact_number"].startswith("***")
    assert m002["hourly_rate_usd"] is None
