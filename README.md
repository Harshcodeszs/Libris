# Libris — Library Borrowing System

Libris is a web-based library borrowing and management system designed to simplify book inventory, borrowing requests, loan management, fine settlement, and staff administration.

The system supports three roles: Student, Librarian, and Superlibrarian.

## Development Status

**Current phase: preparing frontend–backend integration.**

| Module | Status |
|---|---|
| Frontend browser-local implementation | Implemented; some UI workflows still awaiting owner verification |
| Database Schema | Completed |
| PostgreSQL Stored Routines | Completed |
| Authentication API | Completed |
| Books API | Completed |
| Students API | Completed |
| Librarians API | Completed |
| Borrowing API | Completed |
| Fines API | Completed |
| Frontend–Backend Integration | Pending |
| End-to-End Testing | Pending |
| Production Deployment | Pending |

The backend APIs are completed and independently verified, including guarded local-database tests and owner API smoke tests. The React frontend is a separate browser-local implementation: its data and sign-in flows still use `localStorage`, not the FastAPI sessions or PostgreSQL database. Frontend integration, end-to-end testing, and production deployment remain pending.

## Technology Stack

### Frontend

- React 18
- Vite 6
- Tailwind CSS 3
- React Router 6

### Backend

- Python
- FastAPI
- SQLAlchemy
- Pydantic
- Psycopg

### Database

- PostgreSQL
- PL/pgSQL stored functions
- pgAdmin for local database management
- Neon PostgreSQL for planned cloud deployment

### Authentication and Security

- Argon2 password hashing
- JWT-based authentication
- HTTP-only session cookies
- Database-backed session management
- Role-based access control
- CSRF and Origin validation
- TOTP multi-factor authentication for staff
- Email verification and password recovery
- Resend delivery adapter (production delivery unverified)

### Development and Testing

- Git and GitHub
- Postman
- Pytest
- Vite

## System Architecture

```text
React/Vite frontend → browser-local operations and localStorage (current)
                   ⇢ FastAPI REST API (integration pending)
                     → routes, authorization and services
                     → SQLAlchemy + PostgreSQL routines
                     → PostgreSQL account, inventory and loan data
```

## Implemented Features

The roles and workflows below exist in the frontend and/or backend, but the frontend does **not** yet call the backend. Frontend workflows must be rechecked after integration; backend rules below describe the API, not a completed end-to-end system.

### Student

- Register and verify an account.
- Sign in and recover passwords.
- Browse and search the book catalog.
- View book details and availability.
- Submit and cancel borrowing requests.
- View current and historical loans.
- Monitor due dates and overdue charges.
- View recorded fines and settlement history.
- Manage personal profile and password.

### Librarian

- Monitor library operations through a dashboard.
- Manage book inventory.
- Approve or reject borrowing requests.
- Issue loans directly at the library counter.
- Process book returns.
- View student profiles and borrowing history.
- Issue Damaged and Lost fines subject to business rules.
- Record fine payments and waivers.

### Superlibrarian

- Access all librarian functionalities.
- Create and manage librarian accounts.
- Deactivate librarian accounts while preserving history.
- Monitor staff workload and system-wide operations.

## Borrowing Rules

- Each book record represents one physical copy.
- Book statuses include Available, Borrowed, Lost, and Damaged.
- Pending requests do not change book availability.
- Students may have a maximum of five pending and active loans combined.
- Pending requests do not automatically expire.
- The borrowing period is fixed at 14 days from approval or desk issuance.
- Due dates are calculated by the backend using Asia/Manila.
- Approving or issuing a copy automatically rejects competing pending requests.
- Students may cancel their own pending requests.
- Unpaid fines and active overdue loans block new borrowing.
- Outstanding fines do not prevent book returns.
- Books with pending requests or active loans cannot be removed.
- Historical borrowing records are preserved.

## Fine Management

- Overdue charges accumulate at PHP 5 per day per overdue item.
- Active overdue loans display estimated charges.
- Overdue charges continue accumulating until the book is returned.
- Returning an overdue book creates a recorded unpaid fine.
- Manual Overdue fine issuance is prohibited.
- Damaged and Lost fines may be manually issued by authorized staff.
- Linked Lost fines require a returned loan; standalone Lost fines require that the student has no active loans.
- Creating a manual fine does not resolve a loan or change a book's status.
- An existing Overdue fine linked to an active loan cannot be settled until the loan is returned.
- Only unpaid recorded fines can be paid or waived.
- Duplicate settlements are prohibited.
- Fine amounts and settlement history are preserved.
- Fine deletion and partial payments are not supported.

Payments are handled physically at the library counter. Library staff record payments in the system. No online payment gateway is included.

## Database

The PostgreSQL database consists of eight tables:

| Table | Purpose |
|---|---|
| account | Authentication credentials and account state |
| auth_token | Email verification and password recovery |
| auth_session | Session management and revocation |
| student | Student profiles |
| librarian | Staff profiles and roles |
| book | Physical book inventory |
| borrow | Borrowing requests and loan records |
| fine | Recorded fines and settlement history |

The schema in `docs/LBLMS_Neon_PostgreSQL_Schema.sql` defines seven tables; `backend/sql/auth_session.sql` adds the eighth, `auth_session`, for new local databases. `backend/sql/auth_session_idle_timeout.sql` is a migration for an **existing** session table, not a second step for a new database. Approved routines are in `backend/sql/routines/01_student.sql` through `05_fine.sql`. The backend service layer handles authorization, business rules, row locking, and transactions while reusing PostgreSQL routines.

## Getting Started

### Prerequisites

- Node.js and npm
- Python 3.11 or newer
- PostgreSQL
- Git

### Frontend Setup

From the project root:

```bash
npm install
npm run dev
```

Vite prints its local URL (normally):

```text
http://localhost:5173
```

### Backend Setup

Navigate to the backend directory:

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment (`.venv\Scripts\Activate.ps1` in PowerShell, `source .venv/bin/activate` on macOS/Linux), then, from `backend/`, install dependencies from `pyproject.toml`:

```bash
python -m pip install -e ".[test]"
```

Create a private, Git-ignored `backend/.env`: set `DATABASE_URL` (a `postgresql+psycopg` URL), `JWT_SECRET` (at least 32 characters), and `MFA_ENCRYPTION_KEY` (a valid Fernet key). `ALLOWED_ORIGIN` defaults to `http://localhost:5173`; `COOKIE_SECURE` defaults to false for local HTTP. Email uses a local in-memory sender by default (`EMAIL_PROVIDER=local`); Resend requires `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM`, and `EMAIL_LINK_BASE_URL`. Never use real credentials in tracked files.

After you create a **local** database, review and manually apply `docs/LBLMS_Neon_PostgreSQL_Schema.sql` to an empty database, then `backend/sql/auth_session.sql` and the five numbered scripts in `backend/sql/routines/` in order. Apply `backend/sql/auth_session_idle_timeout.sql` only to an older session table that lacks `last_activity_at`; database changes and external connections require owner approval.

If needed, provision the first Superlibrarian **only against a local database**, with the owner's approval: from `backend/`, run `python -m scripts.provision_superlibrarian --execute --email <email> --first-name <first> --last-name <last>`; the script prompts securely for a temporary password and refuses remote connections.

Start the backend:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

Never commit real credentials, environment files, session tokens, or private Postman environments.

## Project Structure

```text
Lblms/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── routes/
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── tests/
│   │   └── main.py
│   ├── postman/
│   ├── scripts/
│   ├── sql/
│   │   └── routines/
│   └── pyproject.toml
├── docs/
│   ├── LBLMS_Neon_PostgreSQL_Schema.sql
│   ├── FEATURE_TRACKER.md
│   └── Write/
├── postman/              # Private local environments are Git-ignored
├── public/
├── src/
│   ├── components/
│   ├── context/
│   ├── lib/
│   ├── pages/
│   │   ├── auth/
│   │   ├── student/
│   │   ├── librarian/
│   │   └── super/
│   ├── App.jsx
│   ├── main.jsx
│   └── index.css
├── tests/                # Frontend Node tests
├── wireframes/
├── .gitignore
├── index.html
├── package.json
├── package-lock.json
└── README.md
```

## Testing

| Verification | Result |
|---|---|
| Backend guarded test suite | 442 passed |
| Backend offline test suite | 372 passed, 70 skipped |
| Frontend test suite | 42 passed |
| Frontend production build | Passed |
| Manual API smoke testing | Passed |

The guarded result is from the previously verified local `Libris_Test` run, not a production test. It requires an explicitly configured `LBLMS_TEST_DATABASE_URL` pointing to local `127.0.0.1`/`Libris_Test`; the test guard checks database identity and schema before writing synthetic records. Do not run against a live or shared database. Backend commands, from `backend/` after installing the test extra:

```bash
python -m pytest -q
python -m pytest -q --run-db-integration  # only with an approved local Libris_Test URL
```

Frontend commands, from the repository root:

```bash
node --test tests/*.test.mjs
npm run build
```

## Frontend Scripts

| Command | Description |
|---|---|
| npm run dev | Start the development server |
| npm run build | Generate a production build |
| npm run preview | Preview the production build |
| node --test tests/*.test.mjs | Run the frontend Node tests from the project root |

## Planned Deployment

| Component | Platform |
|---|---|
| Frontend | Vercel |
| Backend | Render |
| Database | Neon PostgreSQL |
| Email Delivery | Resend |

Production deployment and live email delivery have not yet been verified.

## Known Limitations

- The frontend currently uses localStorage-based domain operations.
- Frontend authentication is not yet connected to backend sessions.
- Active-loan lost-copy resolution remains deferred.
- Manual fine issuer attribution is not stored.
- Legacy overdue fine records may cause estimate discrepancies.
- Multiple manual Damaged or Lost charges are permitted.
- Partial fine payments are not supported.
- Production security and end-to-end behavior require further verification.
- The local email sender does not deliver messages; production Resend delivery is unverified.

## Development Roadmap

- [x] System planning and documentation
- [x] UI design and wireframes
- [x] Browser-local frontend implementation
- [ ] Remaining frontend UI verification
- [x] Database implementation
- [x] PostgreSQL stored routines
- [x] Backend foundation
- [x] Authentication and session management
- [x] Read APIs
- [x] Write APIs
- [x] Automated backend testing
- [x] Manual API testing
- [ ] Frontend–backend integration
- [ ] Deferred business-rule improvements
- [ ] End-to-end testing
- [ ] Production deployment

## Project Status

Libris is under active development. The frontend and backend API implementation milestones are complete, but the system is not yet production-ready.

The next major milestone is integrating the React frontend with the FastAPI backend and PostgreSQL database.
