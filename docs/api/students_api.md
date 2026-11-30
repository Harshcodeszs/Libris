# Students Read API

## 1. Overview

The Students Read API provides authenticated access to
Student profiles, borrowing summaries, and recorded unpaid fines.

Students can access only their own profile, while authorized
Staff can access the Student directory and individual records.

## 2. API Endpoints

| Method | Endpoint | Access |
|---|---|---|
| GET | `/students/me` | Student |
| GET | `/students` | Librarian, Superlibrarian |
| GET | `/students/{student_id}` | Librarian, Superlibrarian |

## 3. Features

- Student self-profile retrieval.
- Staff-only Student directory.
- Individual Student record retrieval.
- Case-insensitive search.
- Bounded pagination and stable ordering.
- Active accounts displayed by default.
- Inactive account filtering.
- Active loan and borrowing history counts.
- Recorded unpaid fine totals.

## 4. Security Mechanisms

- JWT authentication using HTTP-only cookies.
- Database-backed session validation.
- Full authenticated session required.
- Role-based access control.
- Student ownership restrictions.
- Parameterized database queries.
- Sensitive account information excluded from responses.

## 5. Database Routines

- `get_student(integer)`
- `get_students()`

Existing PostgreSQL routines are combined with SQLAlchemy
queries for filtering, joins, and aggregate calculations.

## 6. HTTP Response Codes

| Code | Meaning |
|---|---|
| 200 | Successful retrieval |
| 401 | Authentication required |
| 403 | Access forbidden |
| 404 | Student not found |
| 422 | Invalid request parameters |

## 7. Implementation Files

- `backend/app/api/routes/students.py`
- `backend/app/schemas/student.py`
- `backend/app/main.py`
- `backend/app/tests/test_student_read_api.py`
- `backend/app/tests/test_student_read_api_integration.py`
- `docs/FEATURE_TRACKER.md`

## 8. Testing

### Automated Testing

- [x] Authentication and authorization
- [x] Student ownership restrictions
- [x] Student directory retrieval
- [x] Individual Student retrieval
- [x] Search and filtering
- [x] Pagination and stable ordering
- [x] Inactive account handling
- [x] Borrowing count accuracy
- [x] Unpaid fine calculation
- [x] Sensitive information exclusion
- [x] PostgreSQL integration testing
- [x] Books API regression testing
- [x] Synthetic record cleanup

### Manual Testing

- [x] GET `/students/me`
- [ ] GET `/students`
- [ ] GET `/students/{student_id}`

### Testing Results

- Full integration suite: 147 passed.
- Offline suite: 125 passed, 22 skipped.
- Failed tests: 0.
- Remaining synthetic records: 0.
- One upstream test-client deprecation warning.

## 9. Current Status

**Status: Testing**

The Students Read API is implemented and has passed
automated and PostgreSQL integration testing.

Final completion requires confirmation of all manual smoke tests.

### Remaining Scope

- Borrowing and fine record lists.
- Frontend integration.
- Student profile update operations.

## 10. Next Module

Librarians Read API.