from fastapi import APIRouter, Depends, HTTPException

from app.agents import RecruitmentReActAgent
from app.api.dependencies import get_agent
from app.schemas import ChatRequest, ChatResponse, ChatTraceStep
from app.utils.web_chat import is_web_chat


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    agent: RecruitmentReActAgent = Depends(get_agent),
) -> ChatResponse:
    if is_web_chat(request.session_id):
        raise HTTPException(status_code=403, detail="Hãy sử dụng phiên kiểm thử riêng")
    try:
        result = agent.run(request.message, request.session_id)
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    return ChatResponse(
        message=result.answer,
        session_id=result.session_id,
        steps=result.steps,
        selected_action=result.selected_action,
        reason_summary=result.reason_summary,
        execution_trace=result.execution_trace,
        trace=[
            ChatTraceStep(
                order=index,
                tool=item.tool,
                success=item.success,
                error=item.error,
            )
            for index, item in enumerate(result.tool_trace, start=1)
        ],
    )
