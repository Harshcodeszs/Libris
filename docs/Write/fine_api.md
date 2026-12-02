# Fines Write API

## Status

Completed — Automated and manual testing passed.

## Endpoints

| Method | Endpoint | Authorized Role |
|---|---|---|
| POST | /fines | Staff |
| POST | /fines/{fine_id}/pay | Staff |
| POST | /fines/{fine_id}/waive | Staff |

Staff includes Librarian and Superlibrarian.
Students retain read-only access.

## Business Rules

- Staff can manually issue Damaged and Lost fines.
- Manual Overdue fine issuance is prohibited.
- Fine amounts must be positive decimal strings with
  a maximum of two decimal places.
- Linked borrowing records must belong to the Student.
- Damaged fines may reference active or returned loans.
- Lost fines may reference returned loans only.
- Standalone Lost fines require no active loans.
- Fine issuance does not modify book or loan status.
- Only unpaid recorded fines can be settled.
- Duplicate settlements are prohibited.
- Fine deletion is not supported.
- Settlement preserves the original amount and reason.
- Settlement dates and staff attribution are server-generated.

## Overdue Fine Policy

- Overdue charges accumulate at PHP 5 per day.
- Active overdue loans display estimated charges.
- Accruing charges cannot be paid or waived.
- Returning the book stops overdue accumulation.
- The final overdue amount becomes a recorded unpaid fine.
- Unpaid fines and active overdue loans block new borrowing.
- Outstanding fines do not prevent book returns.

## Security and Data Integrity

- Full authenticated staff sessions.
- Role-based authorization.
- CSRF and Origin validation.
- Strict request payload validation.
- Student and borrowing ownership validation.
- Transactional database operations.
- Consistent row-level locking with Borrowing operations.
- Concurrent settlement protection.
- Existing stored routines are reused.
- Failed transactions are rolled back.
- Settlement history is preserved.

## Testing Results

### Automated Testing

- Full guarded suite: 442 passed.
- Offline suite: 372 passed, 70 skipped.
- Database identity and routine signatures verified.
- Concurrency and rollback tests passed.
- Borrowing restriction tests passed.
- Manual Overdue issuance rejection passed.
- Synthetic test records cleaned up.

### Manual Testing

- [x] Issue fine
- [x] Pay fine
- [x] Waive fine
- [x] Duplicate settlement prevention

## Known Limitations

- The schema does not store manual fine issuer attribution.
- Multiple Damaged or Lost fines may be issued for one loan.
- Partial payments are not supported.
- Settlement requires full payment or waiver.
- Existing premature Overdue fines may cause discrepancies
  in overdue estimates and additional charge assessment.
- Active-loan lost-copy resolution is not implemented.
- Standalone Lost fines are restricted when a Student
  has any active loan.
- One upstream test-client deprecation warning remains.

## Deferred Tasks

- Active-loan lost-copy resolution.
- Manual fine issuer attribution.
- Legacy overdue estimate reconciliation.
- React frontend integration.
- End-to-end testing.

## Database Changes

None. Existing schema and stored routines were preserved.

## Next Phase

Frontend Integration:
- Connect React to FastAPI.
- Replace localStorage-based domain operations.
- Integrate authentication and session management.
- Connect all Read and Write API endpoints.
- Perform end-to-end testing.