import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.v1.deps import DbSession
from app.db.session import dispose_engine


def test_db_session_dependency_works(
    database_url: str, migrated_database: None
) -> None:
    probe = FastAPI()

    @probe.get("/db-check")
    async def db_check(session: DbSession) -> dict[str, int]:
        value = await session.scalar(text("SELECT 1"))
        return {"one": int(value or 0)}

    with TestClient(probe) as client:
        response = client.get("/db-check")

    assert response.status_code == 200
    assert response.json() == {"one": 1}
    asyncio.run(dispose_engine())
