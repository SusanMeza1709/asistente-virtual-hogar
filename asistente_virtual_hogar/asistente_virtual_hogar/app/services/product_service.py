from sqlalchemy.orm import Session

from app.models.entities import Product, ProductPurchaseUnit
from app.models.schemas import ProductCreate, ProductUpdate, PurchaseUnitCreate
from app.services.catalog_service import ProductCatalogService


class ProductService:
    @staticmethod
    def _to_dict(payload, exclude_unset: bool = False) -> dict:
        if hasattr(payload, "model_dump"):
            return payload.model_dump(exclude_unset=exclude_unset)
        return payload.dict(exclude_unset=exclude_unset)

    @staticmethod
    def list_products(db: Session) -> list[Product]:
        return db.query(Product).order_by(Product.name.asc()).all()

    @staticmethod
    def classify_existing_products(db: Session) -> int:
        updated_count = 0
        for product in db.query(Product).all():
            category = ProductCatalogService.infer_category(
                product.name,
                product.category,
            )
            if category and category != product.category:
                product.category = category
                updated_count += 1
        if updated_count:
            db.commit()
        return updated_count

    @staticmethod
    def get_by_id(db: Session, product_id: int) -> Product | None:
        return db.query(Product).filter(Product.id == product_id).first()

    @staticmethod
    def get_by_name(db: Session, name: str) -> Product | None:
        return db.query(Product).filter(Product.name.ilike(name.strip())).first()

    @staticmethod
    def create_product(db: Session, payload: ProductCreate) -> Product:
        values = ProductService._to_dict(payload, exclude_unset=True)
        purchase_units = values.pop("purchase_units", [])
        catalog_defaults = ProductCatalogService.find_defaults(values["name"])
        category = ProductCatalogService.infer_category(
            values["name"],
            values.get("category"),
        )
        if category:
            values["category"] = category
        if catalog_defaults:
            values.setdefault("category", catalog_defaults["category"])
            values.setdefault("unit", catalog_defaults["inventory_unit"])
            values.setdefault("purchase_unit", catalog_defaults["purchase_unit"])
            values.setdefault("conversion_factor", catalog_defaults["conversion_factor"])
            values.setdefault("conversion_is_variable", catalog_defaults["conversion_is_variable"])
        values.setdefault("unit", "unidad")
        values.setdefault("purchase_unit", values["unit"])
        values.setdefault("conversion_factor", None)
        values.setdefault("conversion_is_variable", False)
        values["unit"] = ProductCatalogService.normalize_unit(values["unit"]) or "unidad"
        values["purchase_unit"] = (
            ProductCatalogService.normalize_unit(values["purchase_unit"])
            or values["unit"]
        )

        if purchase_units and "purchase_unit" not in ProductService._to_dict(
            payload, exclude_unset=True
        ):
            selected_default = next(
                (option for option in purchase_units if option.get("is_default")),
                None,
            )
            if selected_default:
                values["purchase_unit"] = (
                    ProductCatalogService.normalize_unit(selected_default["unit"])
                    or values["purchase_unit"]
                )
                values["conversion_factor"] = selected_default.get("conversion_factor")
                values["conversion_is_variable"] = bool(
                    selected_default.get("conversion_is_variable")
                )

        product = Product(**values)
        db.add(product)
        db.flush()
        ProductService._replace_purchase_units(db, product, purchase_units)
        ProductService._sync_default_purchase_unit(db, product)
        db.commit()
        db.refresh(product)
        return product

    @staticmethod
    def update_product(db: Session, product: Product, payload: ProductUpdate) -> Product:
        values = ProductService._to_dict(payload, exclude_unset=True)
        purchase_units = values.pop("purchase_units", None)
        previous_purchase_unit = ProductCatalogService.normalize_unit(
            product.purchase_unit or product.unit
        )
        previous_unit = ProductCatalogService.normalize_unit(product.unit)
        for key, value in values.items():
            if key in ("unit", "purchase_unit"):
                value = ProductCatalogService.normalize_unit(value) or value
            setattr(product, key, value)
        if (
            "unit" in values
            and ProductCatalogService.normalize_unit(product.unit) != previous_unit
            and "purchase_unit" in values
            and ProductCatalogService.normalize_unit(product.purchase_unit)
            != previous_purchase_unit
        ):
            for option in product.purchase_units:
                if option.unit == previous_purchase_unit:
                    option.conversion_factor = None
                    option.conversion_is_variable = True
        if purchase_units is not None:
            ProductService._replace_purchase_units(db, product, purchase_units)
            selected_default = next(
                (
                    option
                    for option in product.purchase_units
                    if option.is_default
                ),
                None,
            )
            if selected_default and "purchase_unit" not in values:
                product.purchase_unit = selected_default.unit
                product.conversion_factor = selected_default.conversion_factor
                product.conversion_is_variable = selected_default.conversion_is_variable
        if purchase_units is not None or any(
            key in values
            for key in ("unit", "purchase_unit", "conversion_factor", "conversion_is_variable")
        ):
            ProductService._sync_default_purchase_unit(db, product)
        db.commit()
        db.refresh(product)
        return product

    @staticmethod
    def _replace_purchase_units(
        db: Session,
        product: Product,
        purchase_units: list[dict] | list[PurchaseUnitCreate],
    ) -> None:
        product.purchase_units.clear()
        db.flush()
        for option in purchase_units:
            values = (
                option.model_dump()
                if hasattr(option, "model_dump")
                else option.dict()
                if hasattr(option, "dict")
                else dict(option)
            )
            unit = ProductCatalogService.normalize_unit(values.get("unit"))
            if unit:
                product.purchase_units.append(
                    ProductPurchaseUnit(
                        unit=unit,
                        conversion_factor=values.get("conversion_factor"),
                        conversion_is_variable=bool(
                            values.get("conversion_is_variable", False)
                        ),
                        is_default=bool(values.get("is_default", False)),
                    )
                )
        db.flush()

    @staticmethod
    def _sync_default_purchase_unit(db: Session, product: Product) -> None:
        default_unit = ProductCatalogService.normalize_unit(
            product.purchase_unit or product.unit
        )
        product.purchase_unit = default_unit or product.unit
        options = product.purchase_units
        default_option = next(
            (option for option in options if option.unit == product.purchase_unit),
            None,
        )
        if not default_option:
            default_option = ProductPurchaseUnit(
                unit=product.purchase_unit,
            )
            product.purchase_units.append(default_option)
        default_option.conversion_factor = product.conversion_factor
        default_option.conversion_is_variable = product.conversion_is_variable
        for option in options:
            option.is_default = option.unit == product.purchase_unit
        db.flush()

    @staticmethod
    def get_purchase_unit_conversion(
        product: Product,
        unit: str,
    ) -> tuple[float | None, bool] | None:
        normalized_unit = ProductCatalogService.normalize_unit(unit)
        if not normalized_unit:
            return None
        for option in product.purchase_units:
            if ProductCatalogService.normalize_unit(option.unit) == normalized_unit:
                return option.conversion_factor, option.conversion_is_variable
        if normalized_unit == ProductCatalogService.normalize_unit(product.purchase_unit):
            return product.conversion_factor, product.conversion_is_variable
        return None

    @staticmethod
    def set_purchase_unit_conversion(
        db: Session,
        product: Product,
        unit: str,
        conversion_factor: float,
        conversion_is_variable: bool,
    ) -> None:
        normalized_unit = ProductCatalogService.normalize_unit(unit)
        if not normalized_unit:
            raise ValueError("A purchase unit is required to save a conversion.")

        option = next(
            (
                option
                for option in product.purchase_units
                if ProductCatalogService.normalize_unit(option.unit) == normalized_unit
            ),
            None,
        )
        if not option:
            option = ProductPurchaseUnit(unit=normalized_unit)
            product.purchase_units.append(option)
        option.conversion_factor = conversion_factor
        option.conversion_is_variable = conversion_is_variable
        is_default = normalized_unit == ProductCatalogService.normalize_unit(
            product.purchase_unit
        )
        option.is_default = is_default
        if is_default:
            product.conversion_factor = conversion_factor
            product.conversion_is_variable = conversion_is_variable
        db.commit()
        db.refresh(product)

    @staticmethod
    def delete_product(db: Session, product: Product) -> None:
        db.delete(product)
        db.commit()
