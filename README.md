# Careerly — Job Application & Interview Management

A full stack career search workspace. Track applications by stage, search and sort opportunities, and schedule interviews with notes and meeting details.

## Stack

- **Frontend:** HTML, CSS, JavaScript (no build step or frontend dependencies)
- **Backend:** FastAPI, Pydantic, MySQL

## Run locally

In one terminal:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  
pip install -r requirements.txt
export MYSQL_HOST=localhost
export MYSQL_PORT=3306
export MYSQL_USER=root
export MYSQL_PASSWORD=your_password
export MYSQL_DATABASE=careerly
uvicorn main:app --reload
```

Create the `careerly` database in MySQL before starting the API. The tables are created automatically on first start. Configure the connection with the `MYSQL_*` environment variables shown above. The API and interactive API docs are at `http://localhost:8000` and `http://localhost:8000/docs`.

In another terminal, serve the frontend directory (for example, `python -m http.server 5500 --directory frontend`) and open `http://localhost:5500`. The frontend connects to `http://localhost:8000/api` by default. To point it at a different API, set `localStorage.careerly_api` in the browser before reloading.

## API overview

- `GET /api/dashboard` — summary counts, recent opportunities, upcoming interviews
- `GET|POST /api/applications` — list with `status`, `q`, `sort` filters; create
- `GET|PATCH|DELETE /api/applications/{id}` — inspect, update, remove
- `GET|POST /api/interviews` — list (optionally `upcoming=true`) and schedule
- `PATCH|DELETE /api/interviews/{id}` — update outcome/notes or remove
- `GET /api/health` — liveness check

Applications cascade-delete their interviews. Creating an interview moves its application into the Interview stage. This starter is intended for local, single-user use; add authentication and restrict CORS before exposing it to a network.
