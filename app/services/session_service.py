import uuid
from app.utils.time import get_current_timestamp
from app.core.postgres_client import PostgresClient
from app.schemas.session import SessionResponse
from app.schemas.evaluation import EvaluationResponse

class SessionService:
    def __init__(self, db: PostgresClient):
        self.db = db

    async def create_session(self, user_id: str, topic: str, persona: str) -> SessionResponse:
        session_id = str(uuid.uuid4())
        
        session_data = {
            "session_id": session_id,
            "user_id": user_id, # Masukkan user_id
            "topic": topic,
            "persona": persona,
            "status": "active",
            "created_at": get_current_timestamp()
        }
        
        inserted_data = await self.db.insert(table="sessions", data=session_data)
        return SessionResponse(**inserted_data)

    async def get_session(self, session_id: str) -> SessionResponse | None:
        # session_id comes straight from the URL; a malformed value would make
        # Postgres reject the UUID cast and surface as a 500 instead of a 404.
        try:
            uuid.UUID(session_id)
        except ValueError:
            return None
        records = await self.db.select_by_eq(table="sessions", column="session_id", value=session_id)
        if not records:
            return None
        return SessionResponse(**records[0])

    # Feeds the Reports page, so only sessions with at least one AI reply are
    # listed: an abandoned session cannot be evaluated and would open a dead
    # report.
    async def get_user_sessions(self, user_id: str) -> list[SessionResponse]:
        records = await self.db.fetch(
            """
            SELECT s.* FROM sessions s
            WHERE s.user_id = $1
              AND EXISTS (
                  SELECT 1 FROM transcripts t
                  WHERE t.session_id = s.session_id AND t.role = 'student_agent'
              )
            ORDER BY s.created_at DESC
            """,
            user_id,
        )
        return [SessionResponse(**record) for record in records]

    # Evaluation is cached against the transcript length so reopening a report
    # returns the same score, while a session that gained messages is re-scored.
    async def get_cached_evaluation(self, session_id: str, message_count: int) -> EvaluationResponse | None:
        row = await self.db.fetchrow(
            """
            SELECT evaluation FROM sessions
            WHERE session_id = $1 AND evaluation_message_count = $2
            """,
            session_id,
            message_count,
        )
        if not row or not row.get("evaluation"):
            return None
        return EvaluationResponse.model_validate_json(row["evaluation"])

    async def save_evaluation(self, session_id: str, message_count: int, evaluation: EvaluationResponse) -> None:
        await self.db.execute(
            """
            UPDATE sessions
            SET evaluation = $2::jsonb, evaluation_message_count = $3
            WHERE session_id = $1
            """,
            session_id,
            evaluation.model_dump_json(),
            message_count,
        )
