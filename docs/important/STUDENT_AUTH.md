# Student Authentication

## 1. Account Registration

- Students register through public registration.
- Registration requires a Gmail address.
- Account type: Student.
- Student ID is automatically generated.
- Email verification is required.
- Unverified accounts cannot sign in.
- MFA is not currently implemented for Students.

## 2. Authentication Flow

```text
Student Registration
├── Invalid information → Reject registration
└── Valid information
    ├── Create account and Student profile
    ├── Generate verification token
    ├── Email verification
    │   ├── Invalid or expired token → Reject
    │   └── Valid token → Activate account
    └── Student Login
        ├── Invalid credentials → Reject login
        ├── Unverified account → Reject login
        └── Valid credentials
            ├── Full authenticated session
            └── Student Dashboard
```

## 3. API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/register` | Register Student account |
| POST | `/auth/verify-email` | Verify email address |
| POST | `/auth/resend-verification` | Generate new verification token |
| POST | `/auth/login` | Validate credentials |
| GET | `/auth/me` | Retrieve authenticated account |
| POST | `/auth/logout` | Terminate session |

## 4. Security Mechanisms

- Argon2 password hashing.
- JWT authentication using HTTP-only session cookies.
- Database-backed session validation.
- CSRF and Origin protection.
- Role-based access control.
- Hashed, single-use verification tokens.
- Verification token expiration: 24 hours.
- Session duration: 8 hours.
- Inactivity timeout: 60 minutes.

## 5. HTTP Response Codes

| Code | Meaning |
|---|---|
| 200 | Successful request |
| 401 | Not authenticated |
| 403 | Access forbidden |
| 422 | Invalid request data |
| 429 | Too many requests |

## 6. Authentication Testing

### Automated Testing

- [x] Student registration validation
- [x] Account and Student profile creation
- [x] Unverified account login rejection
- [x] Successful email verification
- [x] Expired verification token rejection
- [x] Verification token reuse prevention
- [x] Resend verification and previous token invalidation
- [x] Successful Student login
- [x] Full authenticated access
- [x] Logout and session revocation
- [x] PostgreSQL integration testing
- [x] Staff authentication regression testing

### Manual Testing

- [x] Student login
- [x] Authenticated access
- [x] Logout

### Testing Tools

- Pytest — Automated testing
- Libris_Test — Isolated PostgreSQL database
- Postman — Essential manual smoke testing
- pgAdmin — Database verification

## 7. Current Status

**Status: Complete**

Student authentication is implemented. Automated registration and verification testing is the current development batch.

### Remaining Scope

- Password reset integration testing.
- Optional Student MFA.
- Real email delivery using Resend.
- Frontend integration.
