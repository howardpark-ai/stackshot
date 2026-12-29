"""call_args.py: what the objects of one write's call share (create_args.py, update_args.py, complete_args.py): each is a frozen dataclass of the write's parameters, built from a flat call or from the names a tool holds."""
from __future__ import annotations

import dataclasses
import functools
import inspect
from typing import Any, Callable, Mapping, TypeVar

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

    @classmethod
    def flat(cls, write: Callable[[Any], Any]) -> Callable[..., Any]:
        """A write that takes this object, made callable by the object or the flat call, under the write's own name (the static scans name the function that saves)."""
        @functools.wraps(write)
        def entry(*args: Any, **kwargs: Any) -> Any:
            return write(cls.of(args, kwargs))

        entry.__signature__ = inspect.signature(cls)      # the write's parameters stay visible to anything that reads them
        return entry
