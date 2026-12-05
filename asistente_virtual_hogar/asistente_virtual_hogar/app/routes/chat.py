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
        contextual_followup = bool(
            history
            and ChatService._contains_any(
                normalized_message,
                (
                    "tambien",
                    "ademas",
                    "lo mismo",
                    "igual que antes",
                    "como antes",
                    "esa unidad",
                    "esa cantidad",
                    "lo anterior",
                ),
            )
        )
        if contextual_followup and OpenAIService.available():
            contextual_reply = OpenAIService.interpret(
                db,
                interpreted_message,
                history,
            )
            if contextual_reply:
                ConversationService.add_turn(
                    db,
                    conversation_id,
                    "assistant",
                    contextual_reply,
                )
                return ChatResponse(
                    reply=contextual_reply,
                    conversation_id=conversation_id,
                )

        local_reply = ChatService.reply(db, payload.message)
        location_intent = ChatService._contains_any(
            normalized_message,
            (
                "ubicacion",
                "lugar",
                "mueve",
                "mover",
                "pon",
                "poner",
                "guarda",
                "guardar",
                "almacena",
                "almacenar",
                "coloca",
                "colocar",
                "deja",
                "dejar",
                "ubica",
                "ubicar",
                "refrigerador",
                "refrigeradora",
                "refri",
                "nevera",
                "frigorifico",
            ),
        )
        unit_intent = ChatService._contains_any(
            normalized_message,
            (
                "unidad",
                "medida",
                "kilo",
                "kilogramo",
                "gramo",
                "litro",
                "mililitro",
                "docena",
                "tarro",
                "caja",
                "paquete",
                "bolsa",
                "botella",
                "lata",
                "frasco",
                "pieza",
                "libra",
                "onza",
            ),
        )
        product_action_intent = ChatService._contains_any(
            normalized_message,
            ChatService.ACTION_ADD + ChatService.ACTION_BUY + ChatService.ACTION_CONSUME,
        )
        unclear_reply = (
            local_reply.startswith("No te seguí del todo")
            or local_reply.startswith("No logré interpretar")
            or local_reply.startswith("No te entendí bien")
        )
        unresolved_product = product_action_intent and local_reply.startswith(
            ("No tengo ", "No encontré ")
        )
        pending_create_interrupted_command = (
            product_action_intent
            and local_reply.startswith("Antes de seguir:")
            and not ChatService._contains_any(
                normalized_message,
                ("si", "no", "cancelar", "cancela", "confirmar", "confirmo"),
            )
        )
        unresolved_location = location_intent and (
            local_reply.startswith("No encontré")
            or local_reply.startswith("Entendí que quieres cambiar una ubicación")
        )
        unresolved_unit = unit_intent and (
            local_reply.startswith("No encontré")
            or local_reply.startswith("Entendí que quieres cambiar la unidad")
        )
        if (
            OpenAIService.available()
            and (
                unclear_reply
                or unresolved_product
                or pending_create_interrupted_command
                or unresolved_location
                or unresolved_unit
            )
        ):
            ai_reply = OpenAIService.interpret(
                db,
                interpreted_message,
                history,
            )
            if ai_reply:
                local_reply = ai_reply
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
