# Books Write API

## 1. Overview

Provides authenticated Staff operations for creating,
updating, and soft-deleting book records using
existing PostgreSQL stored routines.

## 2. API Endpoints

| Method | Endpoint | Access |
|---|---|---|
| POST | /books | Staff |
| PUT | /books/{book_id} | Staff |
| DELETE | /books/{book_id} | Staff |

Staff includes Librarian and Superlibrarian.

## 3. PostgreSQL Stored Functions

- create_book()
- update_book_details()
- set_book_status()
- soft_delete_book()

## 4. Business Rules

- Only authenticated Staff can manage books.
- Each book record represents an individual copy.
- Default book status is Available.
- Staff can assign Available, Lost, or Damaged.
- Borrowed status is controlled by the loan workflow.
- Metadata updates preserve existing Borrowed status.
- Duplicate normalized title and author are prohibited
  among non-deleted books.
- Pending requests and active loans prevent status
  changes and soft deletion.
- Deletion is performed through soft deletion.
- Historical Borrow and Fine references are preserved.
- Deleted books are excluded from Read APIs.

## 5. Security and Validation

- Role-based access control
- Full authenticated session required
- Origin validation
- CSRF protection
- Required field validation
- Input length validation
- Positive book ID validation
- Unknown field rejection
- Database transaction management
- Safe database error handling

## 6. Response Codes

| Code | Description |
|---|---|
| 200 | Book updated successfully |
| 201 | Book created successfully |
| 204 | Book soft-deleted successfully |
| 401 | Unauthenticated |
| 403 | Insufficient role or security validation failure |
| 404 | Book not found |
| 409 | Duplicate book or loan-state conflict |
| 422 | Invalid request parameters |

## 7. Testing

### Automated Testing

- Full integration suite: 277 passed
- Offline suite: 240 passed, 37 skipped
- Failed tests: 0
- Synthetic record cleanup: Passed

### Manual Smoke Testing

- [x] Staff authentication and MFA
- [x] Create book
- [x] Read created book
- [x] Duplicate prevention
- [x] Update book
- [x] Read updated book
- [x] Soft delete book
- [x] Deleted book hidden from Reads
- [x] Loan-blocked status change
- [x] Loan-blocked deletion
- [x] Student write restriction

## 8. Remaining Limitations

- Frontend integration is pending.
- Borrowing Write APIs are pending.
- Automatic rejection of pending requests is deferred.
- Production environment testing is pending.
- One upstream test-client deprecation warning remains.

## 9. Status

Completed — Backend Write API

Automated and manual smoke testing passed.

Completion Date: December 1, 2026