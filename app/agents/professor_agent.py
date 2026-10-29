import logging
from pydantic import ValidationError
from app.integrations.groq_client import GroqClient
from app.schemas.evaluation import EvaluationResponse
from app.schemas.transcript import MessageResponse

logger = logging.getLogger(__name__)


class EvaluationFormatError(Exception):
    """The model kept returning output that does not match EvaluationResponse."""


class ProfessorAgent:
    # One retry: JSON mode occasionally drops a field, and a second sample
    # usually fixes it without doubling latency for the common case.
    max_attempts = 2

    def __init__(self, groq_client: GroqClient):
        self.client = groq_client
        self.model = "openai/gpt-oss-20b"
        # Prompt disesuaikan mutlak dengan UI Evaluation
        self.system_prompt = """You are a highly analytical communication coach evaluating a conversation transcript between a USER and COGNIFLIP AI.
When writing highlights or descriptions, DO NOT use internal role tags like "STUDENT_AGENT" or "USER" verbatim. Instead, use natural language (e.g., "you", "the AI", "Cogniflip"). Address the USER directly ("You did X well").
You MUST output your response strictly as a JSON object matching this exact schema:
{
  "overall_score": <integer 0-100>,
  "highlights": [
    {"type": "positive", "title": "Strong opening", "description": "..."},
    {"type": "negative", "title": "Tighten the middle", "description": "..."}
  ],
  "breakdown": {
    "clarity": <integer 0-100>,
    "depth": <integer 0-100>,
    "pacing": <integer 0-100>,
    "charisma": <integer 0-100>
  }
}"""

    async def evaluate(self, transcript: list[MessageResponse]) -> EvaluationResponse:
        def get_speaker_name(role: str) -> str:
            return "USER" if role == "user" else "COGNIFLIP AI"

        transcript_text = "\n".join([f"[{msg.created_at}] {get_speaker_name(msg.role)}: {msg.content}" for msg in transcript])
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": f"Evaluate this transcript:\n\n{transcript_text}"}
        ]

        for attempt in range(1, self.max_attempts + 1):
            response_text = await self.client.chat_completion(
                model=self.model,
                messages=messages,
                temperature=0.0,
                response_format={"type": "json_object"}
            )
            try:
                return EvaluationResponse.model_validate_json(response_text or "")
            except ValidationError:
                logger.warning("Professor output failed validation (attempt %s/%s)", attempt, self.max_attempts)

        raise EvaluationFormatError("Professor output did not match the evaluation schema")
