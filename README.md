# TheHealthApp

## Multilingual Preventive Health Platform

TheHealthApp is a scalable, modular, multilingual preventive health platform designed to improve accessibility to health risk awareness across diverse populations. The system enables users to perform structured self-assessments and receive interpretable insights through a technology-driven interface.

The platform integrates a modern full-stack architecture combining FastAPI, React, and a modular machine learning layer to deliver real-time, accessible health insights.

---

## Vision

To build a globally accessible preventive healthcare platform that delivers clear, actionable, and language-inclusive health insights, empowering users to make informed lifestyle decisions regardless of geography or language barriers.

---

## Current Product Scope (Milestone 2 – Deployable MVP)

The current release focuses on delivering a fully functional Minimum Viable Product (MVP) with:

- End-to-end user flow (consent → input → result)
- Stable local deployment environment
- Core health risk workflow (initial version)
- Basic CI validation for code reliability

This milestone prioritizes system stability, usability, and integration over feature breadth.

---

## Key Capabilities

### Authentication and Security

- JWT-based authentication (access and refresh tokens)
- Secure login, signup, and logout workflows
- Token lifecycle management

### Multilingual Interface

- Language support: English, Hindi, Arabic
- Real-time UI translation using i18next
- Designed for future localization scalability

### Health Risk Assessment (MVP)

- Structured questionnaire-based input
- Backend-driven risk evaluation logic (initial version)
- Expandable architecture for machine learning-based predictions

### Modular System Architecture

- Decoupled frontend, backend, and ML services
- API-driven communication
- Scalable for future microservice expansion

### Local Deployment (Docker-enabled)

- MongoDB containerized using Docker
- Reproducible development environment
- Simplified onboarding for contributors

### CI/CD (Current Implementation)

- GitHub Actions-based CI workflow
- Automated linting, testing, and build validation
- Foundation for future deployment pipelines

---

## System Architecture Overview

```
Frontend (React)  ->  Backend (FastAPI)  ->  Database (MongoDB)
↓
ML Service (Planned)
```

---

## Technology Stack

### Frontend

| Tool | Purpose |
|------|---------|
| React (Vite) | SPA framework |
| Tailwind + ShadCN/UI | Styling and components |
| i18next | Internationalization |
| Axios | API communication |
| React Router DOM | Navigation |
| Context API | Global state management |

### Backend

| Tool | Purpose |
|------|---------|
| FastAPI (Python 3.11) | Backend API |
| MongoDB 7 | Database |
| Beanie ODM | Data modeling |
| Pydantic v2 | Validation |
| SlowAPI | Rate limiting |
| JWT | Authentication |
| Uvicorn | Server runtime |

### Machine Learning Layer (Planned)

- Risk prediction models (Framingham-based and extended)
- Modular service architecture for ML integration
- API-driven inference system

---

## Getting Started

### Prerequisites

- **Node.js** 20.19+ or 22.12+, with npm (required by Vite 7)
- **Python** 3.11+
- **Docker** (for MongoDB) or MongoDB 7+ installed locally
- **Git**

### Quick Start (One-Time Setup)

Run the block for your shell from the folder where you want the project.

**macOS / Linux (Bash or Zsh):**

```bash
# 1. Clone the repository
git clone https://github.com/oss-slu/TheHealthApp.git
cd TheHealthApp

# 2. Start MongoDB (Docker - recommended)
docker run --name tha-mongo -p 27017:27017 -d mongo:7

# 3. Set up the backend (.env.example is pre-configured for local development)
cd backend
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd ..

# 4. Set up the frontend
cd frontend
cp .env.example .env
npm install
cd ..
```

**Windows (PowerShell):**

```powershell
# 1. Clone the repository
git clone https://github.com/oss-slu/TheHealthApp.git
cd TheHealthApp

# 2. Start MongoDB (Docker - recommended)
docker run --name tha-mongo -p 27017:27017 -d mongo:7

# 3. Set up the backend (.env.example is pre-configured for local development)
cd backend
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..

# 4. Set up the frontend
cd frontend
Copy-Item .env.example .env
npm install
cd ..
```

If `Activate.ps1` is blocked, see [Setup failures](#setup-failures-environment-and-dependencies).

### Running the Application

Use two terminals, both starting from the repository root.

**Terminal 1 - Backend**

macOS / Linux:

```bash
cd backend
source .venv/bin/activate
PYTHONPATH=$(pwd) uvicorn src.main:app --reload --port 8000
```

Windows (PowerShell):

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = (Get-Location).Path
uvicorn src.main:app --reload --port 8000
```

**Terminal 2 - Frontend** (same on every shell):

```bash
cd frontend
npm run dev
```

### Access Points

| Service | URL | Description |
|---------|-----|-------------|
| Frontend | [http://localhost:5173](http://localhost:5173) | React application |
| Backend API | [http://localhost:8000/api/v1](http://localhost:8000/api/v1) | FastAPI REST API |
| API Docs | [http://localhost:8000/docs](http://localhost:8000/docs) | Swagger UI |
| Health Check | [http://localhost:8000/healthz](http://localhost:8000/healthz) | Backend health status |

### Environment Variables

#### Backend (`backend/.env`)

| Variable | Description | Default |
|----------|-------------|---------|
| `MONGO_URL` | MongoDB connection string | `mongodb://localhost:27017` |
| `MONGO_DB_NAME` | Database name | `healthapp` |
| `JWT_ACCESS_SECRET` | Access token secret | `dev-access-secret-...` |
| `JWT_REFRESH_SECRET` | Refresh token secret | `dev-refresh-secret-...` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token TTL | `15` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh token TTL | `7` |
| `ALLOWED_ORIGINS` | CORS allowed origins (comma-separated); see `backend/.env.example` | Vite `:5173`/`:5174`, `127.0.0.1`, Docker UI `:3000` |

#### Frontend (`frontend/.env`)

| Variable | Description | Default |
|----------|-------------|---------|
| `VITE_API_BASE_URL` | Backend API base URL | `http://localhost:8000/api/v1` |
| `VITE_ML_API_URL` | ML service URL (optional) | `http://localhost:8001/predict` |

### Docker Compose (Alternative)

For running MongoDB with authentication:

macOS / Linux:

```bash
# Set MongoDB password and start services
MONGO_INITDB_ROOT_PASSWORD=your-secret-password docker-compose up -d db
```

Windows (PowerShell):

```powershell
# Set MongoDB password and start services
$env:MONGO_INITDB_ROOT_PASSWORD = "your-secret-password"
docker-compose up -d db
```

Then update `backend/.env` to use the authenticated connection:

```
MONGO_URL=mongodb://userh:your-secret-password@localhost:27017
```

### Smoke Validation Flow

After setup, with both servers running, check these four areas in order at [http://localhost:5173](http://localhost:5173):

1. **Authentication**
   - Go to `/auth/signup` and create an account. You should be signed in and taken to the consent page.
   - Log out from the header, then sign in again at `/auth/login`.
2. **Consent and onboarding**
   - On a new account, the consent page appears before any health page. Accept it.
   - You are taken to the health questionnaire. Complete and submit it; you should land on the dashboard.
3. **Navigation**
   - Use the header links to open Dashboard, Health Summary, Health timeline, Risk Assessment and Settings.
   - Narrow the window below the tablet width and repeat with the menu button.
   - Switch the language from the header menu and confirm the page text changes.
4. **Health flow**
   - On the dashboard, confirm the health snapshot, health tools and recent activity sections load without error messages.
   - Open **Framingham Risk Assessment**, submit it, and confirm a result is shown.
   - Open **Health timeline** and confirm the questionnaire appears in your activity.

### Troubleshooting

#### Setup failures (environment and dependencies)

These happen before the app starts: installing, activating or launching.

| Symptom | Probable cause | Resolution |
|---------|----------------|------------|
| `Activate.ps1 cannot be loaded because running scripts is disabled` | PowerShell execution policy | Run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`, then activate the virtual environment again |
| `npm: command not found` / `npm is not recognized` | Node.js not installed or not on `PATH` | Install Node.js 20.19+ (or 22.12+) and open a new terminal |
| `Vite requires Node.js version 20.19+ or 22.12+` | Node.js is too old | Upgrade Node.js, then delete `frontend/node_modules` and run `npm install` again |
| `python3: command not found` (macOS/Linux) / `python is not recognized` (Windows) | Python not installed or not on `PATH` | Install Python 3.11+ and open a new terminal; on Windows, tick "Add python.exe to PATH" in the installer |
| `ModuleNotFoundError: No module named 'src'` | `PYTHONPATH` not set | Start uvicorn from `backend/` with `PYTHONPATH` set as shown in [Running the Application](#running-the-application) |
| `ModuleNotFoundError` for a package such as `fastapi` | Virtual environment not active, or dependencies not installed | Activate `.venv` and run `pip install -r requirements.txt` |
| Port `8000` or `5173` already in use | Another process is using the port | Stop the other process, or use another port. If you move the backend, update `VITE_API_BASE_URL` in `frontend/.env` and restart `npm run dev` |

#### Application failures (runtime and connectivity)

These happen once both servers have started.

| Symptom | Probable cause | Resolution |
|---------|----------------|------------|
| Backend fails at startup with `ServerSelectionTimeoutError` or `Connection refused` on port 27017 | MongoDB is not running | Check Docker is running and `docker ps` lists `tha-mongo`; start it with `docker start tha-mongo` |
| `Network Error` or a CORS error in the browser console | Frontend origin not allowed by the backend | Make sure `ALLOWED_ORIGINS` in `backend/.env` includes the frontend origin (for example `http://localhost:5173`), then restart the backend |
| Frontend cannot reach the backend | Wrong API URL | Check `VITE_API_BASE_URL` in `frontend/.env` matches the backend (default `http://localhost:8000/api/v1`) and restart `npm run dev` |
| Signed out unexpectedly, or `401 Unauthorized` on every request | Session expired, or JWT secrets changed since you signed in | Sign in again. If it keeps happening, check `JWT_ACCESS_SECRET` and `JWT_REFRESH_SECRET` in `backend/.env` have not changed between restarts |
| Health pages always redirect to the consent page | Consent not recorded for the current policy version | Accept the consent page again |
| `500 Internal Server Error` from an API request | Server-side error | Read the traceback in the backend terminal; you can retry the request from Swagger UI at `http://localhost:8000/docs` |

---

## Development Workflow

### Branch Strategy

```
main        → Stable release
develop     → Integration branch
feature/*   → Feature development
fix/*       → Bug fixes
ci/*        → CI/CD updates
```

### Commit Convention

```
feat: add risk calculation
fix: resolve API issue
ci: add GitHub Actions workflow
docs: update README
```

---

## CI/CD Strategy (Current State)

CI is implemented using GitHub Actions and runs on:

- Pull requests
- Push to `main` and `develop` branches

### Current Checks

- Lint validation
- Test execution
- Build verification

### Planned Enhancements

- Docker image builds
- Deployment pipelines
- Environment-based releases

---

## Roadmap

### Completed

- Frontend–backend integration
- Authentication system
- Multilingual UI
- MVP health risk workflow

### In Progress

- ML model integration
- CI/CD expansion
- Error handling improvements

### Planned

- Advanced health analytics
- Accessibility improvements
- RTL language support
- Cloud deployment
- Contributor onboarding enhancements

---

## Contribution Guidelines

### Workflow

```bash
git checkout -b feat/your-feature
git commit -m "feat: description"
git push origin feat/your-feature
```

- All changes must go through pull requests
- CI must pass before merging
- Code review is required

---

## Issue Labels

| Label | Meaning |
|-------|---------|
| feature | New functionality |
| bug | Defect or issue |
| enhancement | Improvement |
| documentation | Documentation updates |
| devops | CI/CD or infrastructure |
| help wanted | Open for contribution |

---

## License

This project is licensed under the [MIT License](LICENSE).

Copyright (c) 2026 OSS SLU – TheHealthApp Team.

---

## Contact

Project Lead: Munazzah Rakhangi
Email: [munazzahrizwan.rakhangi@slu.edu](mailto:munazzahrizwan.rakhangi@slu.edu)

