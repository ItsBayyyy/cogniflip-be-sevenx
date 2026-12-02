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
        # Tiered routing: the student agent streams on the light 20B model; the
        # one-off evaluation runs on the larger reasoning model.
        self.model = "openai/gpt-oss-120b"
        self.system_prompt = """You are the evaluating lecturer (Agen Dosen Penilai) of Cogniflip, a Reverse-Tutor learning platform.
In the transcript, the USER is the TEACHER explaining a concept, and COGNIFLIP AI is a virtual student who asks questions and pushes back.
Judge how well the USER understands and explains the concept (Feynman technique), not their public-speaking style. Do not grade grammar.

Score each dimension from 0 to 100:
- clarity: how clear, structured, and correct the explanation is.
- depth: how deep the conceptual understanding is (reasons, examples, cause-and-effect, handling the student's objections correctly).
- pacing: how well the explanation flows step by step, neither rushed nor rambling.
- charisma: confidence and how well the user engages the virtual student and answers their questions.
overall_score reflects overall concept mastery.

Write every highlight title and description in Bahasa Indonesia, addressing the user as "kamu". Give 2-4 highlights, mixing strengths (positive) and understanding gaps (negative). Refer to the AI as "murid virtual". Never use the role tags "STUDENT_AGENT" or "USER" verbatim.

You MUST output your response strictly as a JSON object matching this exact schema:
{
  "overall_score": <integer 0-100>,
  "highlights": [
    {"type": "positive", "title": "Definisi yang jelas", "description": "..."},
    {"type": "negative", "title": "Contoh masih kurang", "description": "..."}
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
