# Phase 6 — Borrowing integration (Completed)

## Scope

Student catalog requests and owned borrowing history, staff request review and desk loans/returns, exact-copy borrower details, and itemized Student borrowing history use the existing authenticated Borrowing API. Only `GET /borrows` gains a Staff-only `book_id` filter. No write endpoint, borrowing rule, schema, or legacy browser helper changed. Due dates are assigned by the server; overdue fines remain assessed by the backend on return. Fine amounts and the Fines UI stay gated for Phase 7. Other domain routes remain gated.

After a confirmed write the UI refreshes relevant Borrowing and/or book availability reads. A failed refresh offers a read-only retry. A network-uncertain write closes its dialog and refreshes instead of inviting a repeat write. Loaded-only figures are labeled as such; API totals identify matching records. Long lists and desk selectors use bounded pagination.

## Automated checks

- Frontend: `node --test --test-concurrency=1 --test-reporter=spec tests/*.test.mjs` — **113 passed**.
- Frontend: `npm run build` — **passed**.
- Backend offline: `python -m pytest -q` — **375 passed, 70 database-guarded skipped**, one upstream test-client deprecation warning.
- Guarded `Libris_Test`: read-only URL, actual database/schema and Borrow routine preflight passed; `python -m pytest -q --run-db-integration` — **445 passed**, one upstream test-client deprecation warning. This includes the new exact `book_id` filter, concurrent request/approval/desk issuance, automatic overdue fine assessment on return, and rollback when competing-request rejection or fine creation fails.
- Read-only post-run cleanup audit: zero synthetic Borrowing accounts, Borrowing books, Staff test fixtures, orphan Borrow rows, or orphan Fine rows. Reused the approved DPAPI connection file unchanged and cleared the connection environment variable after each use.
- `git diff --check` — no whitespace errors; Git printed line-ending conversion warnings on Windows.
- Impeccable UI detector on changed screens — no findings.

Owner reports **all 26 Phase 6 manual browser checks passed** and explicitly approved completion on 2026-12-04. Phase 6 is Completed; Phase 7 has not started.

Limitations: production HTTPS and live email remain unverified; Fine amounts and Fines screens remain gated for Phase 7. Staff Borrow records do not distinguish historical desk issues from approved requests as a separate source type; approved active/returned loans appear in Borrow & Return, while reviewed requests lists show declined/cancelled outcomes.

## Owner browser checks (use disposable test records)

1. Sign in as a Student with a full session. Open Catalog, search/filter copies, open a detail page, and request an available copy. Confirm the control cannot double-submit, the copy remains available while pending, and the request appears in My Loans after refresh. Repeat the request from another Student to confirm competing pending requests.
2. In My Loans, verify pending entries have a Cancel control but no due date; cancel one and check that it moves to cancelled history and cannot be cancelled again. Verify rejected requests appear as Declined, not as active or pending; verify a previously returned loan and any active/overdue loan retain their correct statuses.
3. Sign in as Librarian. Review pending requests, approve one of two requests for the same copy, and confirm the backend declines its competing request after refresh. Check that book availability changes to Borrowed, the approval message uses the server's due date, and the other Student sees Declined. Decline a separate request and check the copy stays available.
4. Open Borrow & Return, choose a Student and available copy, and issue a desk loan. Check the selector can load beyond 20 Students/copies, there is no editable due date, and the displayed due date is 14 Manila-calendar days from issuance. Try issuing a duplicate/unavailable copy and verify the backend conflict is shown without a duplicate loan.
5. Process an on-time return and confirm it appears as Returned, the copy is available again, and the Student history changes. With an appropriate disposable overdue fixture, process a late return and verify the backend records any overdue fine through the existing API/database tests; **do not** expect a fine amount on the Borrowing screen. Do not change database records solely to simulate lateness without owner approval.
6. In Manage Books, find a Borrowed copy. Check its exact borrower and due date, then return it and refresh Manage Books to confirm availability changes. In Manage Students, open that Student and verify itemized pending/active/returned/rejected/cancelled entries and Load more beyond 20.
7. Try a write while the backend is slow or the network is unavailable. Confirm no double click sends another write, errors are visible, and a successful or uncertain write followed by a failed refresh offers a read-only Retry. Check the server history before attempting any new mutation.
8. Check Student vs Staff route access, incomplete-MFA restrictions, and that `/fines` and dashboards still show the integration gate. Inspect browser requests for `/api/borrows` and `/api/books`; no browser-local loan records, client-generated due date, or fine amount should be sent.

Manual checks are complete. Keep the Phase 7 fine integration gated until separately approved.
# Phase 6 — Borrowing Integration

## Status

**Implemented and manually verified**

Final guarded database verification pending.

## Objective

Connect Student borrowing and Staff loan management to the FastAPI backend and PostgreSQL database while preserving existing business rules.

## Architecture

```text
Borrowing Screens
       ↓
borrowRequests.js
       ↓
apiClient.js
       ↓
FastAPI Borrowing API
       ↓
PostgreSQL Stored Routines
```

## Implemented Features

### Student
- Request available books.
- View personal borrowing records.
- Cancel pending requests.
- View loan status and due dates.
- View returned, rejected, and cancelled history.

### Librarian / Superlibrarian
- View and process borrowing requests.
- Approve or reject requests.
- Issue desk loans.
- Process book returns.
- View active borrowers and due dates in Manage Books.
- View itemized borrowing history in Manage Students.

## API Integration

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/borrows/mine` | Student borrowing records |
| GET | `/borrows` | Staff borrowing records |
| GET | `/borrows/{borrow_id}` | Borrowing details |
| POST | `/borrows/requests` | Request a book |
| POST | `/borrows/{borrow_id}/cancel` | Cancel request |
| POST | `/borrows/{borrow_id}/approve` | Approve request |
| POST | `/borrows/{borrow_id}/reject` | Reject request |
| POST | `/borrows/desk` | Issue desk loan |
| POST | `/borrows/{borrow_id}/return` | Return book |

## Business Rules

- Maximum of five combined pending and active loans.
- Pending requests do not change book availability.
- Approval and desk issuance mark books as Borrowed.
- Competing requests are automatically rejected upon issuance.
- Loan duration is 14 days, assigned by the server.
- Unpaid fines and accrued overdue debt restrict borrowing.
- Returns normally restore book availability.
- Overdue fines are automatically assessed at ₱5 per day.
- Borrowing history is preserved.
- All borrowing dates follow Manila calendar dates.

## Main Files

| File | Purpose |
|---|---|
| `borrowRequests.js` | Borrowing API requests |
| `borrowDates.js` | Manila date handling |
| `Catalog.jsx` | Book requests |
| `BookDetail.jsx` | Individual book requests |
| `MyLoans.jsx` | Student borrowing management |
| `ManageRequests.jsx` | Staff request management |
| `ManageLoans.jsx` | Desk issuance and returns |
| `ManageBooks.jsx` | Active borrower details |
| `ManageStudents.jsx` | Student borrowing history |
| `borrows.py` | Exact book_id read filter |

## Security and Reliability

- Role-based authorization and ownership validation.
- Authenticated cookie and CSRF protection.
- Duplicate submission prevention.
- Server-side search, filtering, and pagination.
- Read-only refresh recovery after successful writes.
- Backend-controlled eligibility and transactions.
- No localStorage data mixing.
- No changes to existing borrowing write endpoints or database schema.

## Automated Verification

| Test | Result |
|---|---|
| Frontend tests | 113/113 passed |
| Backend offline tests | 375 passed |
| Guarded database tests | 70 skipped |
| Full guarded suite | Pending |
| Production build | Passed |
| Git diff validation | Passed |

## Manual Verification

- [x] Student borrowing requests.
- [x] Duplicate request prevention.
- [x] Pending request cancellation.
- [x] Request approval and rejection.
- [x] Competing request rejection.
- [x] Desk loan issuance.
- [x] Server-generated due dates.
- [x] Book returns.
- [x] Book availability updates.
- [x] Borrowing history.
- [x] Borrower details.
- [x] Student itemized loan history.
- [x] Role-based access restrictions.
- [x] Existing Books and Students functionality.
- [x] Remaining domain route protection.

**Total: 26/26 manual browser checks passed.**

## Limitations

- Fine amounts and itemized fine records remain deferred to Phase 7.
- Fines and dashboards remain gated.
- Legacy borrowing helpers remain until Phase 9.
- Database-backed verification of the new book_id filter is pending.
- Concurrency, overdue fine assessment, and transaction safety require final guarded verification.
- Production deployment remains unverified.

## Next Phase

**Phase 7 — Fines Integration**

Connect Student fine records, overdue estimates, Staff fine issuance, payment recording, and fine waiving to the backend.