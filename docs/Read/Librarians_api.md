# Libris – Librarians Read API

## 1. Overview

Provides authenticated access to staff profiles
and the librarian directory through FastAPI
and PostgreSQL stored routines.

## 2. API Endpoints

| Method | Endpoint | Access |
|--------|----------|--------|
| GET | /librarians/me | Librarian, Superlibrarian |
| GET | /librarians | Superlibrarian |
| GET | /librarians/{librarian_id} | Superlibrarian |

## 3. Features

- Own-profile retrieval
- Librarian directory
- Individual librarian retrieval
- Case-insensitive search
- Pagination
- Role filtering
- Active and inactive account filtering
- Soft-deleted profile exclusion
- Processed-loan count
- Stable name and ID ordering

The directory displays active regular Librarians
by default.

## 4. Response Fields

- librarian_id
- name
- email
- role
- created_at
- must_change_password
- processed_loan_count
- is_active (directory and detail only)

Processed-loan counts include attributed active
and returned loans.

## 5. Security

- Full authenticated session required
- Role-based access control
- Staff own-profile restriction
- Superlibrarian-only directory and detail access
- Password hashes and MFA secrets excluded
- Account IDs and session data excluded

Reserved Superlibrarian ID: 1209021

## 6. PostgreSQL Stored Routines

- get_librarian(integer)
- get_librarians()

Existing routines are reused without modification.

## 7. Response Codes

| Code | Description |
|------|-------------|
| 200 | Successful request |
| 401 | Unauthenticated or invalid session |
| 403 | Insufficient permissions |
| 404 | Profile not found |
| 422 | Invalid request parameters |

## 8. Implementation Files

- backend/app/main.py
- backend/app/api/routes/librarians.py
- backend/app/schemas/librarian.py
- backend/app/tests/test_librarian_read_api.py
- backend/app/tests/test_librarian_read_api_integration.py
- docs/FEATURE_TRACKER.md

## 9. Testing Checklist

### Automated Testing

- [x] Authentication requirements
- [x] Role-based authorization
- [x] Own-profile restrictions
- [x] Search and pagination
- [x] Role and account status filters
- [x] Soft-delete exclusion
- [x] Processed-loan count accuracy
- [x] Sensitive-field exclusion
- [x] PostgreSQL integration
- [x] Books and Students regression tests
- [x] Synthetic-record cleanup

### Manual Testing

- [x] Superlibrarian login and MFA
- [x] GET /librarians/me
- [x] GET /librarians
- [x] GET /librarians/{librarian_id}
- [x] Logout

## 10. Testing Results

| Test | Result |
|------|--------|
| Full guarded suite | 172 passed |
| Offline suite | 148 passed |
| Guarded tests skipped offline | 24 |
| Failed tests | 0 |
| Remaining synthetic records | 0 |
| Upstream deprecation warnings | 1 |

Test database: Libris_Test

## 11. Current Status

Status: Testing — pending final manual confirmation.

- Backend implementation completed.
- Automated testing passed.
- Librarian detail endpoint manually verified.
- Database schema and routines unchanged.

## 12. Remaining Work

- Final manual testing confirmation
- Librarian Write API
- Frontend integration
- Production verification

## 13. Next Module

Borrowing Read API