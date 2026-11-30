# Backend Engineering — Learning Notes

## 1. API Development
- FastAPI
- REST API endpoints
- HTTP requests and responses
- Request validation
- API architecture

## 2. Database Engineering
- PostgreSQL
- Database schema design
- Stored functions and procedures
- Database transactions
- Database migrations
- Backup and recovery

## 3. Authentication and Authorization
- JWT authentication
- Multi-Factor Authentication (MFA)
- Role-Based Access Control (RBAC)
- Session management
- Session expiration and revocation
- Password reset and recovery

## 4. Backend Security
- CSRF protection
- CORS and origin validation
- Password hashing
- Encryption and decryption
- Secure HTTP cookies
- Environment variables
- Secret management

## 5. API Testing
- Swagger UI — API documentation and basic testing
- Postman — Manual API testing
- Pytest — Automated backend testing
- pgAdmin — Database verification
- Integration testing
- Regression testing

## 6. Backend Debugging
- Reading error logs and tracebacks
- Troubleshooting configuration issues
- Diagnosing database connection errors
- Identifying authentication and session issues
- Root cause analysis

## 7. Business Logic
- Service-layer architecture
- Business rules and validations
- Data integrity
- Error handling
- Transaction management

## Learning Objective

Develop secure, reliable, maintainable, and scalable backend systems rather than simply implementing CRUD operations.

## Development Workflow

1. Plan
2. Review
3. Design
4. Implement
5. Test
6. Debug
7. Verify
8. Document
9. Deploy

# Postman API Testing
Disable cookies: Test multiple sessions independently.
Disable automatic redirects: See the original API response.
Postman: Manually test whether your backend works correctly.


Build your FastAPI routes and do quick sanity checks in /docs (Swagger) while coding.

Import /openapi.json into Postman once your core routes exist, save your auth flow, and keep that collection as your permanent regression test suite.

# Notes

- Concurrent session management - Implement mechanisms to handle multiple active sessions for the same user, ensuring security and preventing conflicts.
- Guard clause — a programming technique that rejects invalid conditions early.