# Libris – Session Management

## Session Duration

| Session Type | Duration |
|---|---|
| Password change | 10 minutes |
| MFA enrollment | 10 minutes |
| MFA challenge | 5 minutes |
| All authenticated roles | 8 hours |

## Inactivity Timeout

- Student: 60 minutes.
- Librarian and Superlibrarian: 30 minutes.
- Activity does not extend the eight-hour absolute limit.

## Session Rules

- Logout revokes the current session.
- Password change/reset revokes all existing sessions.
- Successful MFA replaces the restricted session.
- Multiple device sessions are allowed.
- Expired sessions require reauthentication.

## Security

- JWT and database-backed sessions.
- HTTP-only cookies and CSRF protection.
- HTTPS and secure cookies in production.
- Securely stored JWT and MFA encryption keys.