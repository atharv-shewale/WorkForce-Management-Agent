from collections import defaultdict
from datetime import date
from typing import Any


def _time_to_minutes(hhmm: str) -> int:
    parts = hhmm.strip().split(":")
    return int(parts[0]) * 60 + int(parts[1])


def compute_rest_hours(shift1_start: str, shift1_end: str, shift2_start: str) -> float:
    """Compute hours of rest between shift1 (day d) and shift2 (day d+1)."""
    s1_start = _time_to_minutes(shift1_start)
    s1_end = _time_to_minutes(shift1_end)
    if s1_end <= s1_start:
        s1_end += 24 * 60
    s2_start = _time_to_minutes(shift2_start) + 24 * 60
    return (s2_start - s1_end) / 60.0


def validate_roster_schedule(
    *,
    employees: list[dict[str, Any]],
    shifts: list[dict[str, Any]],
    assignments: list[dict[str, Any]],
    week_dates: list[date],
    leave_dates_by_emp: dict[int, set[date]],
    prev_week_tail: dict[int, dict[str, Any]] | None = None,
    historical_weekend_shifts: dict[int, int] | None = None,
    approved_overtime_hours_by_emp: dict[int, float] | None = None,
    weekly_working_days: int = 5,
    min_rest_hours: float = 11.0,
    max_consecutive_days: int = 6,
    max_consecutive_nights: int = 3,
    forbid_night_to_morning: bool = True,
    forbid_evening_to_morning: bool = True,
    max_weekly_overtime_hours: float = 8.0,
    shrinkage_pct: float = 30.0,
) -> dict[str, Any]:
    """
    Mandatory 10-point Pre-Publish Roster Validation:
    1. Weekly offs
    2. Working hours
    3. Shift overlaps
    4. Rest periods (including transition restrictions)
    5. Skill coverage
    6. Interval / shift staffing
    7. Leave conflicts
    8. Overtime limits
    9. Consecutive night duties (night-shift fatigue)
    10. Weekend fairness
    """
    shift_by_code = {s["code"]: s for s in shifts}
    shift_by_id = {s["id"]: s for s in shifts}
    emp_by_id = {e["id"]: e for e in employees}

    hard_violations: list[dict[str, Any]] = []
    soft_warnings: list[dict[str, Any]] = []

    by_emp_date: dict[tuple[int, date], list[dict[str, Any]]] = defaultdict(list)
    by_date_shift: dict[tuple[date, str], list[int]] = defaultdict(list)

    for a in assignments:
        emp_id = a["employee_id"]
        wdate = a["work_date"]
        by_emp_date[(emp_id, wdate)].append(a)
        if a["assignment_type"] == "shift":
            scode = a.get("shift_code")
            if not scode and a.get("shift_id") in shift_by_id:
                scode = shift_by_id[a["shift_id"]]["code"]
            if scode:
                by_date_shift[(wdate, scode)].append(emp_id)

    employee_summaries = []
    weekend_worked_counts = []

    for emp in employees:
        eid = emp["id"]
        emp_code = emp["employee_code"]
        leave_dates = leave_dates_by_emp.get(eid, set())
        worked_days = 0
        off_days = 0
        leave_days = 0
        unassigned_days = 0
        weekend_worked = 0
        scheduled_hours = 0.0
        distinct_shifts_used: set[str] = set()

        tail = (prev_week_tail or {}).get(eid, {})
        consec = int(tail.get("consecutive_days_end", 0))
        consec_nights = int(tail.get("consecutive_nights_end", 0))
        prev_shift_code = tail.get("last_shift_code")

        for idx, d in enumerate(week_dates):
            cell_list = by_emp_date.get((eid, d), [])
            if len(cell_list) > 1:
                hard_violations.append(
                    {
                        "type": "OVERLAPPING_ASSIGNMENT",
                        "check": "Shift Overlaps",
                        "employee_id": eid,
                        "employee_code": emp_code,
                        "date": d.isoformat(),
                        "message": f"{emp_code} has {len(cell_list)} assignments on {d.isoformat()} (max 1 allowed).",
                    }
                )
            cell = cell_list[0] if cell_list else {"assignment_type": "unassigned", "shift_code": None}
            atype = cell["assignment_type"]
            scode = cell.get("shift_code")
            if not scode and cell.get("shift_id") in shift_by_id:
                scode = shift_by_id[cell["shift_id"]]["code"]

            is_on_leave = d in leave_dates
            if is_on_leave and atype == "shift":
                hard_violations.append(
                    {
                        "type": "LEAVE_CONFLICT",
                        "check": "Leave Conflicts",
                        "employee_id": eid,
                        "employee_code": emp_code,
                        "date": d.isoformat(),
                        "message": f"{emp_code} is scheduled for shift {scode} on {d.isoformat()} despite approved leave.",
                    }
                )

            if atype == "shift" and scode:
                worked_days += 1
                sh_obj = shift_by_code.get(scode)
                scheduled_hours += float(sh_obj.get("duration_hours", 8.0)) if sh_obj else 8.0
                distinct_shifts_used.add(scode)
                if idx >= 5:
                    weekend_worked += 1

                elig = emp.get("shift_eligibility") or ["M", "E", "N"]
                if scode not in elig:
                    hard_violations.append(
                        {
                            "type": "SHIFT_ELIGIBILITY",
                            "check": "Shift Eligibility",
                            "employee_id": eid,
                            "employee_code": emp_code,
                            "date": d.isoformat(),
                            "message": f"{emp_code} is not eligible for shift {scode} (eligible: {', '.join(elig)}).",
                        }
                    )

                if prev_shift_code and prev_shift_code in shift_by_code and scode in shift_by_code:
                    s1 = shift_by_code[prev_shift_code]
                    s2 = shift_by_code[scode]
                    rest = compute_rest_hours(s1["start_time"], s1["end_time"], s2["start_time"])
                    if rest < min_rest_hours - 1e-6:
                        hard_violations.append(
                            {
                                "type": "REST_PERIOD_VIOLATION",
                                "check": "Rest Periods",
                                "employee_id": eid,
                                "employee_code": emp_code,
                                "date": d.isoformat(),
                                "message": (
                                    f"{emp_code} has only {rest:.1f}h rest between {prev_shift_code} "
                                    f"and {scode} on {d.isoformat()} (minimum {min_rest_hours:.1f}h)."
                                ),
                            }
                        )
                    if forbid_night_to_morning and prev_shift_code == "N" and scode == "M":
                        hard_violations.append(
                            {
                                "type": "TRANSITION_RESTRICTION",
                                "check": "Rest Periods",
                                "employee_id": eid,
                                "employee_code": emp_code,
                                "date": d.isoformat(),
                                "message": f"{emp_code} has forbidden Night -> Morning transition on {d.isoformat()}.",
                            }
                        )
                    if forbid_evening_to_morning and prev_shift_code == "E" and scode == "M":
                        hard_violations.append(
                            {
                                "type": "TRANSITION_RESTRICTION",
                                "check": "Rest Periods",
                                "employee_id": eid,
                                "employee_code": emp_code,
                                "date": d.isoformat(),
                                "message": f"{emp_code} has forbidden Evening -> Morning transition on {d.isoformat()}.",
                            }
                        )

                consec += 1
                if consec > max_consecutive_days:
                    hard_violations.append(
                        {
                            "type": "MAX_CONSECUTIVE_DAYS",
                            "check": "Working Hours",
                            "employee_id": eid,
                            "employee_code": emp_code,
                            "date": d.isoformat(),
                            "message": f"{emp_code} exceeds max {max_consecutive_days} consecutive working days on {d.isoformat()}.",
                        }
                    )

                if scode == "N":
                    consec_nights += 1
                    if consec_nights > max_consecutive_nights:
                        hard_violations.append(
                            {
                                "type": "CONSECUTIVE_NIGHT_FATIGUE",
                                "check": "Consecutive Night Duties",
                                "employee_id": eid,
                                "employee_code": emp_code,
                                "date": d.isoformat(),
                                "message": (
                                    f"{emp_code} exceeds max {max_consecutive_nights} consecutive night shifts "
                                    f"({consec_nights} nights) on {d.isoformat()}."
                                ),
                            }
                        )
                else:
                    consec_nights = 0

                prev_shift_code = scode
            else:
                if atype == "off":
                    off_days += 1
                elif atype == "leave":
                    leave_days += 1
                else:
                    unassigned_days += 1
                consec = 0
                consec_nights = 0
                prev_shift_code = None

        leave_in_week = sum(1 for d in week_dates if d in leave_dates)
        expected_work = max(0, weekly_working_days - leave_in_week)
        expected_offs = max(0, 7 - leave_in_week - expected_work)
        if worked_days != expected_work:
            hard_violations.append(
                {
                    "type": "WEEKLY_WORKING_DAYS_RULE",
                    "check": "Working Hours",
                    "employee_id": eid,
                    "employee_code": emp_code,
                    "message": f"{emp_code} has {worked_days} working shifts (expected {expected_work} with {leave_in_week} leave days).",
                }
            )
        if off_days != expected_offs:
            hard_violations.append(
                {
                    "type": "WEEKLY_OFF_RULE",
                    "check": "Weekly Offs",
                    "employee_id": eid,
                    "employee_code": emp_code,
                    "message": f"{emp_code} has {off_days} weekly offs (expected {expected_offs}).",
                }
            )

        # Working hours & Overtime limit check
        max_reg_hours = float(emp.get("max_working_hours", 40.0))
        ot_hours = float((approved_overtime_hours_by_emp or {}).get(eid, 0.0))
        total_hrs = scheduled_hours + ot_hours
        if scheduled_hours > max_reg_hours + 1e-6:
            hard_violations.append(
                {
                    "type": "WORKING_HOURS_LIMIT",
                    "check": "Working Hours",
                    "employee_id": eid,
                    "employee_code": emp_code,
                    "message": f"{emp_code} scheduled for {scheduled_hours:.1f}h exceeding max regular {max_reg_hours:.1f}h.",
                }
            )
        if ot_hours > max_weekly_overtime_hours + 1e-6 or (ot_hours > 0 and not emp.get("overtime_eligible", True)):
            hard_violations.append(
                {
                    "type": "OVERTIME_LIMIT",
                    "check": "Overtime Limits",
                    "employee_id": eid,
                    "employee_code": emp_code,
                    "message": f"{emp_code} overtime ({ot_hours:.1f}h) violates policy/eligibility (max {max_weekly_overtime_hours:.1f}h).",
                }
            )

        if len(distinct_shifts_used) > 1:
            soft_warnings.append(
                {
                    "type": "SHIFT_ROTATION_WITHIN_WEEK",
                    "check": "Shift Consistency",
                    "employee_code": emp_code,
                    "message": f"{emp_code} is assigned multiple shift types ({', '.join(sorted(distinct_shifts_used))}) in one week.",
                }
            )

        weekend_worked_counts.append(weekend_worked + (historical_weekend_shifts or {}).get(eid, 0))
        employee_summaries.append(
            {
                "employee_id": eid,
                "employee_code": emp_code,
                "full_name": emp["full_name"],
                "worked_days": worked_days,
                "off_days": off_days,
                "leave_days": leave_days,
                "unassigned_days": unassigned_days,
                "scheduled_hours": scheduled_hours,
                "overtime_hours": ot_hours,
                "total_hours": total_hrs,
                "weekend_worked": weekend_worked,
                "shifts_used": sorted(distinct_shifts_used),
            }
        )

    # Weekend fairness check
    if weekend_worked_counts:
        wknd_spread = max(weekend_worked_counts) - min(weekend_worked_counts)
        if wknd_spread > 2:
            soft_warnings.append(
                {
                    "type": "WEEKEND_FAIRNESS",
                    "check": "Weekend Fairness",
                    "message": f"Weekend shift distribution spread is {wknd_spread} shifts across agents (target <= 2).",
                }
            )

    # Daily & shift-level coverage + skill coverage checks
    daily_coverage = []
    total_required_slots = 0
    total_filled_slots = 0
    shortage_count = 0
    effective_factor = max(0.0, 1.0 - shrinkage_pct / 100.0)

    for d_idx, d in enumerate(week_dates):
        day_name = d.strftime("%a")
        shift_stats = {}
        day_scheduled = 0
        day_required = 0

        for s in shifts:
            scode = s["code"]
            req = s["min_required_agents"]
            assigned_ids = by_date_shift.get((d, scode), [])
            scheduled_count = len(assigned_ids)
            effective_count = round(
                sum(emp_by_id[eid].get("productivity_multiplier", 1.0) * (emp_by_id[eid].get("ramp_up_pct", 100.0) / 100.0) for eid in assigned_ids if eid in emp_by_id)
                * effective_factor,
                2,
            )
            shortage = max(0, req - scheduled_count)

            voice_skilled = 0
            email_skilled = 0
            ticket_skilled = 0
            for eid in assigned_ids:
                skills = set(emp_by_id.get(eid, {}).get("skills", []))
                if "Voice / Call Support" in skills:
                    voice_skilled += 1
                if "Email Support" in skills:
                    email_skilled += 1
                if "Ticket Management" in skills:
                    ticket_skilled += 1

            if shortage > 0:
                shortage_count += 1
                hard_violations.append(
                    {
                        "type": "SHIFT_SHORTAGE",
                        "check": "Interval Staffing",
                        "date": d.isoformat(),
                        "shift_code": scode,
                        "message": (
                            f"{d.isoformat()} ({day_name}) {s['name']} shift has {scheduled_count} scheduled "
                            f"agents vs required minimum {req} (shortage of {shortage})."
                        ),
                    }
                )

            if scheduled_count > 0 and (voice_skilled == 0 or email_skilled == 0 or ticket_skilled == 0):
                soft_warnings.append(
                    {
                        "type": "CHANNEL_SKILL_GAP",
                        "check": "Skill Coverage",
                        "date": d.isoformat(),
                        "shift_code": scode,
                        "message": (
                            f"{d.isoformat()} {s['name']} missing cross-channel skill coverage "
                            f"(Voice={voice_skilled}, Email={email_skilled}, Ticket={ticket_skilled})."
                        ),
                    }
                )

            total_required_slots += req
            total_filled_slots += min(req, scheduled_count)
            day_scheduled += scheduled_count
            day_required += req

            shift_stats[scode] = {
                "shift_name": s["name"],
                "required": req,
                "scheduled": scheduled_count,
                "effective_after_shrinkage": effective_count,
                "shortage": shortage,
                "surplus": max(0, scheduled_count - req),
                "voice_skilled": voice_skilled,
                "email_skilled": email_skilled,
                "ticket_skilled": ticket_skilled,
            }

        on_off_or_leave = sum(
            1
            for e in employees
            if (by_emp_date.get((e["id"], d), [{}])[0].get("assignment_type") in ("off", "leave"))
        )
        daily_coverage.append(
            {
                "date": d.isoformat(),
                "day_name": day_name,
                "is_weekend": d_idx >= 5,
                "total_scheduled": day_scheduled,
                "total_required": day_required,
                "off_or_leave": on_off_or_leave,
                "shortage_total": sum(v["shortage"] for v in shift_stats.values()),
                "shifts": shift_stats,
            }
        )

    coverage_pct = round((total_filled_slots / total_required_slots) * 100.0, 2) if total_required_slots else 100.0

    # 10-Point Pre-Publish Validation Matrix & Score
    v_types = {v["type"] for v in hard_violations}
    w_types = {w["type"] for w in soft_warnings}
    checklist = [
        {"rule": "Weekly Offs (2 offs/week)", "passed": "WEEKLY_OFF_RULE" not in v_types, "severity": "Hard"},
        {"rule": "Working Hours & 5-Day Rule", "passed": "WEEKLY_WORKING_DAYS_RULE" not in v_types and "WORKING_HOURS_LIMIT" not in v_types and "MAX_CONSECUTIVE_DAYS" not in v_types, "severity": "Hard"},
        {"rule": "No Shift Overlaps", "passed": "OVERLAPPING_ASSIGNMENT" not in v_types, "severity": "Hard"},
        {"rule": "Minimum Rest & Transition Rules", "passed": "REST_PERIOD_VIOLATION" not in v_types and "TRANSITION_RESTRICTION" not in v_types, "severity": "Hard"},
        {"rule": "Cross-Channel Skill Coverage", "passed": "CHANNEL_SKILL_GAP" not in w_types, "severity": "Soft"},
        {"rule": "24×7 Shift & Interval Staffing", "passed": "SHIFT_SHORTAGE" not in v_types, "severity": "Hard"},
        {"rule": "Approved Leave Compliance", "passed": "LEAVE_CONFLICT" not in v_types, "severity": "Hard"},
        {"rule": "Overtime Limits & Eligibility", "passed": "OVERTIME_LIMIT" not in v_types, "severity": "Hard"},
        {"rule": "Consecutive Night Fatigue Cap", "passed": "CONSECUTIVE_NIGHT_FATIGUE" not in v_types, "severity": "Hard"},
        {"rule": "Weekend Off Fairness", "passed": "WEEKEND_FAIRNESS" not in w_types, "severity": "Soft"},
    ]

    raw_score = 100 - len(hard_violations) * 15 - len(soft_warnings) * 2
    validation_score = max(0, min(100, raw_score))

    return {
        "is_valid": len(hard_violations) == 0,
        "can_publish": len(hard_violations) == 0,
        "validation_score": validation_score,
        "checklist": checklist,
        "hard_violations": hard_violations,
        "soft_warnings": soft_warnings,
        "coverage_percentage": coverage_pct,
        "shortage_instances": shortage_count,
        "daily_coverage": daily_coverage,
        "employee_summaries": employee_summaries,
    }
