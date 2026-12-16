from datetime import date, timedelta
from typing import Any

from ortools.sat.python import cp_model

from app.services.roster_validator import compute_rest_hours, validate_roster_schedule


def diagnose_infeasibility(
    *,
    employees: list[dict[str, Any]],
    shifts: list[dict[str, Any]],
    week_dates: list[date],
    leave_dates_by_emp: dict[int, set[date]],
    weekly_working_days: int,
    min_rest_hours: float,
    max_consecutive_nights: int = 3,
) -> list[str]:
    reasons: list[str] = []

    if not employees:
        return ["No active employees available in the database."]
    if not shifts:
        return ["No active shifts configured."]

    total_available_shifts = 0
    for emp in employees:
        leave_count = sum(1 for d in week_dates if d in leave_dates_by_emp.get(emp["id"], set()))
        total_available_shifts += max(0, weekly_working_days - leave_count)

    total_required_slots = sum(s["min_required_agents"] for s in shifts) * len(week_dates)
    if total_available_shifts < total_required_slots:
        reasons.append(
            f"Insufficient total weekly employee shifts: {len(employees)} active employees provide "
            f"{total_available_shifts} working shifts after approved leaves, but {len(shifts)} shifts × "
            f"7 days require {total_required_slots} shift slots (shortfall of {total_required_slots - total_available_shifts})."
        )

    for d in week_dates:
        avail_today = sum(1 for emp in employees if d not in leave_dates_by_emp.get(emp["id"], set()))
        req_today = sum(s["min_required_agents"] for s in shifts)
        if avail_today < req_today:
            reasons.append(
                f"Daily availability shortage on {d.isoformat()} ({d.strftime('%a')}): only {avail_today} "
                f"employees are not on leave, but total daily shift requirement is {req_today}."
            )

    for s in shifts:
        scode = s["code"]
        elig_emps = [e for e in employees if scode in (e.get("shift_eligibility") or ["M", "E", "N"])]
        elig_shift_days = sum(
            max(0, weekly_working_days - sum(1 for d in week_dates if d in leave_dates_by_emp.get(e["id"], set())))
            for e in elig_emps
        )
        req_shift_slots = s["min_required_agents"] * len(week_dates)
        if len(elig_emps) < s["min_required_agents"] or elig_shift_days < req_shift_slots:
            reasons.append(
                f"Insufficient eligible pool for {s['name']} ({scode}) shift: {len(elig_emps)} eligible "
                f"employees ({elig_shift_days} shift-days) cannot cover {req_shift_slots} weekly slots "
                f"({s['min_required_agents']}/day)."
            )

    if min_rest_hours > 16.0:
        reasons.append(
            f"Configured minimum rest ({min_rest_hours}h) exceeds the 16.0h gap between consecutive same-type "
            f"8-hour shifts, blocking consecutive-day shift assignments."
        )

    if max_consecutive_nights < 1:
        reasons.append("Max consecutive night duties must be at least 1.")

    if not reasons:
        reasons.append(
            "Combined interaction of shift eligibility, approved leave dates, weekly off rules, "
            f"minimum rest ({min_rest_hours}h), night-fatigue cap ({max_consecutive_nights} nights), "
            "and per-shift staffing targets leaves no valid assignment."
        )
    return reasons


def generate_optimal_roster(
    *,
    employees: list[dict[str, Any]],
    shifts: list[dict[str, Any]],
    week_start: date,
    leave_dates_by_emp: dict[int, set[date]],
    prev_week_tail: dict[int, dict[str, Any]] | None = None,
    historical_weekend_shifts: dict[int, int] | None = None,
    weekly_working_days: int = 5,
    min_rest_hours: float = 11.0,
    max_consecutive_days: int = 6,
    max_consecutive_nights: int = 3,
    forbid_night_to_morning: bool = True,
    forbid_evening_to_morning: bool = True,
    max_weekly_overtime_hours: float = 8.0,
    shrinkage_pct: float = 30.0,
    weights: dict[str, int] | None = None,
    time_limit_seconds: float = 10.0,
) -> dict[str, Any]:
    """
    Solve the 24x7 3-shift 7-day IT Service Desk rostering problem using Google OR-Tools CP-SAT
    with configurable objective weights, night-shift fatigue protection, and transition limits.
    """
    w_cfg = {
        "shift_consistency": 80,
        "weekend_fairness": 25,
        "preferences": 25,
        "skill_coverage": 500,
        "night_fatigue": 40,
        **(weights or {}),
    }
    week_dates = [week_start + timedelta(days=i) for i in range(7)]
    num_days = 7
    num_emps = len(employees)
    num_shifts = len(shifts)

    precheck_issues = diagnose_infeasibility(
        employees=employees,
        shifts=shifts,
        week_dates=week_dates,
        leave_dates_by_emp=leave_dates_by_emp,
        weekly_working_days=weekly_working_days,
        min_rest_hours=min_rest_hours,
        max_consecutive_nights=max_consecutive_nights,
    )
    if any(
        msg.startswith("Insufficient") or msg.startswith("Daily availability") or msg.startswith("No active") or msg.startswith("Configured minimum rest")
        for msg in precheck_issues
    ):
        return {
            "feasible": False,
            "solver_status": "INFEASIBLE",
            "conflicts": precheck_issues,
            "assignments": [],
            "validation": None,
        }

    model = cp_model.CpModel()
    x: dict[tuple[int, int, int], cp_model.IntVar] = {}
    works_day: dict[tuple[int, int], cp_model.IntVar] = {}
    uses_shift: dict[tuple[int, int], cp_model.IntVar] = {}
    night_idx = next((i for i, s in enumerate(shifts) if s["code"] == "N"), None)

    for e_idx, emp in enumerate(employees):
        eid = emp["id"]
        elig = set(emp.get("shift_eligibility") or [s["code"] for s in shifts])
        emp_leaves = leave_dates_by_emp.get(eid, set())

        for s_idx in range(num_shifts):
            uses_shift[(e_idx, s_idx)] = model.NewBoolVar(f"uses_e{e_idx}_s{s_idx}")

        for d in range(num_days):
            cur_date = week_dates[d]
            on_leave = cur_date in emp_leaves
            w_var = model.NewBoolVar(f"work_e{e_idx}_d{d}")
            works_day[(e_idx, d)] = w_var

            day_vars = []
            for s_idx, sh in enumerate(shifts):
                var = model.NewBoolVar(f"x_e{e_idx}_d{d}_s{s_idx}")
                x[(e_idx, d, s_idx)] = var
                day_vars.append(var)

                if on_leave or sh["code"] not in elig:
                    model.Add(var == 0)
                model.Add(var <= uses_shift[(e_idx, s_idx)])

            model.Add(sum(day_vars) == w_var)

        leave_in_week = sum(1 for d in week_dates if d in emp_leaves)
        target_work = max(0, weekly_working_days - leave_in_week)
        model.Add(sum(works_day[(e_idx, d)] for d in range(num_days)) == target_work)

        # Max working hours constraint
        max_reg_hours = int(round(float(emp.get("max_working_hours", 40.0))))
        model.Add(
            sum(
                x[(e_idx, d, s_idx)] * int(round(float(sh.get("duration_hours", 8.0))))
                for d in range(num_days)
                for s_idx, sh in enumerate(shifts)
            )
            <= max_reg_hours
        )

        # Rest periods & shift transition restrictions across days and previous week boundary
        tail = (prev_week_tail or {}).get(eid, {})
        prev_last_code = tail.get("last_shift_code")
        if prev_last_code:
            prev_shift = next((s for s in shifts if s["code"] == prev_last_code), None)
            if prev_shift:
                for s2_idx, s2 in enumerate(shifts):
                    rest = compute_rest_hours(prev_shift["start_time"], prev_shift["end_time"], s2["start_time"])
                    if (
                        rest < min_rest_hours - 1e-6
                        or (forbid_night_to_morning and prev_last_code == "N" and s2["code"] == "M")
                        or (forbid_evening_to_morning and prev_last_code == "E" and s2["code"] == "M")
                    ):
                        model.Add(x[(e_idx, 0, s2_idx)] == 0)

        for d in range(num_days - 1):
            for s1_idx, s1 in enumerate(shifts):
                for s2_idx, s2 in enumerate(shifts):
                    rest = compute_rest_hours(s1["start_time"], s1["end_time"], s2["start_time"])
                    if (
                        rest < min_rest_hours - 1e-6
                        or (forbid_night_to_morning and s1["code"] == "N" and s2["code"] == "M")
                        or (forbid_evening_to_morning and s1["code"] == "E" and s2["code"] == "M")
                    ):
                        model.Add(x[(e_idx, d, s1_idx)] + x[(e_idx, d + 1, s2_idx)] <= 1)

        # Max consecutive working days
        prev_consec = int(tail.get("consecutive_days_end", 0))
        if prev_consec > 0 and max_consecutive_days < 7:
            window_needed = max_consecutive_days + 1 - prev_consec
            if 1 <= window_needed <= num_days:
                model.Add(sum(works_day[(e_idx, d)] for d in range(window_needed)) <= window_needed - 1)
        if max_consecutive_days < num_days:
            win = max_consecutive_days + 1
            for start_d in range(num_days - win + 1):
                model.Add(sum(works_day[(e_idx, d)] for d in range(start_d, start_d + win)) <= max_consecutive_days)

        # Night-shift fatigue cap: max consecutive night duties
        if night_idx is not None and 1 <= max_consecutive_nights < num_days:
            prev_nights = int(tail.get("consecutive_nights_end", 0))
            if prev_nights > 0:
                rem = max_consecutive_nights + 1 - prev_nights
                if 1 <= rem <= num_days:
                    model.Add(sum(x[(e_idx, d, night_idx)] for d in range(rem)) <= rem - 1)
            n_win = max_consecutive_nights + 1
            for start_d in range(num_days - n_win + 1):
                model.Add(sum(x[(e_idx, d, night_idx)] for d in range(start_d, start_d + n_win)) <= max_consecutive_nights)

    # Hard: minimum required staffing per shift per day
    for d in range(num_days):
        for s_idx, sh in enumerate(shifts):
            model.Add(sum(x[(e_idx, d, s_idx)] for e_idx in range(num_emps)) >= sh["min_required_agents"])

    # Soft constraints using configurable objective weights
    penalty_terms = []
    for d in range(num_days):
        for s_idx, sh in enumerate(shifts):
            for skill_name in ("Voice / Call Support", "Email Support", "Ticket Management"):
                skilled_indices = [
                    i for i, e in enumerate(employees) if skill_name in set(e.get("skills", []))
                ]
                if skilled_indices:
                    missing_skill = model.NewBoolVar(f"miss_{d}_{s_idx}_{skill_name[:3]}")
                    model.Add(sum(x[(i, d, s_idx)] for i in skilled_indices) + missing_skill >= 1)
                    penalty_terms.append(missing_skill * w_cfg["skill_coverage"])

    for e_idx, emp in enumerate(employees):
        extra_shifts = model.NewIntVar(0, num_shifts, f"extra_shifts_{e_idx}")
        model.Add(extra_shifts >= sum(uses_shift[(e_idx, s)] for s in range(num_shifts)) - 1)
        penalty_terms.append(extra_shifts * w_cfg["shift_consistency"])

        pref_shift_id = emp.get("assigned_shift_id")
        if pref_shift_id:
            for s_idx, sh in enumerate(shifts):
                if sh["id"] != pref_shift_id:
                    for d in range(num_days):
                        penalty_terms.append(x[(e_idx, d, s_idx)] * 8)

        pref_offs = set(emp.get("weekly_off_preferences") or [])
        for d in pref_offs:
            if 0 <= d < num_days:
                penalty_terms.append(works_day[(e_idx, d)] * w_cfg["preferences"])

        hist_wknd = (historical_weekend_shifts or {}).get(emp["id"], 0)
        wknd_weight = w_cfg["weekend_fairness"] + hist_wknd * 10
        penalty_terms.append((works_day[(e_idx, 5)] + works_day[(e_idx, 6)]) * wknd_weight)

        # Night shift fatigue soft penalty for >2 nights/week
        if night_idx is not None:
            night_count = model.NewIntVar(0, num_days, f"ncnt_{e_idx}")
            model.Add(night_count == sum(x[(e_idx, d, night_idx)] for d in range(num_days)))
            excess_nights = model.NewIntVar(0, num_days, f"nexcess_{e_idx}")
            model.Add(excess_nights >= night_count - 2)
            penalty_terms.append(excess_nights * w_cfg["night_fatigue"])

        for d in range(1, num_days - 1):
            isolated_off = model.NewBoolVar(f"iso_off_{e_idx}_{d}")
            model.Add(
                works_day[(e_idx, d - 1)] + (1 - works_day[(e_idx, d)]) + works_day[(e_idx, d + 1)] - 2
                <= isolated_off
            )
            penalty_terms.append(isolated_off * 10)

    for d in range(num_days):
        for s_idx, sh in enumerate(shifts):
            count_var = model.NewIntVar(0, num_emps, f"cnt_{d}_{s_idx}")
            model.Add(count_var == sum(x[(e_idx, d, s_idx)] for e_idx in range(num_emps)))
            surplus = model.NewIntVar(0, num_emps, f"surp_{d}_{s_idx}")
            model.Add(surplus >= count_var - sh["min_required_agents"])
            over_one = model.NewIntVar(0, num_emps, f"over1_{d}_{s_idx}")
            model.Add(over_one >= surplus - 1)
            penalty_terms.append(over_one * 18)

    model.Minimize(sum(penalty_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = 4
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        conflicts = diagnose_infeasibility(
            employees=employees,
            shifts=shifts,
            week_dates=week_dates,
            leave_dates_by_emp=leave_dates_by_emp,
            weekly_working_days=weekly_working_days,
            min_rest_hours=min_rest_hours,
            max_consecutive_nights=max_consecutive_nights,
        )
        return {
            "feasible": False,
            "solver_status": solver.StatusName(status),
            "conflicts": conflicts,
            "assignments": [],
            "validation": None,
        }

    assignments_out: list[dict[str, Any]] = []
    for e_idx, emp in enumerate(employees):
        eid = emp["id"]
        emp_leaves = leave_dates_by_emp.get(eid, set())
        for d in range(num_days):
            cur_date = week_dates[d]
            assigned_shift = None
            for s_idx, sh in enumerate(shifts):
                if solver.Value(x[(e_idx, d, s_idx)]) == 1:
                    assigned_shift = sh
                    break

            if assigned_shift:
                assignments_out.append(
                    {
                        "employee_id": eid,
                        "work_date": cur_date,
                        "day_of_week": d,
                        "shift_id": assigned_shift["id"],
                        "shift_code": assigned_shift["code"],
                        "assignment_type": "shift",
                        "is_manual_override": False,
                    }
                )
            elif cur_date in emp_leaves:
                assignments_out.append(
                    {
                        "employee_id": eid,
                        "work_date": cur_date,
                        "day_of_week": d,
                        "shift_id": None,
                        "shift_code": None,
                        "assignment_type": "leave",
                        "is_manual_override": False,
                    }
                )
            else:
                assignments_out.append(
                    {
                        "employee_id": eid,
                        "work_date": cur_date,
                        "day_of_week": d,
                        "shift_id": None,
                        "shift_code": None,
                        "assignment_type": "off",
                        "is_manual_override": False,
                    }
                )

    validation = validate_roster_schedule(
        employees=employees,
        shifts=shifts,
        assignments=assignments_out,
        week_dates=week_dates,
        leave_dates_by_emp=leave_dates_by_emp,
        prev_week_tail=prev_week_tail,
        historical_weekend_shifts=historical_weekend_shifts,
        weekly_working_days=weekly_working_days,
        min_rest_hours=min_rest_hours,
        max_consecutive_days=max_consecutive_days,
        max_consecutive_nights=max_consecutive_nights,
        forbid_night_to_morning=forbid_night_to_morning,
        forbid_evening_to_morning=forbid_evening_to_morning,
        max_weekly_overtime_hours=max_weekly_overtime_hours,
        shrinkage_pct=shrinkage_pct,
    )

    return {
        "feasible": True,
        "solver_status": solver.StatusName(status),
        "optimization_score": float(solver.ObjectiveValue()),
        "conflicts": [],
        "assignments": assignments_out,
        "validation": validation,
    }
