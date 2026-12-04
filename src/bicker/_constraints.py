"""Limits on values, read from `Annotated` metadata, and the aliases built on them.

Markers are recognized by their attributes (`ge`, `min_length`, `path_type`, ...), so those
from annotated-types, pydantic or the user's own all work.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Final, Literal, final

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

# What a path must be: pydantic's `path_type` names, plus "any" for either
type _PathType = Literal["file", "dir", "any"]
_PATH_NOUNS: Final[dict[_PathType, str]] = {
    "file": "file",
    "dir": "directory",
    "any": "file or directory",
}


@final
@dataclass(frozen=True, kw_only=True)
class Constraints:
    """A field's limits; `None` for none."""

    gt: float | None = None
    ge: float | None = None
    lt: float | None = None
    le: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    path_type: _PathType | None = None

    @classmethod
    def read(cls, name: str, metadata: Sequence[object]) -> Constraints:
        """Read the limits from `Annotated` metadata, ignoring metadata that isn't a limit."""
        return cls(
            gt=_number(name, "gt", metadata),
            ge=_number(name, "ge", metadata),
            lt=_number(name, "lt", metadata),
            le=_number(name, "le", metadata),
            min_length=_length(name, "min_length", metadata),
            max_length=_length(name, "max_length", metadata),
            path_type=_path_type(name, metadata),
        )

    @property
    def has_bounds(self) -> bool:
        return any(bound is not None for bound in (self.gt, self.ge, self.lt, self.le))

    @property
    def has_lengths(self) -> bool:
        return self.min_length is not None or self.max_length is not None

    def error(self, value: object, show: Callable[[object], str]) -> str | None:
        """Why `value` is out of bounds, the wrong length or a missing path, or `None` if fine."""
        if isinstance(value, str):
            return self._length_error(len(value), show)
        if isinstance(value, int | float):
            return self._bound_error(value, show)
        if isinstance(value, Path):
            return self._path_error(value, show)
        return None

    def _bound_error(self, value: float, show: Callable[[object], str]) -> str | None:
        # For ints, `> n` is `>= n + 1` (and `< n` is `<= n - 1`), which reads better
        whole = isinstance(value, int)
        if self.gt is not None and value <= self.gt:
            if whole and isinstance(self.gt, int):
                return f"must be at least {show(self.gt + 1)}, got {show(value)}"
            return f"must be greater than {show(self.gt)}, got {show(value)}"
        if self.ge is not None and value < self.ge:
            return f"must be at least {show(self.ge)}, got {show(value)}"
        if self.lt is not None and value >= self.lt:
            if whole and isinstance(self.lt, int):
                return f"must be at most {show(self.lt - 1)}, got {show(value)}"
            return f"must be less than {show(self.lt)}, got {show(value)}"
        if self.le is not None and value > self.le:
            return f"must be at most {show(self.le)}, got {show(value)}"
        return None

    def _length_error(self, length: int, show: Callable[[object], str]) -> str | None:
        if self.min_length is not None and length < self.min_length:
            return f"must be at least {_characters(self.min_length, show)}, got {show(length)}"
        if self.max_length is not None and length > self.max_length:
            return f"must be at most {_characters(self.max_length, show)}, got {show(length)}"
        return None

    def _path_error(self, path: Path, show: Callable[[object], str]) -> str | None:
        if self.path_type is None:
            return None
        is_ok = {"file": path.is_file, "dir": path.is_dir, "any": path.exists}[self.path_type]
        if is_ok():
            return None
        problem = "not a" if path.exists() else "no such"
        return f"{problem} {_PATH_NOUNS[self.path_type]}: {show(path)}"


def _characters(count: int, show: Callable[[object], str]) -> str:
    return f"{show(count)} character{'' if count == 1 else 's'}"


def _find(attr: str, metadata: Sequence[object]) -> object:
    """Get the last marker's `attr`, or `None` if no marker sets it."""
    values = [value for marker in metadata if (value := getattr(marker, attr, None)) is not None]
    return values[-1] if values else None


def _number(name: str, attr: str, metadata: Sequence[object]) -> float | None:
    value = _find(attr, metadata)
    if value is None or (isinstance(value, int | float) and not isinstance(value, bool)):
        return value
    msg = f"{name!r} has {attr}={value!r}, which isn't a number"
    raise TypeError(msg)


def _length(name: str, attr: str, metadata: Sequence[object]) -> int | None:
    value = _find(attr, metadata)
    if value is None or (isinstance(value, int) and not isinstance(value, bool) and value >= 0):
        return value
    msg = f"{name!r} has {attr}={value!r}, which isn't a length"
    raise TypeError(msg)


def _path_type(name: str, metadata: Sequence[object]) -> _PathType | None:
    value = _find("path_type", metadata)
    if value is None or value in _PATH_NOUNS:
        return value
    msg = f"{name!r} has unsupported path_type={value!r} (supported: file, dir, any)"
    raise TypeError(msg)


@final
@dataclass(frozen=True, kw_only=True)
class _Marker:
    """bicker's own `Annotated` marker, read by attribute like any other."""

    gt: int | None = None
    ge: int | None = None
    path_type: _PathType | None = None


type PositiveInt = Annotated[int, _Marker(gt=0)]
type NonNegativeInt = Annotated[int, _Marker(ge=0)]
type PositiveFloat = Annotated[float, _Marker(gt=0)]
type NonNegativeFloat = Annotated[float, _Marker(ge=0)]
type ExistingFile = Annotated[Path, _Marker(path_type="file")]
type ExistingDir = Annotated[Path, _Marker(path_type="dir")]
type ExistingPath = Annotated[Path, _Marker(path_type="any")]
