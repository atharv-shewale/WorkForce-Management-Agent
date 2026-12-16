from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.wfm import User
from app.services.reports import (
    REPORT_CATALOG,
    build_report_dataset,
    export_report_excel,
    export_report_pdf,
)

router = APIRouter(prefix="/reports", tags=["Reports & Exports"])


@router.get("/catalog")
def get_report_catalog(_: User = Depends(get_current_user)):
    return REPORT_CATALOG


@router.get("/{report_key}/preview")
def preview_report(
    report_key: str,
    roster_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    try:
        return build_report_dataset(db, report_key, roster_id=roster_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{report_key}/download")
def download_report(
    report_key: str,
    format: str = "excel",
    roster_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    try:
        dataset = build_report_dataset(db, report_key, roster_id=roster_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if format.lower() == "pdf":
        content = export_report_pdf(dataset)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={report_key}.pdf"},
        )

    content = export_report_excel(dataset)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={report_key}.xlsx"},
    )
