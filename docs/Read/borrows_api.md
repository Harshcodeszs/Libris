# Libris – Borrowing Read API

## 1. Overview

Provides authenticated access to borrowing records using FastAPI and existing PostgreSQL stored routines.

## 2. API Endpoints

| Method | Endpoint | Access |
|---|---|---|
| GET | /borrows/mine | Student — own records |
| GET | /borrows | Librarian, Superlibrarian |
| GET | /borrows/{borrow_id} | Staff or Student owner |

## 3. Features

- Student-owned borrowing history
- Staff borrowing directory and individual record retrieval
- Search, status filtering, and pagination
- Staff-only student ID filtering
- Stable request-date and borrowing-ID ordering
- Historical Book and Librarian references after soft deletion

## 4. Borrowing Statuses

| Status | Description |
|---|---|
| pending | Awaiting approval |
| active | Active loan |
| returned | Returned loan |
| cancelled | Cancelled request |
| rejected | Declined request |

## 5. Response Contract

Borrowing IDs, status, request and lifecycle dates, rejection reason, and related Book, Student, and Librarian information. Nullable dates and processor references are supported. Student email is restricted to Staff responses.

List responses contain items, total, limit, and offset. Default limit: 20; maximum: 100.

## 6. Security

- Full authenticated session required
- Role-based access control
- Student ownership enforced
- Cross-student detail access returns 404
- Sensitive account and session fields excluded

## 7. PostgreSQL Stored Routines

- get_borrows()
- get_student_borrows(integer)
- get_borrow(integer)

Existing routines are reused without modification.

## 8. Response Codes

| Code | Description |
|---|---|
| 200 | Successful retrieval |
| 401 | Unauthenticated or invalid session |
| 403 | Insufficient permissions or incomplete session |
| 404 | Record not found or not owned by Student |
| 422 | Invalid request parameters |

## 9. Implementation Files

- backend/app/api/routes/borrows.py
- backend/app/schemas/borrow.py
- backend/app/main.py
- backend/app/tests/test_borrow_read_api.py
- backend/app/tests/test_borrow_read_api_integration.py
- docs/FEATURE_TRACKER.md

## 10. Testing Checklist

- [x] Authentication and role restrictions
- [x] Student ownership and cross-account isolation
- [x] All five borrowing statuses
- [x] Search, filtering, and pagination
- [x] Historical soft-deleted references
- [x] Guarded PostgreSQL integration
- [x] Existing API regression tests
- [x] Synthetic-record cleanup
- [x] Manual smoke testing (user confirmed)

## 11. Testing Results

| Test | Result |
|---|---|
| Full guarded suite | 201 passed |
| Offline suite | 175 passed |
| Guarded tests skipped offline | 26 |
| Failed tests | 0 |
| Remaining synthetic integration-test records | 0 |
| Upstream deprecation warnings | 1 per suite |

Automated database: Libris_Test. Manual testing: Libris.

## 12. Current Status

Implementation and automated/manual testing completed. Feature tracker completion and final commit remain to be confirmed.

No schema, stored routine, frontend, or .env changes were reported.

## 13. Limitations and Remaining Work

- Related names and titles reflect current values, not historical snapshots.
- Fines and overdue estimates remain separate.
- Borrowing write operations and frontend integration are pending.
- Production verification remains pending.
- A manually created test borrowing record remains in local Libris unless removed separately.

## 14. Next Module

Fines Read API.

Suggested commit: `feat(borrows): implement authenticated borrowing read APIs`
