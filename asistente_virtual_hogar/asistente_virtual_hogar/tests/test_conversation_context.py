import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base
from app.models.schemas import ChatMessage, ProductCreate
from app.routes.chat import chat as chat_route
from app.services.conversation_service import ConversationService
from app.services.openai_service import OpenAIService
from app.services.product_service import ProductService


class ConversationContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary_directory.name, "test.db").as_posix()
        self.engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.session_factory()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self.temporary_directory.cleanup()

    def test_openai_interprets_clear_commands_when_configured(self) -> None:
        with patch("app.routes.chat.OpenAIService.available", return_value=True):
            with patch(
                "app.routes.chat.OpenAIService.interpret",
                return_value="OpenAI interpretó el mensaje.",
            ) as interpret_mock:
                with patch(
                    "app.routes.chat.ChatService.reply",
                    side_effect=AssertionError("Local rules should not run first"),
                ):
                    response = chat_route(
                        ChatMessage(message="agrega tres kilos de arroz"),
                        self.db,
                    )

        self.assertEqual(response.reply, "OpenAI interpretó el mensaje.")
        interpret_mock.assert_called_once()

    def test_chat_status_reports_openai_configuration_without_exposing_key(self) -> None:
        from app.routes.chat import chat_status

        with patch.dict(
            "os.environ",
            {"OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "test-model"},
        ):
            status = chat_status()

        self.assertEqual(
            status,
            {"openai_configured": True, "model": "test-model"},
        )

    def test_followup_interpretation_receives_only_its_conversation_history(self) -> None:
        sugar = ProductService.create_product(
            self.db,
            ProductCreate(name="Azúcar", stock_current=0, unit="kilo"),
        )
        rice = ProductService.create_product(
            self.db,
            ProductCreate(name="Arroz", stock_current=0, unit="kilo"),
        )
        conversation_id = uuid4()

        with patch("app.routes.chat.OpenAIService.available", return_value=False):
            first_response = chat_route(
                ChatMessage(
                    message="agrega 5 kilos de azúcar",
                    conversation_id=conversation_id,
                ),
                self.db,
            )

        self.db.refresh(sugar)
        self.assertEqual(sugar.stock_current, 5)
        self.assertEqual(first_response.conversation_id, conversation_id)

        openai_result = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "action": "add_inventory",
                                "name": "Arroz",
                                "quantity": 3,
                                "unit": "kilo",
                            }
                        )
                    }
                }
            ]
        }
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch(
                "app.services.openai_service.urllib.request.urlopen"
            ) as urlopen_mock:
                urlopen_mock.return_value.__enter__.return_value.read.return_value = (
                    json.dumps(openai_result).encode("utf-8")
                )
                second_response = chat_route(
                    ChatMessage(
                        message="también 3 de arroz",
                        conversation_id=conversation_id,
                    ),
                    self.db,
                )

        self.db.refresh(rice)
        self.assertEqual(rice.stock_current, 3)
        self.assertIn("Arroz", second_response.reply)
        request = urlopen_mock.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        sent_messages = payload["messages"]
        self.assertEqual(
            [message["role"] for message in sent_messages[-3:]],
            ["user", "assistant", "user"],
        )
        self.assertEqual(
            sent_messages[-3]["content"],
            "agrega 5 kilos de azúcar",
        )
        self.assertIn("kilo", sent_messages[-2]["content"].lower())
        self.assertEqual(
            sent_messages[-1]["content"],
            "tambien 3 de arroz",
        )

        self.db.close()
        self.db = self.session_factory()
        self.assertEqual(
            len(ConversationService.get_recent_turns(self.db, conversation_id)),
            4,
        )
        self.assertEqual(
            ConversationService.get_recent_turns(self.db, uuid4()),
            [],
        )
        ConversationService.delete_conversation(self.db, conversation_id)
        self.assertEqual(
            ConversationService.get_recent_turns(self.db, conversation_id),
            [],
        )


if __name__ == "__main__":
    unittest.main()
