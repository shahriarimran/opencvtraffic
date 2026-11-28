"""Minimal PyYAML surface used by configuration and artifact modules."""

from typing import Any, TextIO

class YAMLError(Exception): ...


def safe_load(stream: TextIO) -> Any: ...


def safe_dump(
    data: Any,
    *,
    allow_unicode: bool = ...,
    sort_keys: bool = ...,
) -> str: ...
