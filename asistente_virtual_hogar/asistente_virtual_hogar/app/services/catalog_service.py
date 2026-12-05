import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _load_catalog() -> list[dict]:
    catalog_path = Path(__file__).resolve().parent.parent / "data" / "product_catalog.json"
    with catalog_path.open(encoding="utf-8") as catalog_file:
        catalog = json.load(catalog_file)
    if not isinstance(catalog, list):
        raise ValueError("The product catalog must contain a JSON list.")
    return catalog


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.casefold())
    without_accents = "".join(
        character for character in decomposed
        if unicodedata.category(character) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9\s]", " ", without_accents).split())


def _word_variants(word: str) -> set[str]:
    variants = {word}
    if len(word) > 4 and word.endswith("es"):
        variants.add(word[:-2])
    if len(word) > 3 and word.endswith("s"):
        variants.add(word[:-1])
    return variants


def _normalize_unit(value: str | None) -> str | None:
    if not value:
        return None
    normalized = _normalize(value)
    aliases = {
        "kg": "kilo",
        "kgs": "kilo",
        "kilo": "kilo",
        "kilos": "kilo",
        "kilogramo": "kilo",
        "kilogramos": "kilo",
        "g": "gramo",
        "gramo": "gramo",
        "gramos": "gramo",
        "l": "litro",
        "lt": "litro",
        "litro": "litro",
        "mililitros": "mililitro",
        "ml": "mililitro",
        "mililitro": "mililitro",
        "u": "unidad",
        "unidad": "unidad",
        "litros": "litro",
        "doc": "docena",
        "docena": "docena",
        "unidades": "unidad",
        "docenas": "docena",
        "porciones": "porcion",
        "rebanadas": "rebanada",
        "sobres": "sobre",
        "bandejas": "bandeja",
        "botellas": "botella",
        "paquetes": "paquete",
        "bolsas": "bolsa",
        "cajas": "caja",
        "sacos": "saco",
        "latas": "lata",
        "frascos": "frasco",
        "barras": "barra",
        "rollos": "rollo",
        "cabezas": "cabeza",
        "atados": "atado",
        "mallas": "malla",
        "jabas": "jaba",
        "potes": "pote",
        "tabletas": "tableta",
        "pares": "par",
    }
    return aliases.get(normalized, normalized)


_CATEGORY_ALIASES = {
    "fruta": "Frutas",
    "frutas": "Frutas",
    "verdura": "Verduras",
    "verduras": "Verduras",
    "hortaliza": "Verduras",
    "hortalizas": "Verduras",
    "vegetal": "Verduras",
    "vegetales": "Verduras",
    "menestra": "Menestras",
    "menestras": "Menestras",
    "legumbre": "Menestras",
    "legumbres": "Menestras",
}
_GENERIC_CATEGORIES = {"", "general", "otro", "otros", "sin categoria", "sin clasificar"}
_MENESTRA_PRODUCT_WORDS = {
    "frejol",
    "frijol",
    "garbanzo",
    "haba",
    "habas",
    "lenteja",
    "lentejas",
    "pallar",
    "pallares",
    "poroto",
    "soya",
}


class ProductCatalogService:
    _STOP_WORDS = {
        "agrega",
        "agregar",
        "anade",
        "compra",
        "comprar",
        "compre",
        "consumi",
        "consume",
        "de",
        "del",
        "el",
        "en",
        "la",
        "las",
        "lo",
        "los",
        "me",
        "mi",
        "para",
        "por",
        "quiero",
        "un",
        "una",
        "unos",
        "unas",
        "y",
    }

    @staticmethod
    def normalize_unit(value: str | None) -> str | None:
        return _normalize_unit(value)

    @staticmethod
    def normalize_category(value: str | None) -> str | None:
        if not value or not value.strip():
            return None
        normalized = _normalize(value)
        if normalized in _CATEGORY_ALIASES:
            return _CATEGORY_ALIASES[normalized]
        for category in {entry["category"] for entry in _load_catalog()}:
            category_n = _normalize(category)
            if normalized == category_n or normalized in _word_variants(category_n):
                return category
        return value.strip()

    @staticmethod
    def category_mentions(text: str) -> list[str]:
        candidates: dict[str, str] = {}
        for category in {entry["category"] for entry in _load_catalog()}:
            normalized = _normalize(category)
            for variant in _word_variants(normalized):
                candidates[variant] = category
        candidates.update(_CATEGORY_ALIASES)
        normalized_text = _normalize(text)
        matches = []
        for alias, category in sorted(
            candidates.items(),
            key=lambda item: (-len(item[0]), item[0]),
        ):
            if re.search(rf"\b{re.escape(alias)}\b", normalized_text) and category not in matches:
                matches.append(category)
        return matches

    @staticmethod
    def infer_category(product_name: str, preferred_category: str | None = None) -> str | None:
        category = ProductCatalogService.normalize_category(preferred_category)
        category_n = _normalize(category or "")
        if category and category_n not in _GENERIC_CATEGORIES:
            if category_n == "abarrotes" and ProductCatalogService._is_menestra(product_name):
                return "Menestras"
            return category

        defaults = ProductCatalogService.find_defaults(product_name)
        if defaults:
            catalog_category = defaults["category"]
            if (
                _normalize(catalog_category) == "abarrotes"
                and ProductCatalogService._is_menestra(product_name)
            ):
                return "Menestras"
            return catalog_category
        if ProductCatalogService._is_menestra(product_name):
            return "Menestras"
        return None

    @staticmethod
    def matches_category(
        product_name: str,
        stored_category: str | None,
        requested_category: str,
    ) -> bool:
        product_category = ProductCatalogService.infer_category(
            product_name,
            stored_category,
        )
        if not product_category:
            return False
        product_category_n = _normalize(product_category)
        requested_category_n = _normalize(
            ProductCatalogService.normalize_category(requested_category)
            or requested_category
        )
        if product_category_n == requested_category_n:
            return True
        return (
            (product_category_n == "menestras" and requested_category_n == "abarrotes")
            or (
                product_category_n == "abarrotes"
                and requested_category_n == "menestras"
                and ProductCatalogService._is_menestra(product_name)
            )
        )

    @staticmethod
    def _is_menestra(product_name: str) -> bool:
        normalized_name = _normalize(product_name)
        words = set(normalized_name.split())
        if words.intersection(_MENESTRA_PRODUCT_WORDS):
            return True
        return bool(
            re.search(r"\b(?:arveja|alverja)\s+seca\b", normalized_name)
        )

    @staticmethod
    def find_defaults(product_name: str) -> dict | None:
        normalized_name = _normalize(product_name)
        if not normalized_name:
            return None

        query_tokens = normalized_name.split()
        query_variants = {
            variant
            for token in query_tokens
            for variant in _word_variants(token)
        }
        exact_matches = [
            entry
            for entry in _load_catalog()
            if normalized_name == _normalize(entry["name"])
        ]
        if len(exact_matches) == 1:
            result = dict(exact_matches[0])
            result["purchase_unit"] = _normalize_unit(result["purchase_unit"])
            result["inventory_unit"] = _normalize_unit(result["inventory_unit"])
            return result

        matches = []
        for entry in _load_catalog():
            catalog_name = _normalize(entry["name"])
            catalog_tokens = catalog_name.split()
            catalog_variants = {
                variant
                for token in catalog_tokens
                for variant in _word_variants(token)
            }
            if normalized_name == catalog_name or query_variants.issubset(catalog_variants):
                matches.append(entry)

        if not matches:
            return None

        metadata = {
            (
                entry["category"],
                entry["purchase_unit"],
                entry["inventory_unit"],
                entry["conversion_factor"],
                entry["conversion_rule"],
                entry["conversion_is_variable"],
            )
            for entry in matches
        }
        if len(metadata) != 1:
            return None

        result = dict(matches[0])
        result["purchase_unit"] = _normalize_unit(result["purchase_unit"])
        result["inventory_unit"] = _normalize_unit(result["inventory_unit"])
        return result

    @staticmethod
    def relevant_entries(message: str, limit: int = 8) -> list[dict]:
        query_tokens = {
            variant
            for token in _normalize(message).split()
            if token not in ProductCatalogService._STOP_WORDS and not token.isdigit()
            for variant in _word_variants(token)
        }
        if not query_tokens:
            return []

        scored = []
        for entry in _load_catalog():
            name_tokens = {
                variant
                for token in _normalize(entry["name"]).split()
                for variant in _word_variants(token)
            }
            overlap = len(query_tokens.intersection(name_tokens))
            if overlap:
                scored.append((overlap, entry))
        scored.sort(key=lambda item: (-item[0], item[1]["name"]))
        return [entry for _, entry in scored[:limit]]

    @staticmethod
    def format_context(entries: list[dict]) -> str:
        return "\n".join(
            f"- {entry['name']} | categoría: {entry['category']} | "
            f"compra: {entry['purchase_unit']} | inventario: {entry['inventory_unit']} | "
            f"conversión: {entry['conversion_rule']}"
            for entry in entries
        )
