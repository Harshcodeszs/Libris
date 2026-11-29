from fastapi import FastAPI
from app.api.routes.auth import router as auth_router

app = FastAPI(title="LBLMS API")
app.include_router(auth_router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness only; this endpoint does not test database connectivity."""
    return {"status": "ok"}
