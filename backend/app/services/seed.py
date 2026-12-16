import os
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.wfm import (
    AhtConfiguration,
    DemandIntervalProfile,
    FinancialConfig,
    OperationalConfig,
    SeasonalFactor,
    Shift,
    ShrinkageConfiguration,
    Skill,
    User,
    WorkloadVolume,
)
from app.services.demand import build_default_interval_weights


DEFAULT_SKILLS = [
    ("VOICE", "Voice / Call Support", "voice", "Inbound & outbound voice call handling"),
    ("EMAIL", "Email Support", "email", "Customer and enterprise email triage & resolution"),
    ("TICKET", "Ticket Management", "ticket", "ITSM incident & service ticket lifecycle"),
    ("INCIDENT", "Incident Management", "cross", "Major incident triage and restoration"),
    ("SERVICE_REQ", "Service Request Management", "cross", "Standard IT fulfillment & access requests"),
    ("TECH_TROUBLE", "Technical Troubleshooting", "cross", "L1/L2 OS, network, and application diagnostics"),
    ("ESCALATION", "Escalation Management", "cross", "SLA breach prevention & L2/L3 coordination"),
]


def seed_database(db: Session) -> None:
    """
    Initialize only system reference configuration, shift definitions, skill catalog,
    and the bootstrap Super Admin account. Zero mock employees, tickets, rosters, or
    simulated historical records are created.
    """
    if db.query(Shift).count() == 0:
        db.add_all(
            [
                Shift(code="M", name="Morning", start_time="06:00", end_time="14:00", duration_hours=8.0, min_required_agents=2, color_hex="#2563eb", sort_order=1),
                Shift(code="E", name="Evening", start_time="14:00", end_time="22:00", duration_hours=8.0, min_required_agents=2, color_hex="#d97706", sort_order=2),
                Shift(code="N", name="Night", start_time="22:00", end_time="06:00", duration_hours=8.0, min_required_agents=2, color_hex="#7c3aed", sort_order=3),
            ]
        )

    if db.query(Skill).count() == 0:
        for code, name, channel, desc in DEFAULT_SKILLS:
            db.add(Skill(code=code, name=name, channel=channel, description=desc))

    if db.query(OperationalConfig).count() == 0:
        db.add(OperationalConfig(is_active=True))

    if db.query(WorkloadVolume).count() == 0:
        db.add_all(
            [
                WorkloadVolume(channel="calls", display_name="Incoming Calls", monthly_volume=2000, weekend_workload_pct=18.0),
                WorkloadVolume(channel="emails", display_name="Emails", monthly_volume=4000, weekend_workload_pct=20.0),
                WorkloadVolume(channel="tickets", display_name="Tickets", monthly_volume=4000, weekend_workload_pct=22.0),
            ]
        )

    if db.query(AhtConfiguration).count() == 0:
        db.add_all(
            [
                AhtConfiguration(channel="calls", aht_minutes=7.0, target_sla_seconds=20, target_sla_pct=80.0, max_occupancy_pct=85.0),
                AhtConfiguration(channel="emails", aht_minutes=7.0, target_sla_seconds=14400, target_sla_pct=90.0, max_occupancy_pct=85.0),
                AhtConfiguration(channel="tickets", aht_minutes=10.0, target_sla_seconds=14400, target_sla_pct=90.0, max_occupancy_pct=85.0),
            ]
        )

    if db.query(ShrinkageConfiguration).count() == 0:
        db.add(
            ShrinkageConfiguration(
                name="Default 24x7 IT Service Desk Shrinkage",
                total_shrinkage_pct=30.0,
                planned_leave_pct=10.0,
                breaks_pct=10.0,
                training_meetings_pct=5.0,
                unplanned_absence_pct=5.0,
                is_active=True,
            )
        )

    if db.query(FinancialConfig).count() == 0:
        db.add(FinancialConfig(is_active=True))

    if db.query(User).count() == 0:
        admin_pw = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "Admin@123")
        db.add(
            User(
                username="admin",
                email="admin@servicedesk.local",
                full_name="System Administrator",
                hashed_password=hash_password(admin_pw),
                role="Super Admin",
            )
        )

    if db.query(DemandIntervalProfile).count() == 0:
        for mins in (60, 30):
            base_w = build_default_interval_weights(mins)
            for dtype in ("weekday", "weekend"):
                factor = 0.85 if dtype == "weekend" else 1.0
                for w in base_w:
                    db.add(
                        DemandIntervalProfile(
                            interval_minutes=mins,
                            interval_index=w["interval_index"],
                            day_type=dtype,
                            call_weight=round(w["call_weight"] * factor, 5),
                            email_weight=round(w["email_weight"] * factor, 5),
                            ticket_weight=round(w["ticket_weight"] * factor, 5),
                        )
                    )

    if db.query(SeasonalFactor).count() == 0:
        for m_num in range(1, 13):
            db.add(SeasonalFactor(month_number=m_num, label=f"Month {m_num}", multiplier=1.0))

    db.commit()
