from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.schemas import ChatMessage, ChatResponse
from app.services.chat_service import ChatService
from app.services.openai_service import OpenAIService
from app.services.user_vocabulary_service import UserVocabularyService

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("", response_model=ChatResponse)
def chat(payload: ChatMessage, db: Session = Depends(get_db)):
    try:
        local_reply = ChatService.reply(db, payload.message)
        interpreted_message = UserVocabularyService.apply_to_text(
            db,
            payload.message,
        )
        normalized_message = ChatService._normalize(interpreted_message)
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
            ai_reply = OpenAIService.interpret(db, interpreted_message)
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
