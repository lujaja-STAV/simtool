"""Strict reading of the model files that users load (REQ-VEH-041, REQ-VEH-046): UTF-8 with or without BOM, safe YAML,
duplicated keys rejected (plain YAML silently keeps the last one). One ``ValueError`` with a clear message, never a
Python error."""
from __future__ import annotations

import yaml


class _Loader(yaml.SafeLoader):
    """Safe loader that rejects duplicated keys."""


def _mapping(loader, node, deep=False):
    seen = set()
    for k, _ in node.value:
        key = loader.construct_object(k, deep=True)
        if isinstance(key, (list, dict)):
            raise yaml.constructor.ConstructorError(None, None, "a key must be a text", k.start_mark)
        if key in seen:
            raise yaml.constructor.ConstructorError(None, None, f"duplicated key «{key}»", k.start_mark)
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def load(data: bytes | str, filename: str = "model.yaml"):
    """The content of a YAML file (bytes or text). ``ValueError`` when it is not UTF-8 text or not valid YAML."""
    try:
        text = data.decode("utf-8-sig") if isinstance(data, bytes) else data.lstrip("﻿")
    except UnicodeDecodeError:
        raise ValueError(f"«{filename}» is not a UTF-8 text file") from None
    try:
        return yaml.load(text, Loader=_Loader)
    except (yaml.YAMLError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError(f"«{filename}» is not a valid YAML file ({exc})") from None
