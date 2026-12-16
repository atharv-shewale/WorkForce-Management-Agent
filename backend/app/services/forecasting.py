from typing import Any

from app.services.calculator import ChannelInput, compute_workforce_metrics


def run_forecast_projection(
    *,
    name: str,
    call_volume: int,
    email_volume: int,
    ticket_volume: int,
    call_aht: float,
    email_aht: float,
    ticket_aht: float,
    monthly_growth_pct: float,
    shrinkage_pct: float,
    working_days_per_week: int,
    weekend_workload_pct: float,
    horizon_months: int,
    current_headcount: int,
    weekly_working_hours: float = 40.0,
    num_shifts: int = 3,
    required_agents_per_shift: int = 2,
) -> dict[str, Any]:
    monthly_projections = []
    growth_factor = 1.0 + (monthly_growth_pct / 100.0)

    for m in range(horizon_months):
        mult = growth_factor ** m
        c_vol = round(call_volume * mult)
        e_vol = round(email_volume * mult)
        t_vol = round(ticket_volume * mult)

        metrics = compute_workforce_metrics(
            [
                ChannelInput("calls", "Incoming Calls", c_vol, call_aht),
                ChannelInput("emails", "Emails", e_vol, email_aht),
                ChannelInput("tickets", "Tickets", t_vol, ticket_aht),
            ],
            weekly_working_hours=weekly_working_hours,
            weekly_working_days=working_days_per_week,
            num_shifts=num_shifts,
            shrinkage_pct=shrinkage_pct,
            required_agents_per_shift=required_agents_per_shift,
            active_employees_count=current_headcount,
        )

        # Shift-wise demand estimate (Morning 45%, Evening 35%, Night 20% of total workload)
        total_wl = metrics["total_workload_hours"]
        weekend_hours = round(total_wl * (weekend_workload_pct / 100.0), 2)
        weekday_hours = round(total_wl - weekend_hours, 2)

        monthly_projections.append(
            {
                "month_index": m + 1,
                "month_label": f"Month +{m}" if m > 0 else "Baseline",
                "call_volume": c_vol,
                "email_volume": e_vol,
                "ticket_volume": t_vol,
                "total_volume": c_vol + e_vol + t_vol,
                "total_workload_hours": total_wl,
                "weekday_workload_hours": weekday_hours,
                "weekend_workload_hours": weekend_hours,
                "productive_capacity_per_agent": metrics["productive_capacity_per_agent"],
                "workload_headcount": metrics["workload_based_headcount"],
                "coverage_headcount": metrics["coverage_based_headcount"],
                "recommended_headcount": metrics["recommended_headcount"],
                "additional_employees_required": max(0, metrics["recommended_headcount"] - current_headcount),
                "capacity_gap_hours": metrics["capacity_gap_hours"],
                "shift_demand": {
                    "Morning": round(total_wl * 0.45, 2),
                    "Evening": round(total_wl * 0.35, 2),
                    "Night": round(total_wl * 0.20, 2),
                },
            }
        )

    baseline = monthly_projections[0]
    final_month = monthly_projections[-1]
    return {
        "scenario_name": name,
        "baseline_headcount": baseline["recommended_headcount"],
        "final_headcount": final_month["recommended_headcount"],
        "additional_hires_needed": final_month["additional_employees_required"],
        "final_workload_hours": final_month["total_workload_hours"],
        "final_capacity_gap_hours": final_month["capacity_gap_hours"],
        "projections": monthly_projections,
    }
