# Students Write API

## 1. Overview

Allows authenticated Students to update their own
profile information using the existing PostgreSQL
stored routine.

## 2. API Endpoint

| Method | Endpoint | Access |
|---|---|---|
| PUT | /students/me | Student (Own Profile) |

## 3. PostgreSQL Stored Function

- update_student_profile(integer, text, text, text)

## 4. Editable Fields

| Field | Required |
|---|---|
| first_name | Yes |
| last_name | Yes |
| contact_number | Yes |

## 5. Business Rules

- Students can only update their own profile.
- Student identity is derived from the session.
- First and last names must not be blank.
- Contact numbers must be valid 11-digit Philippine
  mobile numbers after normalization.
- Student ID, email, and maximum loan limit are protected.
- Account credentials and verification state remain unchanged.
- Profile updates do not revoke existing sessions.
- Staff cannot modify Student profiles.
- Student deletion is not supported.
- Profile updates are performed within a transaction.

## 6. Security and Validation

- Role-based access control
- Full authenticated session required
- Account ownership validation
- Origin validation
- CSRF protection
- Required field validation
- Contact number normalization
- Protected and unknown field rejection
- Transaction rollback
- Credential-free API responses

## 7. Response Codes

| Code | Description |
|---|---|
| 200 | Profile updated successfully |
| 401 | Unauthenticated |
| 403 | Insufficient role or restricted session |
| 404 | Student profile not found |
| 422 | Invalid input or forbidden fields |

## 8. Testing

### Automated Testing

- Full integration suite: 358 passed
- Offline suite: 306 passed, 52 skipped
- Failed tests: 0
- Synthetic record cleanup: Passed

### Manual Smoke Testing

- [x] Student authentication
- [x] Update Student profile
- [x] Read updated profile
- [x] Protected field rejection
- [x] Logout

## 9. Remaining Limitations

- Frontend integration is pending.
- Production environment testing is pending.
- Frontend and backend contact number normalization
  must be aligned during integration.
- Database name columns use TEXT without length limits.
- One upstream test-client deprecation warning remains.

## 10. Status

Completed — Backend Write API

Automated and manual smoke testing passed.

Completion Date: December 2, 2026