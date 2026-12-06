import json
import logging
import math
import os
import re
import urllib.request

from sqlalchemy.orm import Session

from app.models.schemas import MemoryCreate
from app.services.catalog_service import ProductCatalogService
from app.services.memory_service import MemoryService
from app.services.product_service import ProductService
from app.services.user_vocabulary_service import UserVocabularyService
from app.utils.quantity_format import format_quantity_with_unit

logger = logging.getLogger(__name__)


class OpenAIService:
    AUTO_LEARN_CONFIDENCE_THRESHOLD = 0.9
    AUTO_LEARN_STOPWORDS = {
        "a",
        "al",
        "con",
        "de",
        "del",
        "el",
        "ella",
        "en",
        "es",
        "la",
        "las",
        "lo",
        "los",
        "me",
        "mi",
        "para",
        "por",
        "que",
        "se",
        "si",
        "su",
        "tu",
        "un",
        "una",
        "y",
    }

    @staticmethod
    def available() -> bool:
        return bool((os.getenv("OPENAI_API_KEY") or "").strip())

    @staticmethod
    def model_name() -> str:
        return (os.getenv("OPENAI_MODEL") or "").strip() or "gpt-4o-mini"

    @staticmethod
    def _learn_aliases_from_response(
        db: Session,
        message: str,
        suggestions: object,
    ) -> dict[str, str]:
        if not isinstance(suggestions, list):
            return {}

        from app.services.chat_service import ChatService

        normalize = UserVocabularyService.normalize_phrase
        products = ProductService.list_products(db)
        product_names = {normalize(product.name) for product in products}
        category_names = {
            normalize(product.category)
            for product in products
            if product.category
        }
        location_names = {
            normalize(product.location)
            for product in products
            if product.location
        }
        unit_names = {
            normalize(unit)
            for product in products
            for unit in (product.unit, product.purchase_unit)
            if unit
        }
        unit_names.update(
            normalize(option.unit)
            for product in products
            for option in product.purchase_units
        )
        action_names = {
            normalize(value)
            for action_group in (
                ChatService.ACTION_ADD,
                ChatService.ACTION_BUY,
                ChatService.ACTION_CONSUME,
            )
            for value in action_group
        }
        action_names.update(
            normalize(value)
            for value in ChatService.INTENT_TOKEN_ALIASES.values()
        )
        allowed_meanings = (
            product_names
            | category_names
            | action_names
            | location_names
            | unit_names
            | {
                "refrigerador",
                "congelador",
                "cocina",
                "despensa",
                "alacena",
                "kilo",
                "gramo",
                "litro",
                "mililitro",
                "unidad",
                "docena",
                "tarro",
                "caja",
                "paquete",
                "bolsa",
                "botella",
                "lata",
                "frasco",
                "pieza",
                "libra",
                "onza",
            }
        )
        normalized_message = normalize(message)
        existing_aliases = UserVocabularyService.list_aliases(db)
        learned: dict[str, str] = {}

        for suggestion in suggestions[:3]:
            if not isinstance(suggestion, dict):
                continue
            alias = normalize(str(suggestion.get("alias") or ""))
            meaning = normalize(str(suggestion.get("meaning") or ""))
            confidence_value = suggestion.get("confidence")
            if isinstance(confidence_value, bool):
                continue
            try:
                confidence = float(confidence_value)
            except (TypeError, ValueError):
                continue

            if (
                not alias
                or not meaning
                or alias == meaning
                or len(alias) < 2
                or all(
                    word in OpenAIService.AUTO_LEARN_STOPWORDS
                    for word in alias.split()
                )
                or re.search(r"\d", alias)
                or alias in product_names
                or alias in existing_aliases
                or meaning not in allowed_meanings
                or not math.isfinite(confidence)
                or not (
                    OpenAIService.AUTO_LEARN_CONFIDENCE_THRESHOLD
                    <= confidence
                    <= 1
                )
                or not re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalized_message)
            ):
                continue

            UserVocabularyService.learn(db, alias, meaning)
            learned[alias] = meaning
            existing_aliases[alias] = meaning

        return learned

    @staticmethod
    def interpret(
        db: Session,
        message: str,
        conversation_history: list[dict[str, str]] | None = None,
    ) -> str | None:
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
            "Usa el historial reciente para resolver referencias como «también», "
            "«lo mismo» o una unidad omitida solo cuando el contexto sea inequívoco. "
            "Si hay más de una interpretación razonable, usa chat para pedir aclaración "
            "y no modifiques el inventario. "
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
            "También puedes proponer hasta 3 equivalencias nuevas en learned_aliases cuando el "
            "mensaje permita inferir con alta confianza que una palabra o frase del usuario se "
            "refiere a un producto, categoría, acción, unidad o ubicación conocida. Usa alias "
            "exactamente como aparece en el mensaje y meaning como el nombre canónico existente. "
            "No infieras por mera coocurrencia ni inventes significados; si hay duda, devuelve []. "
            "Cada entrada debe tener alias, meaning y confidence entre 0 y 1. "
            "Responde exclusivamente JSON válido con: action, name, quantity, unit, "
            "unit_price, location, memory_key, memory_value, answer, learned_aliases."
        )
        context_message = (
            f"Inventario y preferencias guardadas: {products or 'vacío'}\n"
            f"Catálogo relevante: {catalog_context or 'sin coincidencias'}\n"
            f"Memorias: {memories or 'ninguna'}"
        )
        history_messages = [
            {"role": item["role"], "content": item["content"]}
            for item in (conversation_history or [])[-20:]
            if item.get("role") in {"user", "assistant"}
        ]
        payload = {
            "model": OpenAIService.model_name(),
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "system", "content": context_message},
                *history_messages,
                {"role": "user", "content": message},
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
            logger.warning("OpenAI interpretation failed: %s", exc)
            return None

        logger.info("OpenAI interpreted a message with model %s", payload["model"])
        action = str(parsed.get("action") or "chat").strip().lower()
        name = str(parsed.get("name") or "").strip(" ,.-")[:120]
        learned_aliases = OpenAIService._learn_aliases_from_response(
            db,
            message,
            parsed.get("learned_aliases"),
        )
        name = UserVocabularyService.apply_to_text(db, name)

        if action in {
            "add_inventory",
            "buy",
            "consume",
            "delete_inventory",
            "update_location",
            "update_unit",
        } and name:
            canonical_name = UserVocabularyService.normalize_phrase(name)
            if ChatService._find_product_exact(db, name):
                for alias, meaning in learned_aliases.items():
                    if meaning == canonical_name:
                        ChatService._clear_pending_create_for_alias(db, alias)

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
