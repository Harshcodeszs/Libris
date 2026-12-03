# Phase 5 — Librarians Integration

## Status

**Implemented and manually verified**

Final guarded database verification pending.

## Objective

Connect Superlibrarian account management to the FastAPI backend and PostgreSQL database while preserving existing authentication and account security rules.

## Architecture

```text
ManageLibrarians.jsx
        ↓
librarianRequests.js
        ↓
apiClient.js
        ↓
FastAPI Librarians API
        ↓
PostgreSQL Database
```

## Implemented Features

- Backend-connected Librarian directory.
- Server-side search and pagination.
- Active-account and loaded-account summaries.
- Librarian account creation.
- Librarian information updates.
- Administrative password replacement.
- Account deactivation.
- Duplicate submission prevention.
- Stale-response protection.
- Server validation and error handling.
- Refresh-only recovery after successful writes.
- Superlibrarian account protection.

## API Integration

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/librarians` | List Librarians |
| GET | `/librarians/{librarian_id}` | View Librarian details |
| POST | `/librarians` | Create Librarian |
| PUT | `/librarians/{librarian_id}` | Update Librarian |
| DELETE | `/librarians/{librarian_id}` | Deactivate Librarian |

## Main Files

| File | Purpose |
|---|---|
| `src/lib/librarianRequests.js` | Librarians API requests |
| `src/pages/super/ManageLibrarians.jsx` | Account management |
| `src/components/layout/AppShell.jsx` | Integration notices |
| `src/App.jsx` | Integrated management route |
| `tests/librarianRequests.test.mjs` | API contract tests |
| `tests/librarianScreens.test.mjs` | Screen integration tests |

## Security and Business Rules

- Superlibrarian-only account management.
- Full authenticated and MFA-verified sessions required.
- Mandatory first-time password change.
- MFA enrollment for new Librarians.
- Existing MFA preserved during administrative password replacement.
- Session revocation after email or password changes.
- Session revocation upon deactivation.
- Reserved Superlibrarian account protected.
- Deactivation instead of permanent deletion.
- Historical records preserved by backend design.
- No localStorage data mixing.
- No backend business-rule or database schema changes.

## Automated Verification

| Test | Result |
|---|---|
| Frontend tests | 106/106 passed |
| Backend offline tests | 372 passed, 70 skipped |
| Full guarded backend tests | Pending |
| Production build | Passed |
| Git diff validation | Passed |

## Manual Verification

- [x] Librarian directory and search.
- [x] Account creation and validation.
- [x] Duplicate email rejection.
- [x] Password confirmation validation.
- [x] Mandatory first-time password change.
- [x] MFA enrollment and verification.
- [x] Librarian information updates.
- [x] Session revocation after email changes.
- [x] Administrative password replacement.
- [x] Existing MFA preservation.
- [x] Account deactivation.
- [x] Deactivated account sign-in rejection.
- [x] Role-based access restrictions.
- [x] Existing Books and Students functionality.
- [x] Remaining domain route protection.

**Total: 33/33 manual browser checks passed.**

## Limitations

- Deactivated accounts cannot be reactivated through the current API.
- Directory displays active regular Librarians only.
- Staff personal profile editing remains unsupported.
- Historical-record preservation requires guarded database verification.
- Network failure and refresh-recovery behavior rely on automated coverage.
- Legacy Librarian helpers remain until Phase 9.
- One upstream test-client deprecation warning remains.
- Production HTTPS and live email delivery remain unverified.

## Next Phase

**Phase 6 — Borrowing Integration**

Connect Student borrowing requests and staff loan management, including approval, rejection, cancellation, desk issuance, returns, and automatic overdue fine assessment.