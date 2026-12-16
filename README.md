# OpsPulse WFM — 24×7 IT Service Desk Workforce Management & Shift Rostering System

Production-ready Workforce Management (WFM) platform for 24×7 IT Service Desk operations with 4-pillar manpower calculations, Erlang C/A voice queueing, async email/ticket backlog ageing, Google OR-Tools CP-SAT constraint-based shift rostering, live DB Command Centre, ITSM lifecycle tracking, financial planning, 8-lever What-If intelligence, and Excel/PDF reporting.

## Quick Start (Local Development)

1. **Backend**:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
2. **Frontend**:
```powershell
cd frontend
npm install
npm run dev
```
- Frontend: `http://127.0.0.1:5173`
- Backend API Docs: `http://127.0.0.1:8000/docs`
- Initial Setup Login: `admin` / `Admin@123` (or `BOOTSTRAP_ADMIN_PASSWORD` env var)

## Cloud Deployment

### Option 1: Render Blueprint (Recommended — 1-Click Full Stack)
This repository includes [`render.yaml`](render.yaml) which provisions:
- **Managed PostgreSQL** (`wfm-postgres`)
- **FastAPI + OR-Tools Backend** (`wfm-backend`, runs `alembic upgrade head` automatically)
- **React Static Frontend** (`wfm-frontend`, wired to `wfm-backend` via `VITE_API_URL`)

Steps:
1. Log in to [Render](https://dashboard.render.com) → **New +** → **Blueprint**
2. Connect `atharv-shewale/WorkForce-Management-Agent`
3. Click **Apply** to deploy PostgreSQL + Backend + Frontend.

### Option 2: Vercel (Frontend) + Railway / Render (Backend)
- **Backend**: Deploy `backend/` using `backend/Dockerfile` or `pip install -r requirements.txt` + `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT` with `DATABASE_URL`, `JWT_SECRET_KEY`, and `CORS_ORIGINS` set.
- **Frontend**: Deploy `frontend/` to Vercel (SPA rewrites included in `frontend/vercel.json`) with environment variable `VITE_API_URL=https://<your-backend-domain>`.

### Option 3: Docker Compose (Self-Hosted / VPS)
```bash
docker compose up --build -d
```

## CI / Automated Tests
GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs backend `alembic upgrade head` + `pytest -v` and frontend `npm ci && npm run build` on every push to `main`.

Run locally:
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```
