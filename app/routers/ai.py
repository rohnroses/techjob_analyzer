from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from groq import RateLimitError
from pydantic import BaseModel

from app.deps import CurrentUser, DbDep
from app.services.ai import stream_answer

router = APIRouter(prefix="/ai", tags=["ai"])

CHART_SENTINEL = "\x00CHART\x00"


class ChatRequest(BaseModel):
    question: str
    source: str = "all"


@router.post("/chat")
async def chat(payload: ChatRequest, db: DbDep, current_user: CurrentUser):
    async def generator():
        text_chunks: list[str] = []
        chart_json: str | None = None

        try:
            async for chunk in stream_answer(payload.question, db, payload.source):
                if chunk.startswith(CHART_SENTINEL):
                    chart_json = chunk[len(CHART_SENTINEL):]
                else:
                    text_chunks.append(chunk)
        except RateLimitError:
            text_chunks = [
                "AI временно недоступен: исчерпан лимит Groq по токенам. "
                "Попробуйте позже или используйте вкладки аналитики без AI."
            ]
            chart_json = None
        except Exception:
            text_chunks = [
                "AI временно недоступен из-за ошибки на сервере. "
                "Попробуйте позже."
            ]
            chart_json = None

        if text_chunks:
            yield f"data: {''.join(text_chunks)}\n\n"
        if chart_json:
            yield f"chart: {chart_json}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(generator(), media_type="text/event-stream")
