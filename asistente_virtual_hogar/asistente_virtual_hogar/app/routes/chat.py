from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.schemas import ChatMessage, ChatResponse
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService
from app.services.openai_service import OpenAIService
from app.services.user_vocabulary_service import UserVocabularyService

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
):
    ConversationService.delete_conversation(db, conversation_id)
    return Response(status_code=204)


@router.get("/status")
def chat_status():
    configured = OpenAIService.available()
    return {
        "openai_configured": configured,
        "model": OpenAIService.model_name() if configured else None,
    }


@router.post("", response_model=ChatResponse)
def chat(payload: ChatMessage, db: Session = Depends(get_db)):
    conversation_id = payload.conversation_id or uuid4()
    try:
        history = ConversationService.get_recent_turns(db, conversation_id)
        ConversationService.add_turn(
            db,
            conversation_id,
            "user",
            payload.message,
        )
        interpreted_message = UserVocabularyService.apply_to_text(
            db,
            payload.message,
        )
        normalized_message = ChatService._normalize(interpreted_message)
        local_reply = ChatService._try_learn_vocabulary(db, payload.message)

        if local_reply is None:
            pending_reply = ChatService._try_pending_confirmation(
                db,
                normalized_message,
            )
            if pending_reply and not pending_reply.startswith("Antes de seguir:"):
                local_reply = pending_reply
            else:
                ai_reply = None
                if OpenAIService.available():
                    ai_reply = OpenAIService.interpret(
                        db,
                        interpreted_message,
                        history,
                    )
                local_reply = ai_reply or pending_reply or ChatService.reply(
                    db,
                    payload.message,
                )

        ConversationService.add_turn(
            db,
            conversation_id,
            "assistant",
            local_reply,
        )
        return ChatResponse(
            reply=local_reply,
            conversation_id=conversation_id,
        )
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return ChatResponse(
            reply=(
                "Tuve un problema interno al procesar ese mensaje. "
                "Inténtalo de nuevo con: 'agrega nombre_del_producto'."
            ),
            conversation_id=conversation_id,
        )
