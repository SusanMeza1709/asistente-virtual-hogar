import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base
from app.models.entities import MemoryItem
from app.models.schemas import ChatMessage, ProductCreate
from app.services import chat_service
from app.services.chat_service import ChatService
from app.services.memory_service import MemoryService
from app.services.openai_service import OpenAIService
from app.services.product_service import ProductService
from app.services.user_vocabulary_service import UserVocabularyService
from app.routes.chat import chat as chat_route


class UserVocabularyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary_directory.name, "test.db").as_posix()
        self.engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.db = self.session_factory()
        chat_service._PENDING.clear()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self.temporary_directory.cleanup()
        chat_service._PENDING.clear()

    @staticmethod
    def _openai_response(parsed: dict):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {
                "choices": [
                    {"message": {"content": json.dumps(parsed)}}
                ]
            }
        ).encode("utf-8")
        return patch(
            "app.services.openai_service.urllib.request.urlopen",
            return_value=response,
        )

    def test_learned_words_are_reused_for_product_and_location_queries(self) -> None:
        apple = ProductService.create_product(
            self.db,
            ProductCreate(
                name="Manzana roja",
                stock_current=1,
                location="Refrigerador",
            ),
        )

        learned_product = ChatService.reply(
            self.db,
            "cuando diga manzanita, me refiero a manzana roja",
        )
        self.assertIn("aprendi", ChatService._normalize(learned_product))

        add_reply = ChatService.reply(self.db, "agrega 2 manzanitas")
        self.assertIn("manzana roja", ChatService._normalize(add_reply))
        self.db.refresh(apple)
        self.assertEqual(apple.stock_current, 3)

        ChatService.reply(
            self.db,
            "cuando diga suma, me refiero a agrega",
        )
        ChatService.reply(self.db, "suma 1 manzanita")
        self.db.refresh(apple)
        self.assertEqual(apple.stock_current, 4)

        learned_location = ChatService.reply(
            self.db,
            "cuando diga hielera, me refiero a refrigerador",
        )
        self.assertIn("aprendi", ChatService._normalize(learned_location))

        self.db.close()
        self.db = self.session_factory()
        query_reply = ChatService.reply(
            self.db,
            "que frutas tengo en la hielera",
        )
        self.assertIn("Manzana roja", query_reply)
        self.assertEqual(
            UserVocabularyService.list_aliases(self.db),
            {
                "hielera": "refrigerador",
                "manzanita": "manzana roja",
                "suma": "agrega",
            },
        )
        self.assertFalse(
            any(item.key.startswith("user-vocabulary:") for item in MemoryService.list_items(self.db))
        )

    def test_openai_learns_a_verified_alias_and_uses_it_for_consumption(self) -> None:
        eggs = ProductService.create_product(
            self.db,
            ProductCreate(name="Huevos", stock_current=4, unit="unidad"),
        )
        ChatService._set_pending_action(
            self.db,
            "create_product",
            name="huevito",
        )
        parsed = {
            "action": "consume",
            "name": "huevito",
            "quantity": 1,
            "learned_aliases": [
                {"alias": "huevito", "meaning": "Huevos", "confidence": 0.96}
            ],
        }

        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with self._openai_response(parsed):
                result = chat_route(ChatMessage(message="consumí un huevito"), self.db)

        self.db.refresh(eggs)
        self.assertEqual(eggs.stock_current, 3, result.reply)
        self.assertEqual(UserVocabularyService.list_aliases(self.db), {"huevito": "huevos"})
        self.assertIsNone(
            self.db.query(MemoryItem).filter_by(key="__pending_create__").first()
        )
        self.assertNotEqual(result.reply, "No encontré 'huevito' en el inventario.")

        self.db.close()
        self.db = self.session_factory()
        self.assertEqual(
            UserVocabularyService.apply_to_text(self.db, "consumí un huevito"),
            "consumi un huevos",
        )

    def test_unknown_add_alias_updates_existing_product_and_is_reused(self) -> None:
        eggs = ProductService.create_product(
            self.db,
            ProductCreate(name="Huevos", stock_current=4, unit="unidad"),
        )
        parsed = {
            "action": "add_inventory",
            "name": "huevitos",
            "quantity": 3,
            "learned_aliases": [
                {"alias": "huevito", "meaning": "Huevos", "confidence": 0.96}
            ],
        }

        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with self._openai_response(parsed) as urlopen_mock:
                first_result = chat_route(
                    ChatMessage(message="agrega 3 huevito"),
                    self.db,
                )
                urlopen_mock.return_value.__enter__.return_value.read.return_value = (
                    json.dumps(
                        {
                            "choices": [
                                {
                                    "message": {
                                        "content": json.dumps(
                                            {
                                                "action": "add_inventory",
                                                "name": "huevitos",
                                                "quantity": 2,
                                            }
                                        )
                                    }
                                }
                            ]
                        }
                    ).encode("utf-8")
                )
                second_result = chat_route(
                    ChatMessage(message="agrega 2 huevitos"),
                    self.db,
                )

        self.db.refresh(eggs)
        self.assertEqual(eggs.stock_current, 9)
        self.assertIn("Huevos", first_result.reply)
        self.assertIn("Huevos", second_result.reply)
        self.assertEqual(urlopen_mock.call_count, 2)
        self.assertEqual(UserVocabularyService.list_aliases(self.db), {"huevito": "huevos"})
        self.assertIsNone(
            self.db.query(MemoryItem).filter_by(key="__pending_create__").first()
        )

    def test_auto_learning_rejects_low_confidence_unknown_and_canonical_aliases(self) -> None:
        ProductService.create_product(
            self.db,
            ProductCreate(name="Huevos", stock_current=4),
        )
        learned = OpenAIService._learn_aliases_from_response(
            self.db,
            "consumí huevito huevazo huevos",
            [
                {"alias": "huevito", "meaning": "Huevos", "confidence": 0.89},
                {
                    "alias": "huevazo",
                    "meaning": "Producto inventado",
                    "confidence": 0.99,
                },
                {"alias": "huevos", "meaning": "Huevos", "confidence": 0.99},
            ],
        )

        self.assertEqual(learned, {})
        self.assertEqual(UserVocabularyService.list_aliases(self.db), {})


if __name__ == "__main__":
    unittest.main()
