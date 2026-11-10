"""Serialize and deserialize Schema 1.0 objects without changing fields or states. / 序列化与反序列化 Schema 1.0 对象，保留原字段及状态。"""

import json
from dataclasses import fields, is_dataclass
from enum import Enum
from types import UnionType
from typing import Union, get_args, get_origin, get_type_hints

from .models import DocumentExtractionResult, ParsingResult
from .validation import (ContractValidationError, validate_extraction_result,
                         validate_parsing_result)


def _plain(value):
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {field.name: _plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    return value


def _decode(value, expected, path):
    origin = get_origin(expected)
    args = get_args(expected)
    if origin in (UnionType, Union):
        if value is None and type(None) in args:
            return None
        non_null = [item for item in args if item is not type(None)]
        if len(non_null) == 1:
            return _decode(value, non_null[0], path)
        raise ContractValidationError(f"{path}: unsupported union")
    if origin is tuple:
        if not isinstance(value, list):
            raise ContractValidationError(f"{path}: expected JSON array")
        return tuple(_decode(item, args[0], f"{path}[{index}]") for index, item in enumerate(value))
    if origin is dict:
        if not isinstance(value, dict):
            raise ContractValidationError(f"{path}: expected JSON object")
        return {_decode(key, args[0], f"{path}.key"):
                _decode(item, args[1], f"{path}[{key!r}]") for key, item in value.items()}
    if isinstance(expected, type) and issubclass(expected, Enum):
        if not isinstance(value, str):
            raise ContractValidationError(f"{path}: expected {expected.__name__} string")
        try:
            return expected(value)
        except ValueError:
            raise ContractValidationError(f"{path}: invalid {expected.__name__} {value!r}") from None
    if isinstance(expected, type) and is_dataclass(expected):
        if not isinstance(value, dict):
            raise ContractValidationError(f"{path}: expected JSON object")
        names = {field.name for field in fields(expected)}
        extra, missing = set(value) - names, names - set(value)
        if extra or missing:
            raise ContractValidationError(f"{path}: unknown fields {sorted(extra)}; missing fields {sorted(missing)}")
        hints = get_type_hints(expected)
        return expected(**{field.name: _decode(value[field.name], hints[field.name],
                                                f"{path}.{field.name}") for field in fields(expected)})
    if expected is int and type(value) is not int:
        raise ContractValidationError(f"{path}: expected integer")
    if expected is float and type(value) not in (float, int):
        raise ContractValidationError(f"{path}: expected number")
    if expected in (str, bool) and type(value) is not expected:
        raise ContractValidationError(f"{path}: expected {expected.__name__}")
    return value


def dumps(result: ParsingResult | DocumentExtractionResult) -> str:
    if isinstance(result, ParsingResult):
        validate_parsing_result(result)
    elif isinstance(result, DocumentExtractionResult):
        validate_extraction_result(result)
    else:
        raise ContractValidationError("dumps: expected ParsingResult or DocumentExtractionResult")
    return json.dumps(_plain(result), ensure_ascii=False, sort_keys=True, separators=(", ", ": "))


def loads(payload: str, model: type = ParsingResult) -> ParsingResult | DocumentExtractionResult:
    if model not in (ParsingResult, DocumentExtractionResult):
        raise ContractValidationError("loads: unsupported top-level model")
    data = json.loads(payload)
    result = _decode(data, model, model.__name__)
    if model is ParsingResult:
        validate_parsing_result(result)
    else:
        validate_extraction_result(result)
    return result
