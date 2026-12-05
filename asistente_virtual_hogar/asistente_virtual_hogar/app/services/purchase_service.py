from datetime import datetime

from sqlalchemy.orm import Session

from app.models.entities import Product, Purchase
from app.services.product_service import ProductService
from app.models.schemas import ExpenseSummary
from app.models.schemas import PurchaseCreate
from app.services.catalog_service import ProductCatalogService
from app.services.inventory_service import InventoryService


class PurchaseService:
    @staticmethod
    def list_purchases(db: Session, limit: int | None = None) -> list[Purchase]:
        query = db.query(Purchase).order_by(Purchase.purchased_at.desc())
        if limit is not None:
            query = query.limit(limit)
        return query.all()

    @staticmethod
    def summarize_expenses(db: Session, days: int = 30) -> ExpenseSummary:
        purchases = PurchaseService.list_purchases(db)
        cutoff = datetime.utcnow().timestamp() - (days * 24 * 60 * 60)

        total_amount = 0.0
        purchases_count = 0
        items_with_price = 0

        for purchase in purchases:
            if purchase.purchased_at.timestamp() < cutoff:
                continue
            purchases_count += 1
            if purchase.unit_price is not None:
                total_amount += purchase.unit_price * purchase.quantity
                items_with_price += 1

        return ExpenseSummary(
            total_amount=round(total_amount, 2),
            purchases_count=purchases_count,
            items_with_price=items_with_price,
            period_days=days,
        )

    @staticmethod
    def get_latest_purchase_for_product(db: Session, product: Product) -> Purchase | None:
        return (
            db.query(Purchase)
            .filter(Purchase.product_id == product.id)
            .order_by(Purchase.purchased_at.desc(), Purchase.id.desc())
            .first()
        )

    @staticmethod
    def get_most_expensive_product_by_latest_price(
        db: Session,
    ) -> tuple[Product, float, str] | None:
        products = db.query(Product).order_by(Product.name.asc()).all()
        most_expensive: tuple[Product, float, str] | None = None

        for product in products:
            latest = PurchaseService.get_latest_purchase_for_product(db, product)
            if not latest or latest.unit_price is None:
                continue

            if not most_expensive or latest.unit_price > most_expensive[1]:
                most_expensive = (
                    product,
                    latest.unit_price,
                    latest.purchase_unit or product.purchase_unit or product.unit,
                )

        return most_expensive

    @staticmethod
    def register_purchase(db: Session, product: Product, payload: PurchaseCreate) -> Purchase:
        purchase_unit = ProductCatalogService.normalize_unit(
            payload.purchase_unit or product.purchase_unit or product.unit
        ) or product.purchase_unit or product.unit
        inventory_quantity = payload.inventory_quantity
        if inventory_quantity is None:
            inventory_unit = ProductCatalogService.normalize_unit(product.unit) or product.unit
            if purchase_unit == inventory_unit:
                inventory_quantity = payload.quantity
            else:
                conversion = ProductService.get_purchase_unit_conversion(
                    product,
                    purchase_unit,
                )
                if conversion and conversion[0]:
                    inventory_quantity = payload.quantity * conversion[0]
                else:
                    raise ValueError(
                        f"No puedo convertir {purchase_unit} a {product.unit} para {product.name} "
                        "sin conocer el factor de conversión."
                    )

        purchase = Purchase(
            product_id=product.id,
            quantity=payload.quantity,
            purchase_unit=purchase_unit,
            inventory_quantity=inventory_quantity,
            unit_price=payload.unit_price,
            store=payload.store,
            purchased_at=payload.purchased_at or datetime.utcnow(),
        )
        db.add(purchase)
        db.flush()
        InventoryService.increase_stock(db, product, inventory_quantity)
        db.refresh(purchase)
        return purchase

    @staticmethod
    def set_unit_price_without_stock(db: Session, product: Product, unit_price: float) -> tuple[Purchase, bool]:
        """
        Set price without changing stock.

        Returns (purchase_record, created_reference_record).

        To preserve historical prices, this always creates a reference
        purchase row with quantity=0 and the provided unit price.
        """
        reference = Purchase(
            product_id=product.id,
            quantity=0,
            purchase_unit=product.purchase_unit or product.unit,
            inventory_quantity=0,
            unit_price=unit_price,
            store="ajuste_precio",
            purchased_at=datetime.utcnow(),
        )
        db.add(reference)
        db.flush()
        db.refresh(reference)
        return reference, True
