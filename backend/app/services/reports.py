from datetime import date, datetime, timezone
from io import BytesIO
from typing import Any

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session, joinedload

from app.models.wfm import (
    Employee,
    ForecastScenario,
    RosterVersion,
    Shift,
    ShiftAssignment,
    ShrinkageConfiguration,
)
from app.services.calculator import calculate_from_db
from app.services.forecasting import run_forecast_projection
from app.services.roster_validator import validate_roster_schedule


REPORT_CATALOG = [
    {
        "key": "monthly_workforce_requirement",
        "title": "Monthly Workforce Requirement Report",
        "description": "Channel volumes, AHT, workload hours, productive capacity, workload vs coverage headcount, and safety buffer.",
    },
    {
        "key": "employee_shift_roster",
        "title": "Employee Shift Roster",
        "description": "7-day employee shift matrix with M/E/N/OFF/LEAVE assignments and roster approval status.",
    },
    {
        "key": "weekly_off",
        "title": "Weekly Off Report",
        "description": "Scheduled weekly offs per employee, weekend off fairness tracking, and preference alignment.",
    },
    {
        "key": "daily_shift_coverage",
        "title": "Daily Shift Coverage Report",
        "description": "Day-by-day and shift-by-shift required vs scheduled vs shrinkage-effective coverage and shortages.",
    },
    {
        "key": "shrinkage",
        "title": "Shrinkage Report",
        "description": "Shrinkage breakdown across planned leave, breaks, training/meetings, and unplanned absence with capacity impact.",
    },
    {
        "key": "channel_workload",
        "title": "Channel-wise Workload Report",
        "description": "Interaction volume, AHT, monthly workload hours, and workload percentage share by channel.",
    },
    {
        "key": "staffing_gap",
        "title": "Staffing Gap Report",
        "description": "Comparison of active headcount vs required workload/coverage headcount and daily shift-level gaps.",
    },
    {
        "key": "employee_utilization",
        "title": "Employee Utilization Report",
        "description": "Scheduled weekly hours, worked shifts, weekend duties, and effective utilization per employee.",
    },
    {
        "key": "monthly_capacity_planning",
        "title": "Monthly Capacity Planning Report",
        "description": "Gross vs productive monthly capacity hours against total interaction workload and buffer headroom.",
    },
    {
        "key": "workforce_forecast",
        "title": "Workforce Forecast Report",
        "description": "Multi-scenario (A/B/C/D and custom) projected workload, headcount requirement, and hiring delta.",
    },
]


def _get_latest_roster(db: Session, roster_id: int | None = None) -> RosterVersion | None:
    query = db.query(RosterVersion).options(
        joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.shift),
        joinedload(RosterVersion.assignments).joinedload(ShiftAssignment.employee),
    )
    if roster_id:
        return query.filter(RosterVersion.id == roster_id).first()
    return query.order_by(RosterVersion.week_start_date.desc(), RosterVersion.version_number.desc()).first()


def build_report_dataset(db: Session, report_key: str, roster_id: int | None = None) -> dict[str, Any]:
    calc = calculate_from_db(db, save_snapshot=False)
    employees = db.query(Employee).options(joinedload(Employee.skill_links)).order_by(Employee.employee_code).all()
    shifts = db.query(Shift).filter(Shift.is_active.is_(True)).order_by(Shift.sort_order).all()
    shrink = db.query(ShrinkageConfiguration).filter(ShrinkageConfiguration.is_active.is_(True)).first()
    roster = _get_latest_roster(db, roster_id=roster_id)

    if report_key == "monthly_workforce_requirement":
        rows = [
            {
                "Metric": "Total Monthly Interactions",
                "Value": calc["total_monthly_volume"],
                "Unit": "interactions",
                "Notes": "Calls + Emails + Tickets",
            },
            {
                "Metric": "Total Monthly Workload",
                "Value": calc["total_workload_hours"],
                "Unit": "hours",
                "Notes": "Sum of (Volume * AHT) / 60",
            },
            {
                "Metric": "Gross Monthly Hours / Agent",
                "Value": calc["gross_monthly_hours_per_agent"],
                "Unit": "hours/agent",
                "Notes": f"{calc['weekly_working_hours']}h/week * 52 / 12",
            },
            {
                "Metric": "Productive Capacity / Agent",
                "Value": calc["productive_capacity_per_agent"],
                "Unit": "hours/agent",
                "Notes": f"After {calc['shrinkage_pct']}% shrinkage",
            },
            {
                "Metric": "Workload-Based Headcount",
                "Value": calc["workload_based_headcount"],
                "Unit": "agents",
                "Notes": f"Raw: {calc['raw_workload_headcount']} (ceil)",
            },
            {
                "Metric": "24x7 Coverage-Based Headcount",
                "Value": calc["coverage_based_headcount"],
                "Unit": "agents",
                "Notes": f"Min {calc['required_agents_per_shift']}/shift * 3 * 7 / ({calc['weekly_working_days']} * {1 - calc['shrinkage_pct']/100:.2f})",
            },
            {
                "Metric": "Recommended Headcount (incl. Buffer)",
                "Value": calc["recommended_headcount"],
                "Unit": "agents",
                "Notes": f"Safety buffer: {calc['safety_buffer_agents']} agents",
            },
            {
                "Metric": "Current Active Employees",
                "Value": calc["active_employees"],
                "Unit": "agents",
                "Notes": f"Staffing gap: {calc['staffing_gap_agents']} agents",
            },
        ]
        return {
            "key": report_key,
            "title": "Monthly Workforce Requirement Report",
            "subtitle": f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            "rows": rows,
        }

    if report_key == "channel_workload":
        rows = [
            {
                "Channel": c["display_name"],
                "Monthly Volume": c["monthly_volume"],
                "AHT (Minutes)": c["aht_minutes"],
                "Monthly Workload (Hours)": c["workload_hours"],
                "Workload Share (%)": c["share_pct"],
            }
            for c in calc["channels"]
        ]
        rows.append(
            {
                "Channel": "TOTAL",
                "Monthly Volume": calc["total_monthly_volume"],
                "AHT (Minutes)": "-",
                "Monthly Workload (Hours)": calc["total_workload_hours"],
                "Workload Share (%)": 100.0,
            }
        )
        return {
            "key": report_key,
            "title": "Channel-wise Workload Report",
            "subtitle": "Monthly interaction volume, AHT, and hours by channel",
            "rows": rows,
        }

    if report_key == "shrinkage":
        s_pct = shrink.total_shrinkage_pct if shrink else calc["shrinkage_pct"]
        rows = [
            {"Category": "Planned Leave / PTO", "Shrinkage (%)": shrink.planned_leave_pct if shrink else 10.0},
            {"Category": "Scheduled Breaks", "Shrinkage (%)": shrink.breaks_pct if shrink else 10.0},
            {"Category": "Training, Coaching & Meetings", "Shrinkage (%)": shrink.training_meetings_pct if shrink else 5.0},
            {"Category": "Unplanned Absence / Downtime", "Shrinkage (%)": shrink.unplanned_absence_pct if shrink else 5.0},
            {"Category": "TOTAL SHRINKAGE", "Shrinkage (%)": s_pct},
            {"Category": "Net Productive Availability (%)", "Shrinkage (%)": round(100.0 - s_pct, 2)},
        ]
        return {
            "key": report_key,
            "title": "Shrinkage Report",
            "subtitle": f"Active Profile: {shrink.name if shrink else 'Default 30%'}",
            "rows": rows,
        }

    if report_key == "employee_shift_roster":
        if not roster:
            return {"key": report_key, "title": "Employee Shift Roster", "subtitle": "No roster generated", "rows": []}
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        emp_map: dict[int, dict[str, Any]] = {}
        for e in employees:
            emp_map[e.id] = {"Employee ID": e.employee_code, "Employee Name": e.full_name, "Designation": e.designation}
        for a in roster.assignments:
            row = emp_map.get(a.employee_id)
            if not row:
                continue
            day_col = f"{days[a.day_of_week]} ({a.work_date.strftime('%m/%d')})"
            if a.assignment_type == "shift" and a.shift:
                row[day_col] = a.shift.code
            elif a.assignment_type == "leave":
                row[day_col] = "LEAVE"
            elif a.assignment_type == "off":
                row[day_col] = "OFF"
            else:
                row[day_col] = "UNASSIGNED"
        return {
            "key": report_key,
            "title": f"Employee Shift Roster ({roster.week_start_date} to {roster.week_end_date})",
            "subtitle": f"Status: {roster.status.upper()} | Version {roster.version_number}",
            "rows": list(emp_map.values()),
        }

    if report_key == "weekly_off":
        if not roster:
            return {"key": report_key, "title": "Weekly Off Report", "subtitle": "No roster generated", "rows": []}
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        by_emp: dict[int, list[ShiftAssignment]] = {}
        for a in roster.assignments:
            by_emp.setdefault(a.employee_id, []).append(a)
        rows = []
        for e in employees:
            e_assigns = sorted(by_emp.get(e.id, []), key=lambda x: x.work_date)
            offs = [f"{days[a.day_of_week]} ({a.work_date})" for a in e_assigns if a.assignment_type == "off"]
            wknd_offs = sum(1 for a in e_assigns if a.assignment_type == "off" and a.day_of_week >= 5)
            prefs = [days[d] for d in (e.weekly_off_preferences or []) if 0 <= d <= 6]
            rows.append(
                {
                    "Employee ID": e.employee_code,
                    "Employee Name": e.full_name,
                    "Preferred Offs": ", ".join(prefs) or "None",
                    "Assigned Weekly Offs": ", ".join(offs) or "None",
                    "Total Off Days": len(offs),
                    "Weekend Offs": wknd_offs,
                }
            )
        return {
            "key": report_key,
            "title": "Weekly Off Report",
            "subtitle": f"Week {roster.week_start_date} to {roster.week_end_date}",
            "rows": rows,
        }

    if report_key == "daily_shift_coverage":
        if not roster:
            return {"key": report_key, "title": "Daily Shift Coverage Report", "subtitle": "No roster generated", "rows": []}
        val = roster.validation_summary_json or {}
        daily = val.get("daily_coverage", [])
        rows = []
        for d in daily:
            for scode, sinfo in d.get("shifts", {}).items():
                rows.append(
                    {
                        "Date": d["date"],
                        "Day": d["day_name"],
                        "Weekend": "Yes" if d["is_weekend"] else "No",
                        "Shift": f"{sinfo['shift_name']} ({scode})",
                        "Required Agents": sinfo["required"],
                        "Scheduled Agents": sinfo["scheduled"],
                        "Effective (After Shrinkage)": sinfo["effective_after_shrinkage"],
                        "Shortage": sinfo["shortage"],
                        "Voice Skilled": sinfo["voice_skilled"],
                        "Email Skilled": sinfo["email_skilled"],
                        "Ticket Skilled": sinfo["ticket_skilled"],
                    }
                )
        return {
            "key": report_key,
            "title": "Daily Shift Coverage Report",
            "subtitle": f"Week {roster.week_start_date} to {roster.week_end_date} | Coverage: {val.get('coverage_percentage', 100)}%",
            "rows": rows,
        }

    if report_key == "staffing_gap":
        rows = [
            {
                "Dimension": "Total Headcount (Workload Basis)",
                "Required": calc["workload_based_headcount"],
                "Available": calc["active_employees"],
                "Gap (Required - Available)": calc["workload_based_headcount"] - calc["active_employees"],
                "Status": "Sufficient" if calc["active_employees"] >= calc["workload_based_headcount"] else "Shortage",
            },
            {
                "Dimension": "Total Headcount (24x7 Coverage Basis)",
                "Required": calc["coverage_based_headcount"],
                "Available": calc["active_employees"],
                "Gap (Required - Available)": calc["coverage_based_headcount"] - calc["active_employees"],
                "Status": "Sufficient" if calc["active_employees"] >= calc["coverage_based_headcount"] else "Shortage",
            },
            {
                "Dimension": "Recommended Headcount (with Buffer)",
                "Required": calc["recommended_headcount"],
                "Available": calc["active_employees"],
                "Gap (Required - Available)": calc["staffing_gap_agents"],
                "Status": "Sufficient" if calc["staffing_gap_agents"] <= 0 else "Shortage",
            },
            {
                "Dimension": "Monthly Productive Hours",
                "Required": calc["total_workload_hours"],
                "Available": calc["available_monthly_capacity_hours"],
                "Gap (Required - Available)": round(calc["total_workload_hours"] - calc["available_monthly_capacity_hours"], 2),
                "Status": "Surplus" if calc["capacity_gap_hours"] >= 0 else "Deficit",
            },
        ]
        if roster and roster.validation_summary_json:
            for d in roster.validation_summary_json.get("daily_coverage", []):
                if d.get("shortage_total", 0) > 0:
                    rows.append(
                        {
                            "Dimension": f"Daily Roster Shortage ({d['date']} {d['day_name']})",
                            "Required": d["total_required"],
                            "Available": d["total_scheduled"],
                            "Gap (Required - Available)": d["shortage_total"],
                            "Status": "Shortage",
                        }
                    )
        return {
            "key": report_key,
            "title": "Staffing Gap Report",
            "subtitle": "Headcount, capacity, and daily shift gap diagnostics",
            "rows": rows,
        }

    if report_key == "employee_utilization":
        by_emp: dict[int, list[ShiftAssignment]] = {}
        if roster:
            for a in roster.assignments:
                by_emp.setdefault(a.employee_id, []).append(a)
        rows = []
        eff_factor = 1.0 - (calc["shrinkage_pct"] / 100.0)
        for e in employees:
            e_assigns = by_emp.get(e.id, [])
            worked = sum(1 for a in e_assigns if a.assignment_type == "shift")
            offs = sum(1 for a in e_assigns if a.assignment_type == "off")
            leaves = sum(1 for a in e_assigns if a.assignment_type == "leave")
            sched_hrs = round(sum((a.shift.duration_hours if a.shift else 8.0) for a in e_assigns if a.assignment_type == "shift"), 2)
            prod_hrs = round(sched_hrs * eff_factor, 2)
            util_pct = round((sched_hrs / e.max_working_hours) * 100.0, 2) if e.max_working_hours > 0 else 0.0
            rows.append(
                {
                    "Employee ID": e.employee_code,
                    "Employee Name": e.full_name,
                    "Status": e.employment_status,
                    "Scheduled Shifts": worked,
                    "Weekly Offs": offs,
                    "Leave Days": leaves,
                    "Scheduled Hours": sched_hrs,
                    "Productive Hours (Net)": prod_hrs,
                    "Max Weekly Hours": e.max_working_hours,
                    "Utilization (%)": util_pct,
                }
            )
        return {
            "key": report_key,
            "title": "Employee Utilization Report",
            "subtitle": f"Shrinkage-adjusted utilization ({calc['shrinkage_pct']}% shrinkage)",
            "rows": rows,
        }

    if report_key == "monthly_capacity_planning":
        rows = []
        for s in shifts:
            rows.append(
                {
                    "Shift": f"{s.name} ({s.code})",
                    "Window": f"{s.start_time} - {s.end_time}",
                    "Min Required Agents / Day": s.min_required_agents,
                    "Weekly Shift Slots": s.min_required_agents * 7,
                    "Monthly Shift Hours Required": round(s.min_required_agents * s.duration_hours * 30, 2),
                }
            )
        rows.append(
            {
                "Shift": "MONTHLY AGGREGATE",
                "Window": "24x7 Continuous",
                "Min Required Agents / Day": sum(s.min_required_agents for s in shifts),
                "Weekly Shift Slots": sum(s.min_required_agents * 7 for s in shifts),
                "Monthly Shift Hours Required": calc["total_workload_hours"],
            }
        )
        return {
            "key": report_key,
            "title": "Monthly Capacity Planning Report",
            "subtitle": (
                f"Available Monthly Capacity: {calc['available_monthly_capacity_hours']}h vs "
                f"Workload: {calc['total_workload_hours']}h (Net: {calc['capacity_gap_hours']}h)"
            ),
            "rows": rows,
        }

    if report_key == "workforce_forecast":
        scenarios = db.query(ForecastScenario).order_by(ForecastScenario.id).all()
        rows = []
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
                current_headcount=calc["active_employees"],
            )
            rows.append(
                {
                    "Scenario": sc.name,
                    "Calls / Mo": sc.call_volume,
                    "Emails / Mo": sc.email_volume,
                    "Tickets / Mo": sc.ticket_volume,
                    "Growth (%/mo)": sc.monthly_growth_pct,
                    "Shrinkage (%)": sc.shrinkage_pct,
                    "Baseline Headcount": res["baseline_headcount"],
                    f"Month +{sc.horizon_months - 1} Headcount": res["final_headcount"],
                    "Additional Hires Needed": res["additional_hires_needed"],
                    "Final Workload (Hrs)": res["final_workload_hours"],
                }
            )
        return {
            "key": report_key,
            "title": "Workforce Forecast Report",
            "subtitle": "Scenario A/B/C/D and custom growth impact analysis",
            "rows": rows,
        }

    raise ValueError(f"Unknown report key: {report_key}")


def export_report_excel(dataset: dict[str, Any]) -> bytes:
    output = BytesIO()
    rows = dataset.get("rows", [])
    df = pd.DataFrame(rows) if rows else pd.DataFrame([{"Message": "No data available"}])

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Report", startrow=3)
        ws = writer.sheets["Report"]

        ws["A1"] = dataset["title"]
        ws["A1"].font = Font(size=14, bold=True, color="1E293B")
        ws["A2"] = dataset.get("subtitle", "")
        ws["A2"].font = Font(size=10, italic=True, color="475569")

        header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)

        for col_idx in range(1, len(df.columns) + 1):
            cell = ws.cell(row=4, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

            col_letter = get_column_letter(col_idx)
            max_len = max(
                len(str(df.columns[col_idx - 1])),
                *(len(str(v)) for v in df.iloc[:, col_idx - 1].tolist()),
            )
            ws.column_dimensions[col_letter].width = min(max_len + 5, 42)

        ws.freeze_panes = "A5"

    return output.getvalue()


def export_report_pdf(dataset: dict[str, Any]) -> bytes:
    output = BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f"<b>{dataset['title']}</b>", styles["Title"]),
        Paragraph(dataset.get("subtitle", ""), styles["Normal"]),
        Spacer(1, 6 * mm),
    ]

    rows = dataset.get("rows", [])
    if not rows:
        elements.append(Paragraph("No records available for the selected scope.", styles["Normal"]))
    else:
        headers = list(rows[0].keys())
        table_data = [headers] + [[str(r.get(h, "")) for h in headers] for r in rows]

        table = Table(table_data, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8),
                    ("FONTSIZE", (0, 1), (-1, -1), 7.5),
                    ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(table)

    doc.build(elements)
    return output.getvalue()
