import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.agents.professor_agent import EvaluationFormatError, ProfessorAgent
from app.api.v1.routers.session import evaluate_session
from app.core.postgres_client import PostgresClient
from app.schemas.evaluation import EvaluationResponse
from app.services.session_service import SessionService

SESSION_ID = "6f1c2a52-8d0e-4b7a-9c35-2f4d1e6a7b80"

VALID_EVALUATION = {
    "overall_score": 82,
    "highlights": [{"type": "positive", "title": "Clear", "description": "Good."}],
    "breakdown": {"clarity": 80, "depth": 75, "pacing": 90, "charisma": 70},
}


def evaluate_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": f"/api/v1/sessions/{SESSION_ID}/evaluate",
            "headers": [],
            "client": ("198.51.100.10", 12345),
            "server": ("testserver", 80),
            "scheme": "http",
            "query_string": b"",
        }
    )


def services_with_full_transcript():
    session_service = AsyncMock()
    session_service.get_session.return_value = SimpleNamespace(user_id="user-1")
    transcript_service = AsyncMock()
    transcript_service.get_transcript.return_value = SimpleNamespace(
        messages=[SimpleNamespace(role="user"), SimpleNamespace(role="student_agent")]
    )
    return session_service, transcript_service


@pytest.mark.asyncio
async def test_malformed_session_id_is_not_found_without_querying_db():
    db = AsyncMock(spec=PostgresClient)

    assert await SessionService(db=db).get_session("not-a-uuid") is None
    db.select_by_eq.assert_not_awaited()


def test_fractional_and_out_of_range_scores_are_rounded_and_clamped():
    payload = {
        **VALID_EVALUATION,
        "overall_score": 87.6,
        "breakdown": {"clarity": 104, "depth": -3, "pacing": 72.4, "charisma": 70},
    }

    evaluation = EvaluationResponse.model_validate(payload)

    assert evaluation.overall_score == 88
    assert evaluation.breakdown.clarity == 100
    assert evaluation.breakdown.depth == 0
    assert evaluation.breakdown.pacing == 72


@pytest.mark.asyncio
async def test_professor_retries_once_on_malformed_output():
    groq = AsyncMock()
    groq.chat_completion.side_effect = ["{not json", json.dumps(VALID_EVALUATION)]

    evaluation = await ProfessorAgent(groq_client=groq).evaluate([])

    assert evaluation.overall_score == 82
    assert groq.chat_completion.await_count == 2


@pytest.mark.asyncio
async def test_professor_gives_up_after_repeated_malformed_output():
    groq = AsyncMock()
    groq.chat_completion.return_value = json.dumps({"overall_score": 50})

    with pytest.raises(EvaluationFormatError):
        await ProfessorAgent(groq_client=groq).evaluate([])
    assert groq.chat_completion.await_count == ProfessorAgent.max_attempts


@pytest.mark.asyncio
async def test_cached_evaluation_is_returned_without_calling_professor():
    session_service, transcript_service = services_with_full_transcript()
    cached = EvaluationResponse.model_validate(VALID_EVALUATION)
    session_service.get_cached_evaluation.return_value = cached
    professor_agent = AsyncMock()

    result = await evaluate_session(
        id=SESSION_ID,
        request=evaluate_request(),
        session_service=session_service,
        transcript_service=transcript_service,
        professor_agent=professor_agent,
        current_user_id="user-1",
    )

    assert result == cached
    session_service.get_cached_evaluation.assert_awaited_once_with(SESSION_ID, 2)
    professor_agent.evaluate.assert_not_awaited()


@pytest.mark.asyncio
async def test_fresh_evaluation_is_saved_for_its_transcript_length():
    session_service, transcript_service = services_with_full_transcript()
    session_service.get_cached_evaluation.return_value = None
    evaluation = EvaluationResponse.model_validate(VALID_EVALUATION)
    professor_agent = AsyncMock()
    professor_agent.evaluate.return_value = evaluation

    result = await evaluate_session(
        id=SESSION_ID,
        request=evaluate_request(),
        session_service=session_service,
        transcript_service=transcript_service,
        professor_agent=professor_agent,
        current_user_id="user-1",
    )

    assert result == evaluation
    session_service.save_evaluation.assert_awaited_once_with(SESSION_ID, 2, evaluation)


@pytest.mark.asyncio
async def test_unusable_professor_output_returns_stable_502_code():
    session_service, transcript_service = services_with_full_transcript()
    session_service.get_cached_evaluation.return_value = None
    professor_agent = AsyncMock()
    professor_agent.evaluate.side_effect = EvaluationFormatError()

    with pytest.raises(HTTPException) as exc:
        await evaluate_session(
            id=SESSION_ID,
            request=evaluate_request(),
            session_service=session_service,
            transcript_service=transcript_service,
            professor_agent=professor_agent,
            current_user_id="user-1",
        )

    assert exc.value.status_code == 502
    assert exc.value.detail == {"code": "EVALUATION_UNAVAILABLE"}
    session_service.save_evaluation.assert_not_awaited()
