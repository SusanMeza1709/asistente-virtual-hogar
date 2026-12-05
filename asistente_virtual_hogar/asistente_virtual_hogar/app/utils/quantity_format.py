def format_unit(unit: str, quantity: float) -> str:
    value = float(quantity)
    normalized = (unit or "").strip().lower()
    if not normalized:
        return ""

    singular_forms = {
        "u": "unidad",
        "kg": "kilo",
        "kgs": "kilo",
        "g": "gramo",
        "lt": "litro",
        "l": "litro",
        "kilogramos": "kilogramo",
        "mililitros": "mililitro",
        "centimetros": "centimetro",
        "centímetros": "centímetro",
        "metros": "metro",
        "libras": "libra",
        "onzas": "onza",
        "tazas": "taza",
        "vasos": "vaso",
        "sacos": "saco",
        "tabletas": "tableta",
        "unidades": "unidad",
        "kilos": "kilo",
        "gramos": "gramo",
        "litros": "litro",
        "docenas": "docena",
        "tarros": "tarro",
        "piezas": "pieza",
        "paquetes": "paquete",
        "botellas": "botella",
        "latas": "lata",
        "bolsas": "bolsa",
        "cajas": "caja",
        "sobres": "sobre",
        "frascos": "frasco",
        "dientes": "diente",
        "barras": "barra",
        "rebanadas": "rebanada",
        "rollos": "rollo",
        "bandejas": "bandeja",
        "porciones": "porción",
    }
    singular = singular_forms.get(normalized)
    if singular is None:
        vowels = "aeiouáéíóú"
        if normalized.endswith("ces"):
            singular = normalized[:-3] + "z"
        elif (
            normalized.endswith("es")
            and len(normalized) > 4
            and normalized[-3] not in vowels
            and normalized[-4] in vowels
        ):
            singular = normalized[:-2]
        elif len(normalized) > 2 and normalized.endswith("s") and normalized[-2] in vowels:
            singular = normalized[:-1]
        else:
            singular = normalized

    if abs(value - 1.0) < 1e-9:
        inflected = singular
    elif singular.endswith("z"):
        inflected = singular[:-1] + "ces"
    elif singular.endswith("ón"):
        inflected = singular[:-2] + "ones"
    elif singular.endswith(("a", "e", "i", "o", "u", "á", "é", "ó")):
        inflected = singular + "s"
    else:
        inflected = singular + "es"

    return inflected


def format_quantity_with_unit(quantity: float, unit: str) -> str:
    value = float(quantity)
    inflected = format_unit(unit, value)
    if not inflected:
        return _format_number(value)
    return f"{_format_number(value)} {inflected}"


def _format_number(value: float) -> str:
    if value.is_integer():
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")
