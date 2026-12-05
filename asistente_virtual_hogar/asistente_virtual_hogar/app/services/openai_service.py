import json
import logging
import os
import urllib.request

from sqlalchemy.orm import Session

from app.models.schemas import MemoryCreate
from app.services.catalog_service import ProductCatalogService
from app.services.memory_service import MemoryService
from app.services.product_service import ProductService
from app.utils.quantity_format import format_quantity_with_unit

logger = logging.getLogger(__name__)


class OpenAIService:
    @staticmethod
    def available() -> bool:
        return bool((os.getenv("OPENAI_API_KEY") or "").strip())

    @staticmethod
    def interpret(db: Session, message: str) -> str | None:
        api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if not api_key:
            return None

        from app.services.chat_service import ChatService

        products = ", ".join(
            (
                f"{product.name} (categoría: "
                f"{ProductCatalogService.infer_category(product.name, product.category) or 'sin clasificar'}; "
                "stock: "
                f"{format_quantity_with_unit(product.stock_current, product.unit)}; "
                f"compra: {product.purchase_unit or product.unit}; "
                f"inventario: {product.unit}; "
                f"factor: {product.conversion_factor or 'sin configurar'}"
                f"{', variable' if product.conversion_is_variable else ''}; "
                "presentaciones: "
                + ", ".join(
                    f"{option.unit}={option.conversion_factor or 'variable'}"
                    for option in product.purchase_units
                )
                + ")"
            )
            for product in ProductService.list_products(db)
        )[:3000]
        catalog_context = ProductCatalogService.format_context(
            ProductCatalogService.relevant_entries(message)
        )[:1800]
        memories = "\n".join(
            f"- {item.key}: {item.value}"
            for item in MemoryService.list_items(db)
        )[:2000]

        allowed = (
            "add_inventory, buy, consume, delete_inventory, update_location, update_unit, unit_options, "
            "save_memory, inventory_query, shopping_list, expense_query, "
            "daily_summary, recipe, chat"
        )
        prompt = (
            "Eres el intérprete de un asistente doméstico peruano. Convierte el mensaje "
            "en JSON y usa una sola acción de esta lista: "
            f"{allowed}. No inventes cantidades; usa 1 si no se indicó. "
            "update_unit requiere name y unit; interpreta sinónimos y unidades coloquiales "
            "como kilos, gramos, litros, unidades, cajas o paquetes. "
            "Usa el catálogo como guía inicial de categorías y unidades, pero prioriza "
            "la configuración guardada para el producto. No inventes factores marcados "
            "como variables; si el usuario los confirma o corrige, usa ese valor guardado. "
            "La unidad de compra y la unidad de inventario pueden ser distintas. "
            "Para consultas por categoría, respeta la categoría del inventario y muestra solo "
            "productos con stock mayor que cero; si se indica una ubicación, filtra también por ella. "
            "Si el usuario quiere cambiar o elegir una unidad pero no indica la unidad destino, "
            "usa unit_options con el nombre del producto; no elijas ni cambies la unidad por tu cuenta. "
            "Interpreta paráfrasis, sinónimos y formas coloquiales; no exijas que el usuario "
            "use una frase exacta. Para update_location, identifica el producto y el nuevo "
            "lugar solo si ambos están claros en el mensaje, y usa el nombre del inventario "
            "cuando haya una coincidencia inequívoca. Nunca inventes el producto ni el lugar. "
            "Para add_inventory, buy y consume extrae name y quantity. buy registra una compra; "
            "consume descuenta stock. update_location requiere name y location. "
            "save_memory requiere memory_key y memory_value. Para chat usa answer. "
            "Responde exclusivamente JSON válido con: action, name, quantity, unit, "
            "unit_price, location, memory_key, memory_value, answer."
        )
        payload = {
            "model": (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip(),
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": (
                        f"Inventario y preferencias guardadas: {products or 'vacío'}\n"
                        f"Catálogo relevante: {catalog_context or 'sin coincidencias'}\n"
                        f"Memorias: {memories or 'ninguna'}\nMensaje: {message}"
                    ),
                },
            ],
        }
        request = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
        )
        request.add_header("Authorization", f"Bearer {api_key}")
        request.add_header("Content-Type", "application/json")

        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))
            parsed = json.loads(result["choices"][0]["message"]["content"])
        except Exception as exc:
            logger.warning("OpenAI fallback failed: %s", exc)
            return None

        action = str(parsed.get("action") or "chat").strip().lower()
        name = str(parsed.get("name") or "").strip(" ,.-")[:120]
        try:
            quantity = max(1.0, min(float(parsed.get("quantity") or 1), 1_000_000.0))
        except (TypeError, ValueError):
            quantity = 1.0
        qty_text = ChatService._fmt_num(quantity)
        input_unit = str(parsed.get("unit") or "").strip(" ,.-")[:30]

        if action == "add_inventory" and name:
            canonical = (
                f"agrega {qty_text} {input_unit} {name}"
                if input_unit
                else f"agrega {qty_text} {name}"
            )
            return ChatService._try_add_or_create(db, canonical, ChatService._normalize(canonical))

        if action == "buy" and name:
            canonical = (
                f"comprar {qty_text} {input_unit} {name}"
                if input_unit
                else f"comprar {qty_text} {name}"
            )
            try:
                unit_price = float(parsed.get("unit_price"))
            except (TypeError, ValueError):
                unit_price = None
            if unit_price is not None and unit_price >= 0:
                canonical += f" me costo {unit_price:g}"
            return ChatService._try_buy_or_consume(db, canonical, ChatService._normalize(canonical), consume=False)

        if action == "consume" and name:
            canonical = f"consumir {qty_text} {name}"
            return ChatService._try_buy_or_consume(db, canonical, ChatService._normalize(canonical), consume=True)

        if action == "delete_inventory" and name:
            canonical = f"eliminar {name} del inventario"
            return ChatService._try_delete_product(db, ChatService._normalize(canonical))

        if action == "update_location" and name:
            location = str(parsed.get("location") or "").strip(" ,.-")[:50]
            if location:
                canonical = f"cambia la ubicacion de {name} a {location}"
                return ChatService._try_update_location(db, ChatService._normalize(canonical))

        if action == "update_unit" and name:
            unit = str(parsed.get("unit") or "").strip(" ,.-")[:20]
            if unit:
                canonical = f"cambia la unidad de {name} a {unit}"
                return ChatService._try_update_product_unit(db, ChatService._normalize(canonical))
            return ChatService._try_update_product_unit(
                db, ChatService._normalize(f"cambia la unidad de {name}")
            )

        if action == "unit_options" and name:
            return ChatService._try_update_product_unit(
                db, ChatService._normalize(f"cambia la unidad de {name}")
            )

        if action == "save_memory":
            key = str(parsed.get("memory_key") or "").strip(" ,.-")[:120]
            value = str(parsed.get("memory_value") or "").strip()[:500]
            if key and value:
                item = MemoryService.save_item(db, MemoryCreate(key=key, value=value))
                return f"Perfecto, lo recordaré: {item.key} = {item.value}."

        if action == "inventory_query":
            return ChatService._build_inventory_reply(db)
        if action == "shopping_list":
            return ChatService._build_shopping_list_reply(db)
        if action == "expense_query":
            return ChatService._build_expense_reply(db)
        if action == "daily_summary":
            return ChatService._build_daily_summary_reply(db)
        if action == "recipe":
            return ChatService._build_recipes_reply(db, ChatService._normalize(message))

        answer = str(parsed.get("answer") or "").strip()
        return answer[:1000] if answer else None
