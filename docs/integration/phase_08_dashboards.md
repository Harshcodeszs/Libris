# Phase 8 — Dashboards Integration

## Status

**Approved for completion**

Essential browser verification passed. Extended testing deferred to Phase 10. Final tracker update pending.

## Objective

Connect all three role-based dashboards to authenticated backend data while preserving existing layouts, authorization, and accurate statistics.

## Architecture

```text
Role-Based Dashboards
         ↓
dashboardRequests.js
         ↓
apiClient.js
         ↓
FastAPI Read APIs
         ↓
PostgreSQL Database
```

## Implemented Features

### Student Dashboard

- Active loans and pending requests.
- Borrowing limit and due dates.
- Recorded unpaid fine totals.
- Separate accruing overdue estimates.
- Available book suggestions.
- Navigation shortcuts.

### Librarian Dashboard

- Book inventory and availability statistics.
- Pending borrowing requests.
- Active and overdue loan statistics.
- Recorded fine totals.
- Student account statistics.
- Overdue loan preview.

### Superlibrarian Dashboard

- Library-wide operational statistics.
- Student and Librarian account statistics.
- Staff workload information.
- Initial-password account monitoring.
- Borrowing and financial overview.

## Backend Enhancement

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/borrows/overdue-summary` | Staff overdue loan count and preview |

The endpoint counts active loans past their due date using Manila calendar dates, including loans excluded from fine estimates.

No database schema, write endpoint, or business-rule changes were introduced.

## Main Files

| File | Purpose |
|---|---|
| `dashboardRequests.js` | Dashboard API composition |
| `StudentDashboard.jsx` | Student dashboard |
| `LibrarianDashboard.jsx` | Librarian dashboard |
| `SuperDashboard.jsx` | Superlibrarian dashboard |
| `borrows.py` | Overdue summary endpoint |
| `borrow.py` | Overdue summary response schema |
| `App.jsx` | Authorized dashboard routes |
| `AppShell.jsx` | Integration notices |

## Security and Reliability

- Role-based dashboard access.
- Authenticated API requests.
- Server-derived global statistics.
- Exact decimal financial totals.
- Separate overdue loan counts and fine estimates.
- No misleading partial-page statistics.
- Loading, error, and retry states.
- Unavailable statistics display — instead of zero.
- No localStorage data mixing.

## Automated Verification

| Test | Result |
|---|---|
| Frontend tests | 131/131 passed |
| Backend offline tests | 381 passed |
| Full guarded backend suite | 452/452 passed |
| Production build | Passed |
| Git diff validation | Passed |
| Test database preflight | Passed |

The guarded suite used the verified local Libris_Test database. The approved DPAPI connection file remained unchanged, and the test connection variable was cleared.

## Manual Verification

- [x] Student dashboard loads.
- [x] Student loan statistics and due dates.
- [x] Separate fine totals and estimates.
- [x] Student navigation shortcuts.
- [x] Librarian dashboard loads.
- [x] Book and borrowing statistics.
- [x] Overdue loans and fine totals.
- [x] Librarian navigation shortcuts.
- [x] Superlibrarian dashboard loads.
- [x] Student and Librarian statistics.
- [x] Staff workload information.
- [x] Superlibrarian navigation shortcuts.

**Total: 12/12 essential browser checks passed.**

## Limitations

- Separate API requests may produce temporarily inconsistent statistics during concurrent activity.
- Offset pagination cannot detect every concurrent record replacement.
- Comprehensive mobile, pagination, failure recovery, and cross-module testing is deferred to Phase 10.
- Legacy browser-local helpers remain until Phase 9.
- One upstream test-client deprecation warning remains.
- Production HTTPS and live email remain unverified.

## Next Phase

**Phase 9 — localStorage Cleanup**

Safely remove obsolete browser-local database logic, development accounts, unused operation helpers, and other legacy code without affecting backend-connected functionality.