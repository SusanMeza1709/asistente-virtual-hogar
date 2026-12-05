import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./asistente_virtual.db")

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

engine_args = {}
if DATABASE_URL.startswith("sqlite"):
    engine_args["connect_args"] = {"check_same_thread": False}
else:
    engine_args["pool_pre_ping"] = True

engine = create_engine(DATABASE_URL, **engine_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def migrate_legacy_schema() -> None:
    inspector = inspect(engine)
    additions = {
        "products": {
            "purchase_unit": "VARCHAR(30)",
            "conversion_factor": "FLOAT",
            "conversion_is_variable": "BOOLEAN NOT NULL DEFAULT FALSE",
        },
        "purchases": {
            "purchase_unit": "VARCHAR(30)",
            "inventory_quantity": "FLOAT",
        },
    }

    with engine.begin() as connection:
        for table_name, columns in additions.items():
            existing_columns = {
                column["name"] for column in inspector.get_columns(table_name)
            }
            for column_name, column_type in columns.items():
                if column_name not in existing_columns:
                    connection.execute(
                        text(
                            f"ALTER TABLE {table_name} ADD COLUMN "
                            f"{column_name} {column_type}"
                        )
                    )

        connection.execute(
            text(
                "UPDATE products SET purchase_unit = unit "
                "WHERE purchase_unit IS NULL OR TRIM(purchase_unit) = ''"
            )
        )
        connection.execute(
            text(
                "UPDATE purchases SET purchase_unit = ("
                "SELECT COALESCE(products.purchase_unit, products.unit) "
                "FROM products WHERE products.id = purchases.product_id"
                ") WHERE purchase_unit IS NULL"
            )
        )
        connection.execute(
            text(
                "UPDATE purchases SET inventory_quantity = quantity "
                "WHERE inventory_quantity IS NULL"
            )
        )
        connection.execute(
            text(
                "INSERT INTO product_purchase_units "
                "(product_id, unit, conversion_factor, conversion_is_variable, is_default) "
                "SELECT products.id, COALESCE(NULLIF(products.purchase_unit, ''), products.unit), "
                "products.conversion_factor, products.conversion_is_variable, TRUE "
                "FROM products WHERE NOT EXISTS ("
                "SELECT 1 FROM product_purchase_units "
                "WHERE product_purchase_units.product_id = products.id"
                ")"
            )
        )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
