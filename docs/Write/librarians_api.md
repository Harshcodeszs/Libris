# Librarians Write API

## 1. Overview

Provides authenticated Superlibrarian operations for
creating, updating, and deactivating Librarian accounts.

Account and profile operations are coordinated within
a single database transaction.

## 2. API Endpoints

| Method | Endpoint | Access |
|---|---|---|
| POST | /librarians | Superlibrarian |
| PUT | /librarians/{librarian_id} | Superlibrarian |
| DELETE | /librarians/{librarian_id} | Superlibrarian |

## 3. PostgreSQL Stored Functions

- create_librarian()
- update_librarian_profile()
- soft_delete_librarian()

## 4. Business Rules

- Only the Superlibrarian can manage Librarian accounts.
- Reserved Superlibrarian ID 1209021 is protected.
- Creating another Superlibrarian is prohibited.
- Role changes are prohibited.
- Duplicate email addresses are prohibited.
- Temporary passwords are supplied by the Superlibrarian.
- New Librarians must change their temporary password.
- MFA enrollment and confirmation are mandatory.
- Name-only updates preserve existing sessions.
- Email or password changes revoke existing sessions.
- Administrative password replacement preserves MFA.
- Password replacement invalidates password-reset tokens.
- Deactivation revokes sessions and reset tokens.
- Deactivated accounts cannot authenticate or reset passwords.
- Deletion is performed through soft deletion.
- Historical Borrow and Fine records are preserved.

## 5. Security and Validation

- Role-based access control
- Full MFA-completed session required
- Origin validation
- CSRF protection
- Argon2 password hashing
- Password policy enforcement
- Email normalization and validation
- Reserved account protection
- Session and token revocation
- Transaction rollback
- Credential-free API responses

## 6. Response Codes

| Code | Description |
|---|---|
| 200 | Librarian updated successfully |
| 201 | Librarian created successfully |
| 204 | Librarian deactivated successfully |
| 401 | Unauthenticated |
| 403 | Insufficient role or restricted operation |
| 404 | Librarian not found |
| 409 | Duplicate email conflict |
| 422 | Invalid request parameters |

## 7. Testing

### Automated Testing

- Full integration suite: 327 passed
- Offline suite: 280 passed, 47 skipped
- Failed tests: 0
- Synthetic record cleanup: Passed

### Manual Smoke Testing

- [x] Superlibrarian authentication
- [x] Create Librarian
- [x] Read Librarian
- [x] Duplicate email prevention
- [x] Update Librarian
- [x] First-time Librarian login
- [x] Mandatory password change
- [x] MFA enrollment
- [x] MFA confirmation
- [x] Role-based authorization
- [x] Soft deletion
- [x] Account deactivation verified in pgAdmin
- [x] Deactivated account login rejection

### Session Revocation

- Automated testing: Passed
- Manual testing: Inconclusive due to session expiration

## 8. Remaining Limitations

- Frontend integration is pending.
- Production environment testing is pending.
- Concurrent duplicate creation was not stress-tested.
- Temporary passwords require secure manual delivery.
- Manual session revocation was inconclusive.
- One upstream test-client deprecation warning remains.

## 9. Status

Completed — Backend Write API

Automated tests passed. Manual smoke tests passed,
except session revocation, which was inconclusive
but covered by automated integration tests.

Completion Date: December 1, 2026