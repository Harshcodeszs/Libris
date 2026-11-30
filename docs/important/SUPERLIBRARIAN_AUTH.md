# Superlibrarian Authentication

## 1. Account Provisioning

- Created through a one-time backend provisioning script.
- Reserved Librarian ID: `1209021`.
- Account type: Staff.
- Role: Superlibrarian.
- Temporary password required.
- Mandatory password change and MFA enrollment.
- No public registration.

## 2. Authentication Flow

```text
Superlibrarian Login
├── Invalid credentials → Reject login
└── Valid credentials
    ├── First-time login
    │   ├── Create restricted session
    │   ├── Mandatory password change
    │   ├── MFA enrollment
    │   ├── MFA confirmation
    │   └── Full authenticated session
    └── Regular login
        ├── Verify MFA code
        └── Full authenticated session
                ↓
        Superlibrarian Dashboard
```

## 3. API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/login` | Validate credentials |
| POST | `/auth/change-password` | Change password |
| POST | `/auth/mfa/enroll` | Set up MFA |
| POST | `/auth/mfa/confirm` | Confirm MFA enrollment |
| POST | `/auth/mfa/verify` | Verify MFA code |
| GET | `/auth/me` | Retrieve authenticated account |
| POST | `/auth/logout` | Terminate session |

## 4. Security Mechanisms

- Argon2 password hashing.
- JWT authentication using HTTP-only session cookies.
- Database-backed session validation.
- CSRF protection.
- Time-based One-Time Password (TOTP) MFA.
- Role-based access control.
- Restricted access until authentication is complete.

## 5. HTTP Response Codes

| Code | Meaning |
|---|---|
| 200 | Successful request |
| 401 | Not authenticated |
| 403 | Access forbidden or authentication incomplete |
| 422 | Invalid request data |

## 6. Authentication Testing

- [x] Superlibrarian account provisioning
- [x] Database record verification
- [x] FastAPI startup
- [x] Successful login
- [x] Authentication cookie creation
- [x] Browser cookie storage
- [x] Restricted session verification (HTTP 403)
- [x] Mandatory password change
- [x] MFA enrollment
- [x] MFA confirmation
- [x] MFA verification on subsequent login
- [x] Full authenticated access (HTTP 200)
- [x] Logout and session revocation
- [x] Invalid credentials testing
- [x] Role-based authorization testing

## 7. Current Status

Authentication is implemented. Manual backend testing is in progress using Swagger UI. Frontend integration is pending.