import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base
from app.models.entities import Purchase
from app.models.schemas import ProductCreate
from app.services import chat_service
from app.services.chat_service import ChatService
from app.services.product_service import ProductService


class VariablePurchaseConversionTests(unittest.TestCase):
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

    def test_package_contents_are_per_package_and_reuse_requires_confirmation(self) -> None:
        product = ProductService.create_product(self.db, ProductCreate(name="Arandanos"))

        question = ChatService.reply(self.db, "compre 2 bandejas de arandanos")
        self.assertIn("cuanto trae en gramos", ChatService._normalize(question))

        price_question = ChatService.reply(self.db, "125 gramos")
        self.assertIn("cuanto te costo", ChatService._normalize(price_question))
        ChatService.reply(self.db, "un sol cincuenta")

        purchase = self.db.query(Purchase).filter_by(product_id=product.id).one()
        self.db.refresh(product)
        self.assertEqual(purchase.quantity, 2)
        self.assertEqual(purchase.purchase_unit, "bandeja")
        self.assertEqual(purchase.inventory_quantity, 250)
        self.assertEqual(product.stock_current, 250)
        self.assertEqual(
            ProductService.get_purchase_unit_conversion(product, "bandeja"),
            (125, True),
        )

        confirmation = ChatService.reply(self.db, "compre 1 bandeja de arandanos")
        self.assertIn("lo uso", ChatService._normalize(confirmation))
        price_question = ChatService.reply(self.db, "si")
        self.assertIn("cuanto te costo", ChatService._normalize(price_question))
        ChatService.reply(self.db, "omitir")

        self.db.refresh(product)
        self.assertEqual(product.stock_current, 375)
        self.assertEqual(
            self.db.query(Purchase).filter_by(product_id=product.id).count(),
            2,
        )


if __name__ == "__main__":
    unittest.main()
