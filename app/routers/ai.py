import json
import logging

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from groq import RateLimitError
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

from app.core.cache import is_rate_limited
from app.deps import CurrentUser, DbDep
from app.services.ai import stream_answer

router = APIRouter(prefix="/ai", tags=["ai"])

CHART_SENTINEL = "\x00CHART\x00"


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    source: str = Field("all", pattern="^(all|hh|telegram)$")


@router.post("/chat")
async def chat(payload: ChatRequest, db: DbDep, current_user: CurrentUser):
    rate_key = f"rate_limit:ai_chat:{current_user.id}"
    if await is_rate_limited(rate_key, limit=10, window_seconds=60):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много запросов. Подождите минуту.",
        )
    async def generator():
        chart_json: str | None = None

        try:
            async for chunk in stream_answer(payload.question, db, payload.source):
                if chunk.startswith(CHART_SENTINEL):
                    chart_json = chunk[len(CHART_SENTINEL):]
                else:
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        except RateLimitError:
            yield (
                "data: "
                + json.dumps(
                    "AI временно недоступен: исчерпан лимит Groq по токенам. "
                    "Попробуйте позже или используйте вкладки аналитики без AI.",
                    ensure_ascii=False,
                )
                + "\n\n"
            )
        except Exception as e:
            logger.error("AI chat unhandled error: %s", e, exc_info=True)
            yield f"data: {json.dumps('AI временно недоступен из-за ошибки на сервере. Попробуйте позже.', ensure_ascii=False)}\n\n"

        if chart_json:
            yield f"chart: {chart_json}\n\n"
        yield f"data: {json.dumps('[DONE]')}\n\n"

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )
