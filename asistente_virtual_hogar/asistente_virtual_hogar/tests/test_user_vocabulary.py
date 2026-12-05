import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base
from app.models.schemas import ProductCreate
from app.services import chat_service
from app.services.chat_service import ChatService
from app.services.memory_service import MemoryService
from app.services.product_service import ProductService
from app.services.user_vocabulary_service import UserVocabularyService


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


if __name__ == "__main__":
    unittest.main()
