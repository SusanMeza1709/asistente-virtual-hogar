import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base
from app.models.entities import Product
from app.models.schemas import ProductCreate
from app.services import chat_service
from app.services.chat_service import ChatService
from app.services.product_service import ProductService


class InventoryCategoryQueryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary_directory.name, "test.db").as_posix()
        self.engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(bind=self.engine)
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        chat_service._PENDING.clear()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self.temporary_directory.cleanup()
        chat_service._PENDING.clear()

    def test_classifies_products_and_filters_by_category_location_and_stock(self) -> None:
        apple = ProductService.create_product(
            self.db,
            ProductCreate(
                name="Manzana roja",
                category="General",
                stock_current=2,
                location="Refrigerador",
            ),
        )
        ProductService.create_product(
            self.db,
            ProductCreate(
                name="Naranja",
                category="General",
                stock_current=0,
                location="Refrigerador",
            ),
        )
        lentils = ProductService.create_product(
            self.db,
            ProductCreate(
                name="Lentejas",
                category="General",
                stock_current=1,
                location="Despensa",
            ),
        )
        ProductService.create_product(
            self.db,
            ProductCreate(
                name="Zanahoria",
                category="General",
                stock_current=3,
                location="Refri",
            ),
        )

        self.assertEqual(apple.category, "Frutas")
        self.assertEqual(lentils.category, "Menestras")

        fruit_reply = ChatService.reply(
            self.db,
            "que frutas tengo en el refrigerador",
        )
        self.assertIn("Manzana roja", fruit_reply)
        self.assertNotIn("Naranja", fruit_reply)
        self.assertNotIn("Lentejas", fruit_reply)
        self.assertNotIn("Zanahoria", fruit_reply)

        vegetable_reply = ChatService.reply(
            self.db,
            "que hortalizas tengo en la refri",
        )
        self.assertIn("Zanahoria", vegetable_reply)
        self.assertNotIn("Manzana roja", vegetable_reply)

        legume_reply = ChatService.reply(self.db, "que legumbres tengo")
        self.assertIn("Lentejas", legume_reply)
        self.assertNotIn("Manzana roja", legume_reply)

    def test_classifies_legacy_products_with_generic_category(self) -> None:
        product = Product(
            name="Papaya",
            category="General",
            unit="unidad",
            stock_current=1,
            stock_minimum=1,
        )
        lentils = Product(
            name="Lentejas",
            category="Abarrotes",
            unit="kilo",
            stock_current=1,
            stock_minimum=1,
        )
        self.db.add_all([product, lentils])
        self.db.commit()

        updated_count = ProductService.classify_existing_products(self.db)
        self.db.refresh(product)
        self.db.refresh(lentils)

        self.assertEqual(updated_count, 2)
        self.assertEqual(product.category, "Frutas")
        self.assertEqual(lentils.category, "Menestras")


if __name__ == "__main__":
    unittest.main()
