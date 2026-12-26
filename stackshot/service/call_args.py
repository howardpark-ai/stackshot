"""call_args.py: what the objects of one write's call share (create_args.py, update_args.py): each is a frozen dataclass of the write's parameters, built from a flat call or from the names a tool holds."""
from __future__ import annotations

import dataclasses
from typing import Any, Mapping, TypeVar

C = TypeVar("C", bound="CallArgs")


class CallArgs:
    """A base of a frozen dataclass whose fields are one write's parameters."""

    def named(self) -> dict[str, Any]:
        """Every field by name, in the order declared. No value is copied: a list here is the caller's own."""
        return dict(vars(self))

    @classmethod
    def from_names(cls: type[C], names: Mapping[str, Any]) -> C:
        """The call made of those of `names` that are fields: a tool passes its own `locals()`, its parameters as its gates left them."""
        return cls(**{f.name: names[f.name] for f in dataclasses.fields(cls) if f.name in names})

    @classmethod
    def of(cls: type[C], args: tuple[Any, ...], kwargs: dict[str, Any]) -> C:
        """The call that `args` and `kwargs` make: the object itself when that is all they pass, else the flat call."""
        if len(args) == 1 and not kwargs and isinstance(args[0], cls):
            return args[0]
        return cls(*args, **kwargs)
