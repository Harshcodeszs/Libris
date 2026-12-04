# Phase 7 — Fines Integration

## Status

**Completed — owner approved**

Owner reports the essential manual Fines workflows are working and explicitly approved Phase 7 completion. Extended manual testing is deferred to Phase 10; the checklist below is not an assertion that every individual check passed.

## Objective

Connect Student fine records and Staff fine management to the FastAPI backend while preserving financial accuracy, authorization, and existing business rules.

## Architecture

```text
Fines Screens
      ↓
fineRequests.js
      ↓
apiClient.js
      ↓
FastAPI Fines API
      ↓
PostgreSQL Stored Routines
```

## Implemented Features

### Student

- View personal fine records.
- View unpaid, paid, and waived fines.
- View recorded fine totals.
- View separate accruing overdue estimates.
- Inspect individual loan charges.
- Filter and paginate fine history.

### Librarian / Superlibrarian

- View and manage fine records.
- Issue Damaged and Lost fines.
- Record fine payments.
- Waive eligible unpaid fines.
- View accruing overdue estimates.
- Inspect itemized Student fine history.
- Inspect recorded charges after book returns.

## API Integration

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/fines/mine` | Student fine records |
| GET | `/fines` | Staff fine records |
| GET | `/fines/{fine_id}` | Available individual fine detail (not called by Phase 7 screens) |
| GET | `/fines/mine/overdue-estimates` | Student overdue estimates |
| GET | `/fines/overdue-estimates` | Staff overdue estimates |
| POST | `/fines` | Issue fine |
| POST | `/fines/{fine_id}/pay` | Record payment |
| POST | `/fines/{fine_id}/waive` | Waive fine |

## Business Rules

- Overdue fines accrue at ₱5 per day.
- Overdue fines are automatically recorded upon return.
- Manual Overdue issuance is prohibited.
- Staff can manually issue Damaged and Lost fines.
- Accruing estimates are separate from payable fines.
- Payments are recorded at the physical library counter.
- Only eligible unpaid recorded fines can be settled.
- Monetary amounts preserve exact decimal precision.
- Duplicate settlements are prohibited.
- Historical fine records are preserved.

## Main Files

| File | Purpose |
|---|---|
| `fineRequests.js` | Fine API requests |
| `fineMoney.js` | Decimal validation and formatting |
| `MyFines.jsx` | Student fine management |
| `ManageFines.jsx` | Staff fine management |
| `MyLoans.jsx` | Individual loan charges |
| `ManageLoans.jsx` | Returned-loan fine information |
| `ManageStudents.jsx` | Itemized Student fine history |
| `App.jsx` | Authorized Fines routes |
| `AppShell.jsx` | Integration notices |

## Security and Reliability

- Role-based authorization and ownership validation.
- Authenticated cookies and CSRF protection.
- Duplicate submission prevention.
- Server-side financial totals.
- Complete paginated per-loan lookups.
- Read-only recovery after successful or uncertain writes.
- Backend-controlled settlement and transaction safety.
- No localStorage data mixing.
- No backend endpoint, business-rule, or schema changes.

## Automated Verification

| Test | Result |
|---|---|
| Frontend tests | 126/126 passed |
| Backend offline tests | 375 passed |
| Full guarded backend suite | 445/445 passed |
| Production build | Passed |
| Test database preflight | Passed |

The guarded suite used the verified local Libris_Test database. The approved encrypted connection file remained unchanged, and the test connection variable was cleared.

## Manual Verification

The owner reports that essential manual Fines workflows are working. Individual checks below were not reported separately and remain part of extended Phase 10 verification:

- [ ] Compare Student and Staff recorded totals with backend values across filters and multiple pages.
- [ ] Verify distinct accruing estimates, including an active loan with an existing settled Overdue fine.
- [ ] Check exact per-loan lookups with multiple charges, broad search matches, and failed later pages.
- [ ] Check invalid and conflicting issue/settlement attempts, inactive Students, and read-only recovery after an uncertain write.
- [ ] Check desktop/mobile layouts, accessibility, and empty/loading/error states.

## Limitations

- Existing Overdue fines can exclude active loans from accruing estimates.
- Broad per-loan searches may require multiple API requests.
- No online payment gateway or partial payments.
- Manual fine issuer attribution is not stored.
- Active lost-copy resolution remains outside the current scope.
- Legacy helpers remain unchanged; their removal is not part of Phase 7.
- Dashboards remain gated.
- Extended manual testing remains pending.
- One upstream test-client deprecation warning remains.
- Production HTTPS and live email remain unverified.

## Next Phase

**Phase 8 — Dashboards Integration**

Connect Student, Librarian, and Superlibrarian dashboards to real backend data and accurate server-derived statistics.
