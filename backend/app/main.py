from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import auth, calculator, config, dashboard, employees, enterprise, forecast, reports, roster
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.services.seed import seed_database

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="2.0.0",
    description="Enterprise 24x7 IT Service Desk Workforce Management, Erlang C Planning & OR-Tools Shift Rostering",
    lifespan=lifespan,
)

origins = settings.cors_origins_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials="*" not in origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

prefix = settings.API_V1_PREFIX
app.include_router(auth.router, prefix=prefix)
app.include_router(config.router, prefix=prefix)
app.include_router(employees.router, prefix=prefix)
app.include_router(calculator.router, prefix=prefix)
app.include_router(roster.router, prefix=prefix)
app.include_router(forecast.router, prefix=prefix)
app.include_router(dashboard.router, prefix=prefix)
app.include_router(reports.router, prefix=prefix)
app.include_router(enterprise.router, prefix=prefix)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": settings.APP_NAME}


# Optional unified deployment: serve built React SPA if STATIC_DIR is configured
if settings.STATIC_DIR:
    static_root = Path(settings.STATIC_DIR).resolve()
    assets_dir = static_root / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="API endpoint not found")
        candidate = static_root / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(static_root / "index.html")
