import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base
from app.models.entities import Product
from app.utils.seed_data import seed_if_empty


class SeedDataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary_directory.name, "test.db").as_posix()
        self.engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        self.db = self.session_factory()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self.temporary_directory.cleanup()

    def test_seed_if_empty_adds_starter_products_once(self) -> None:
        seed_if_empty(self.db)
        self.assertEqual(self.db.query(Product).count(), 2)

        seed_if_empty(self.db)
        self.assertEqual(self.db.query(Product).count(), 2)


if __name__ == "__main__":
    unittest.main()
