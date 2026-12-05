import re
import unicodedata

from sqlalchemy.orm import Session

from app.models.entities import MemoryItem


class UserVocabularyService:
    KEY_PREFIX = "user-vocabulary::"
    INVARIANT_WORDS = {
        "analisis",
        "crisis",
        "dosis",
        "jueves",
        "lunes",
        "martes",
        "miercoles",
        "tesis",
        "viernes",
    }

    @staticmethod
    def normalize_phrase(value: str) -> str:
        decomposed = unicodedata.normalize("NFD", value.casefold())
        without_accents = "".join(
            character
            for character in decomposed
            if unicodedata.category(character) != "Mn"
        )
        return " ".join(
            re.sub(r"[^a-z0-9\s]", " ", without_accents).split()
        )

    @staticmethod
    def _phrase_variants(alias: str) -> set[str]:
        variants = {alias}
        words = alias.split()
        if len(words) != 1:
            return variants

        word = words[0]
        if word in UserVocabularyService.INVARIANT_WORDS:
            return variants
        if word.endswith("z") and len(word) > 2:
            variants.add(f"{word[:-1]}ces")
        elif word.endswith("es") and len(word) > 4 and word[-3] not in "aeiou":
            variants.add(word[:-2])
            return variants
        elif word.endswith("s") and len(word) > 3 and word[-2] in "aeiou":
            variants.add(word[:-1])
            return variants
        elif word.endswith(("a", "e", "i", "o", "u")):
            variants.add(f"{word}s")
        else:
            variants.add(f"{word}es")
        return variants

    @classmethod
    def learn(cls, db: Session, alias: str, meaning: str) -> str | None:
        normalized_alias = cls.normalize_phrase(alias)
        normalized_meaning = cls.normalize_phrase(meaning)
        if not normalized_alias or not normalized_meaning:
            raise ValueError("Both the new word and its meaning are required.")
        if len(normalized_alias) > 80 or len(normalized_meaning) > 120:
            raise ValueError("The learned word or meaning is too long.")

        key = f"{cls.KEY_PREFIX}{normalized_alias}"
        item = db.query(MemoryItem).filter(MemoryItem.key == key).first()
        previous_meaning = cls.normalize_phrase(item.value) if item else None
        if item:
            item.value = normalized_meaning
        else:
            item = MemoryItem(key=key, value=normalized_meaning)
            db.add(item)
        db.commit()
        return previous_meaning

    @classmethod
    def list_aliases(cls, db: Session) -> dict[str, str]:
        items = (
            db.query(MemoryItem)
            .filter(MemoryItem.key.like(f"{cls.KEY_PREFIX}%"))
            .order_by(MemoryItem.key.asc())
            .all()
        )
        return {
            item.key[len(cls.KEY_PREFIX):]: cls.normalize_phrase(item.value)
            for item in items
        }

    @classmethod
    def apply_to_text(cls, db: Session, text: str) -> str:
        normalized_text = cls.normalize_phrase(text)
        aliases = cls.list_aliases(db)
        replacements = dict(aliases)
        for alias, meaning in sorted(aliases.items()):
            for variant in cls._phrase_variants(alias):
                replacements.setdefault(variant, meaning)
        if not replacements:
            return normalized_text

        pattern = re.compile(
            r"\b(?:"
            + "|".join(
                re.escape(alias)
                for alias in sorted(
                    replacements,
                    key=lambda value: (-len(value), value),
                )
            )
            + r")\b"
        )
        return pattern.sub(lambda match: replacements[match.group(0)], normalized_text)
