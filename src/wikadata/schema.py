"""Output record schema: field order, types and validation."""

import re
import unicodedata
from collections.abc import Collection
from typing import Any

SCHEMA_VERSION = 1

Record = dict[str, Any]

UPOS = frozenset(
    {"ADJ", "ADP", "ADV", "AUX", "CCONJ", "DET", "INTJ", "NOUN"}
    | {"NUM", "PART", "PRON", "PROPN", "PUNCT", "SCONJ", "SYM", "VERB"}
)
LANGUAGE_CODE = re.compile(r"[a-z]{3}|[a-z0-9]{4}[0-9]{4}")

# A field spec is str, True (a flag that is only ever true), [spec] for a list, or a dict of fields.
# In dicts, a leading "!" marks a required field. Order here is the key order in the output.
_COMMON = {
    "!id": str,
    "!lang": str,
    "!source": str,
    "!source_lang": str,
    "!source_url": str,
    "!license": str,
}
WORD: dict[str, Any] = {
    **_COMMON,
    "!word": str,
    "pos": str,
    "pos_raw": str,
    "!senses": [
        {
            "!gloss": str,
            "tags": [str],
            "form_of": [str],
            "examples": [{"!text": str, "translation": str}],
            "synonyms": [str],
            "antonyms": [str],
        }
    ],
    "ipa": [str],
    "forms": [{"!form": str, "tags": [str]}],
    "etymology": str,
    "loan": True,
    "note": str,
    "citation": str,
}
SENTENCE: dict[str, Any] = {
    **_COMMON,
    "author": str,
    "!text": str,
    "translations": [{"!lang": str, "!text": str, "author": str, "!source_id": str}],
}
KINDS = {"words": WORD, "sentences": SENTENCE}


class SchemaError(ValueError):
    pass


def kind(record: Record) -> str:
    return "words" if "word" in record else "sentences"


def normalize(record: Record) -> Record:
    """Order keys, drop empty fields and normalize text to NFC."""
    result = _normalize(record, KINDS[kind(record)])
    assert isinstance(result, dict)
    return result


def _normalize(value: Any, spec: Any) -> Any:
    if isinstance(spec, dict) and isinstance(value, dict):
        names = [name.lstrip("!") for name in spec]
        unknown = set(value) - set(names)
        if unknown:
            raise SchemaError(f"unknown fields {sorted(unknown)}")
        items = (
            (name, _normalize(value[name], spec["!" + name] if "!" + name in spec else spec[name]))
            for name in names
            if name in value
        )
        return {name: item for name, item in items if item not in (None, "", [], {}, False)}
    if isinstance(spec, list) and isinstance(value, list):
        return [item for v in value if (item := _normalize(v, spec[0])) not in (None, "", {})]
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value).strip()
    return value


def validate(record: Record, languages: Collection[str], licenses: dict[str, str]) -> None:
    """Raise SchemaError unless the record is valid output. `licenses` maps source to license."""
    _validate(record, KINDS[kind(record)], "record")
    if record["lang"] not in languages:
        raise SchemaError(f"unknown language {record['lang']}")
    if licenses.get(record["source"]) != record["license"]:
        raise SchemaError(f"wrong license {record['license']} for {record['source']}")
    if not record["id"].startswith(record["source"] + ":"):
        raise SchemaError(f"id {record['id']} does not start with its source")
    if not record["source_url"].startswith("https://"):
        raise SchemaError(f"bad source_url {record['source_url']}")
    if "pos" in record and record["pos"] not in UPOS:
        raise SchemaError(f"unknown part of speech {record['pos']}")
    for translation in record.get("translations", ()):
        if not LANGUAGE_CODE.fullmatch(translation["lang"]):
            raise SchemaError(f"bad translation language {translation['lang']}")


def _validate(value: Any, spec: Any, path: str) -> None:
    if spec is str:
        if not isinstance(value, str) or not value:
            raise SchemaError(f"{path} must be a non-empty string")
        if not unicodedata.is_normalized("NFC", value):
            raise SchemaError(f"{path} is not NFC")
    elif spec is True:
        if value is not True:
            raise SchemaError(f"{path} must be true or left out")
    elif isinstance(spec, list):
        if not isinstance(value, list) or not value:
            raise SchemaError(f"{path} must be a non-empty list")
        for i, item in enumerate(value):
            _validate(item, spec[0], f"{path}[{i}]")
    else:
        if not isinstance(value, dict):
            raise SchemaError(f"{path} must be an object")
        names = [name.lstrip("!") for name in spec]
        missing = [name[1:] for name in spec if name.startswith("!") and name[1:] not in value]
        if missing:
            raise SchemaError(f"{path} has no {', '.join(missing)}")
        if list(value) != [name for name in names if name in value]:
            raise SchemaError(f"{path} has unknown or misordered fields: {', '.join(value)}")
        for name, field_spec in spec.items():
            name = name.lstrip("!")
            if name in value:
                _validate(value[name], field_spec, f"{path}.{name}")
