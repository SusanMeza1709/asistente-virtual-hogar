from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.schemas import ChatMessage, ChatResponse
from app.services.chat_service import ChatService
from app.services.openai_service import OpenAIService

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("", response_model=ChatResponse)
def chat(payload: ChatMessage, db: Session = Depends(get_db)):
    try:
        local_reply = ChatService.reply(db, payload.message)
        if (
            OpenAIService.available()
            and (
                local_reply.startswith("No te seguí del todo")
                or local_reply.startswith("No logré interpretar")
                or local_reply.startswith("No te entendí bien")
            )
        ):
            ai_reply = OpenAIService.interpret(db, payload.message)
            if ai_reply:
                return ChatResponse(reply=ai_reply)
        return ChatResponse(reply=local_reply)
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return ChatResponse(
            reply=(
                "Tuve un problema interno al procesar ese mensaje. "
                "Inténtalo de nuevo con: 'agrega nombre_del_producto'."
            )
        )
