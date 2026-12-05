from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.entities import ChatConversation, ChatTurn


class ConversationService:
    MAX_CONTEXT_MESSAGES = 20
    MAX_STORED_MESSAGES = 100

    @staticmethod
    def get_recent_turns(
        db: Session,
        conversation_id: UUID,
    ) -> list[dict[str, str]]:
        turns = (
            db.query(ChatTurn.role, ChatTurn.content)
            .filter(ChatTurn.conversation_id == str(conversation_id))
            .order_by(ChatTurn.id.desc())
            .limit(ConversationService.MAX_CONTEXT_MESSAGES)
            .all()
        )
        return [
            {"role": role, "content": content}
            for role, content in reversed(turns)
        ]

    @staticmethod
    def add_turn(
        db: Session,
        conversation_id: UUID,
        role: str,
        content: str,
    ) -> None:
        if role not in {"user", "assistant"}:
            raise ValueError(f"Unsupported conversation role: {role}")

        conversation_key = str(conversation_id)
        conversation = db.get(ChatConversation, conversation_key)
        if conversation is None:
            conversation = ChatConversation(id=conversation_key)
            db.add(conversation)
            db.flush()

        conversation.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(
            ChatTurn(
                conversation_id=conversation_key,
                role=role,
                content=content,
            )
        )
        db.commit()

        excess_turn_ids = (
            db.query(ChatTurn.id)
            .filter(ChatTurn.conversation_id == conversation_key)
            .order_by(ChatTurn.id.desc())
            .offset(ConversationService.MAX_STORED_MESSAGES)
            .all()
        )
        if excess_turn_ids:
            db.query(ChatTurn).filter(
                ChatTurn.id.in_([turn_id for (turn_id,) in excess_turn_ids])
            ).delete(synchronize_session=False)
            db.commit()

    @staticmethod
    def delete_conversation(db: Session, conversation_id: UUID) -> None:
        conversation = db.get(ChatConversation, str(conversation_id))
        if conversation is not None:
            db.delete(conversation)
            db.commit()
