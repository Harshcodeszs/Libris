from fastapi import FastAPI
from app.api.routes.auth import router as auth_router
from app.api.routes.books import router as books_router
from app.api.routes.borrows import router as borrows_router
from app.api.routes.fines import router as fines_router
from app.api.routes.librarians import router as librarians_router
from app.api.routes.students import router as students_router

app = FastAPI(title="LBLMS API")
app.include_router(auth_router)
app.include_router(books_router)
app.include_router(students_router)
app.include_router(librarians_router)
app.include_router(borrows_router)
app.include_router(fines_router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness only; this endpoint does not test database connectivity."""
    return {"status": "ok"}
