# Borrowing Write API

## Status

Completed — Automated and manual testing passed.

## Endpoints

| Method | Endpoint | Authorized Role |
|---|---|---|
| POST | /borrows/requests | Student |
| POST | /borrows/{borrow_id}/cancel | Student |
| POST | /borrows/{borrow_id}/approve | Staff |
| POST | /borrows/{borrow_id}/reject | Staff |
| POST | /borrows/desk | Staff |
| POST | /borrows/{borrow_id}/return | Staff |

Staff includes Librarian and Superlibrarian.

## Business Rules

- Maximum of five pending and active loans combined.
- Unpaid fines and active overdue loans block new borrowing.
- Duplicate pending requests for the same copy are prohibited.
- Pending requests do not automatically expire.
- Pending requests do not change book availability.
- Borrowing period is fixed at 14 days from approval or desk issue.
- Due dates are calculated by the backend using Asia/Manila.
- Approving or issuing a book rejects competing pending requests.
- Returning a book restores its availability under normal conditions.
- Returns remain allowed regardless of unpaid fines.

## Overdue Fine Policy

- Overdue charges accumulate at PHP 5 per day after the due date.
- Active overdue loans display estimated charges.
- The final overdue fine is recorded automatically upon return.
- Recorded fines remain unpaid until settled by staff.
- Duplicate overdue fines are prohibited.

## Security and Data Integrity

- Authenticated sessions and role-based authorization.
- Student ownership validation.
- CSRF and Origin validation.
- Strict request payload validation.
- Transactional database operations.
- Row-level locking and concurrency protection.
- Existing stored routines are reused.
- Failed transactions are rolled back.
- Borrowing history is preserved.

## Testing Results

### Automated Testing

- Full guarded suite: 407 passed.
- Offline suite: 345 passed, 62 skipped.
- Concurrency and rollback tests passed.
- Database identity and routine signatures verified.
- Synthetic test records cleaned up.

### Manual Testing

- [x] Create borrowing request
- [x] Cancel borrowing request
- [x] Approve borrowing request
- [x] Reject borrowing request
- [x] Desk issue
- [x] Return book
- [x] Unpaid fine restriction
- [x] Duplicate request prevention

Overdue returns, concurrency, and rollback were verified
through automated tests.

## Known Limitations

- Existing overdue fines recorded before return are preserved.
  Additional overdue charges may remain unassessed.
- The frontend still has an editable desk-loan due-date control.
- Overdue estimates may exclude loans with existing recorded
  overdue fines, despite borrowing restrictions.
- One upstream test-client deprecation warning remains.

## Deferred Tasks

- Enforce overdue fine assessment only upon return.
- Reconcile overdue estimate discrepancies.
- Replace editable frontend due dates with server-calculated dates.
- Integrate borrowing endpoints with the React frontend.

## Database Changes

None. Existing schema and stored routines were preserved.

## Next Feature

Fines Write API:
- Issue fine
- Pay fine
- Waive fine