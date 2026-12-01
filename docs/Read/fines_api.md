# Fines Read API

## 1. Overview

Provides authenticated access to recorded fines and
overdue fine estimates based on user roles.

## 2. API Endpoints

| Method | Endpoint | Access |
|---|---|---|
| GET | /fines/mine | Student |
| GET | /fines/mine/overdue-estimates | Student |
| GET | /fines | Staff |
| GET | /fines/{fine_id} | Staff / Owner |
| GET | /fines/overdue-estimates | Staff |

Staff includes Librarian and Superlibrarian.

## 3. PostgreSQL Stored Functions

- get_fines()
- get_student_fines(integer)
- get_fine(integer)

## 4. Business Rules

- Students can only access their own fines.
- Staff can access all recorded fines.
- Fine statuses: unpaid, paid, and waived.
- Fine reasons: Overdue, Damaged, and Lost.
- Overdue rate: PHP 5.00 per calendar day.
- Overdue calculations use Asia/Manila timezone.
- Estimates apply to active, overdue loans.
- Recorded overdue fines are excluded from estimates.
- Recorded totals and estimated totals are separate.
- Multiple fines per borrowing record are supported.
- Historical references remain accessible.
- Read endpoints do not create or modify fines.

## 5. Features

- Role-based access control
- Ownership validation
- Search and filtering
- Pagination
- Recorded fine totals
- Overdue fine estimation
- Decimal-safe monetary values

## 6. Response Codes

| Code | Description |
|---|---|
| 200 | Successful request |
| 401 | Unauthenticated |
| 403 | Insufficient role or incomplete session |
| 404 | Fine not found or inaccessible |
| 422 | Invalid request parameters |

## 7. Testing

### Automated Testing

- Full integration suite: 241 passed
- Offline suite: 212 passed, 29 skipped
- Failed tests: 0

### Manual Smoke Testing

- [x] Student authentication
- [x] Student recorded fines
- [x] Student overdue estimates
- [x] Superlibrarian authentication and MFA
- [x] Staff recorded fines
- [x] Individual fine details
- [x] Staff overdue estimates
- [x] Logout

## 8. Remaining Limitations

- Frontend integration is pending.
- Fine Write APIs are not yet implemented.
- Production environment testing is pending.
- Early overdue fine assessment requires further
  review during Write API implementation.
- One upstream dependency deprecation warning remains.

## 9. Status

Completed — Backend Read API

Automated and manual smoke testing passed.

Completion Date: December 1, 2026