from __future__ import annotations

import re
from dataclasses import MISSING, dataclass
from enum import Enum
from inspect import cleandoc
from pathlib import Path
from types import GenericAlias, NoneType, UnionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Final,
    Literal,
    TypeAliasType,
    cast,
    final,
    get_args,
    get_origin,
    get_type_hints,
)

from bicker._constraints import Constraints
from bicker._declare import COMMAND_NAMES_ATTR, CommandDeclaration, CommandNames, Declaration
from bicker._style import Styles

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from bicker._style import Style


_SHORT_KEY: Final = re.compile(r"-[A-Za-z0-9]")
_LONG_KEY: Final = re.compile(r"--[A-Za-z0-9][A-Za-z0-9-]*")

_COMMAND_NAME: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

# Where a class name gets a dash in its command name: `RunTests` -> `run-tests`, `HTTPGet` ->
# `http-get`
_WORD_BOUNDARY: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

# Types built from a value's text, e.g. `int("3")`; bool is supported separately, for flags only
_SCALAR_TYPES: Final = (str, int, float, Path)


# Compared by identity (eq=False), so fields can be dict keys even with a list default
@final
@dataclass(frozen=True, kw_only=True, eq=False)
class Field:
    """A declared argument, with its name and type from the class."""

    name: str
    # The type values are parsed as, e.g. `int` (for `int | None`), `list[str]` or `Literal["a"]`
    typ: object
    decl: Declaration
    # From `Annotated` metadata, checked on each value (a list's items)
    constraints: Constraints

    @property
    def long_key(self) -> str | None:
        """The custom long key if set, else derived from the name: `dry_run` -> `--dry-run`."""
        if self.decl.custom_long is False:
            return None
        return self.decl.custom_long or f"--{self.name.replace('_', '-')}"

    @property
    def keys(self) -> tuple[str, ...]:
        """An option's keys, short first, e.g. `("-c", "--count")`."""
        return tuple(key for key in (self.decl.short, self.long_key) if key)

    @property
    def negative_key(self) -> str | None:
        """`--no-color` for a flag that defaults to `True`, so it can be turned off."""
        if self.is_flag and self.decl.default is True and self.long_key:
            return "--no-" + self.long_key.removeprefix("--")
        return None

    @property
    def all_keys(self) -> tuple[str, ...]:
        """Every key the option is given by: its keys, plus a negatable flag's `--no-` key."""
        return (*self.keys, self.negative_key) if self.negative_key else self.keys

    @property
    def label(self) -> str:
        """Its name in messages: a positional's metavar or name, else the long (or only) key."""
        if self.decl.is_pos:
            return self.decl.custom_metavar or self.name
        return self.keys[-1]

    @property
    def style(self) -> Style:
        if self.is_flag:
            return Styles.FLAG
        return Styles.POS if self.decl.is_pos else Styles.OPT

    @property
    def is_flag(self) -> bool:
        return self.typ is bool

    @property
    def is_required(self) -> bool:
        if self.is_list:
            return self.nargs_range[0] > 0
        return self.decl.default is MISSING

    @property
    def nargs_range(self) -> tuple[int, int | None]:
        """`(min, max)` values for a list; defaults to 1+ without a default, 0+ with one."""
        if isinstance(self.decl.nargs, int):
            return (self.decl.nargs, self.decl.nargs)
        if self.decl.nargs is not None:
            return self.decl.nargs
        return (1 if self.decl.default is MISSING else 0, None)

    @property
    def is_list(self) -> bool:
        """Whether this takes many values: the rest of the positionals, or a repeated option."""
        return get_origin(self.typ) is list

    @property
    def value_typ(self) -> object:
        """The type of each value: `T` for `list[T]`, otherwise the field's own type."""
        if not self.is_list:
            return self.typ
        args: tuple[object, ...] = get_args(self.typ)
        return args[0]

    @property
    def converter(self) -> Callable[[str], object] | None:
        """What turns a value's text into its type: `parse=`/`each=`, or a type like `int`."""
        if custom := self.decl.parse or self.decl.each:
            return custom
        typ = self.value_typ
        return typ if isinstance(typ, type) and typ in _SCALAR_TYPES else None

    @property
    def choices(self) -> dict[str, object]:
        """The values of a `Literal` or `Enum` type, by their text; empty for any other type."""
        typ = self.value_typ
        if get_origin(typ) is Literal:
            values: tuple[object, ...] = get_args(typ)
        elif isinstance(typ, type) and issubclass(typ, Enum):
            values = tuple(typ)
        else:
            return {}
        return {as_text(value): value for value in values}

    @property
    def metavar(self) -> str | None:
        """The help placeholder: the custom one if set, else `{a,b}` for choices or `NAME`."""
        if self.is_flag:
            return None
        if self.decl.custom_metavar:
            return self.decl.custom_metavar
        if self.choices:
            return "{" + ",".join(self.choices) + "}"
        return self.name.upper()


@final
@dataclass(frozen=True, kw_only=True, eq=False)
class Spec:
    """A class of declarations, as read by `collect_spec`: the program, or one of its commands."""

    cls: type[object]
    # Set with `@command`; the name defaults to the class name in kebab-case
    name: str
    aliases: tuple[str, ...]
    options: tuple[Field, ...]
    positionals: tuple[Field, ...]
    # Fields by their `exclusive=` and `any_of=` tags, in declaration order
    exclusive: Mapping[str, tuple[Field, ...]]
    any_of: Mapping[str, tuple[Field, ...]]
    # The `cmd()` attribute's name, and its commands by name; `None` and empty without one
    command_attr: str | None
    commands: Mapping[str, Spec]
    # False when the `cmd()` annotation includes `None`
    command_required: bool

    def find_command(self, word: str) -> Spec | None:
        """Get the command named or aliased `word`, if any."""
        return next((c for c in self.commands.values() if word in (c.name, *c.aliases)), None)

    @property
    def description(self) -> str | None:
        """The class docstring, without its indentation."""
        return cleandoc(self.cls.__doc__) if self.cls.__doc__ else None


def collect_spec(
    cls: type[object],
    reserved: Mapping[str, str],
    inherited: Sequence[Field] = (),
) -> Spec:
    """Read `cls`'s declarations, checking none use a `reserved` key (mapped to its setting).

    `inherited` holds the options declared above a command, which its keys mustn't clash with.
    """
    fields: list[Field] = []
    command_attr: str | None = None
    command_classes: tuple[type[object], ...] = ()
    command_required = True
    hints: dict[str, object] = get_type_hints(cls, include_extras=True)

    for name, typ in hints.items():
        decl = getattr(cls, name, None)
        if isinstance(decl, Declaration):
            fields.append(_field(name, typ, decl))
        elif not isinstance(decl, CommandDeclaration):
            msg = f"{name!r} must be declared with pos(), opt(), flag() or cmd()"
            raise TypeError(msg)
        elif command_attr:
            msg = f"{cls.__name__} has more than one cmd()"
            raise TypeError(msg)
        else:
            command_attr = name
            command_classes, command_required = _command_classes(name, typ)

    options = tuple(field for field in fields if not field.decl.is_pos)
    positionals = tuple(field for field in fields if field.decl.is_pos)
    exclusive = _tagged((field.decl.exclusive, field) for field in options)
    any_of = _tagged((field.decl.any_of, field) for field in fields)
    _check_keys(options)
    _check_inherited(options, inherited)
    _check_exclusive(exclusive)
    _check_any_of(any_of, exclusive)
    _check_reserved(options, reserved)
    _check_positional_order(positionals)
    if command_attr and positionals:
        msg = f"{cls.__name__} has a cmd(), so it can't have positionals"
        raise TypeError(msg)

    commands: dict[str, Spec] = {}
    taken: set[str] = set()
    for command_cls in command_classes:
        command = collect_spec(command_cls, reserved, [*inherited, *options])
        for word in (command.name, *command.aliases):
            if word in taken:
                msg = f"command name {word!r} used more than once"
                raise TypeError(msg)
            taken.add(word)
        commands[command.name] = command

    name, aliases = _command_names(cls)
    return Spec(
        cls=cls,
        name=name,
        aliases=aliases,
        options=options,
        positionals=positionals,
        exclusive=exclusive,
        any_of=any_of,
        command_attr=command_attr,
        commands=commands,
        command_required=command_required,
    )


def _command_names(cls: type[object]) -> tuple[str, tuple[str, ...]]:
    """Get a command class's name and aliases: from `@command`, else its kebab-case name."""
    default = _WORD_BOUNDARY.sub("-", cls.__name__).lower()
    # Read from the class itself, so a subclass doesn't inherit its base's names
    names: object = cls.__dict__.get(COMMAND_NAMES_ATTR)
    if not isinstance(names, CommandNames):
        return default, ()

    for word in (names.name, *names.aliases):
        if word is not None and not _COMMAND_NAME.fullmatch(word):
            msg = f"{cls.__name__} has invalid command name {word!r}"
            raise TypeError(msg)
    return names.name or default, names.aliases


def _field(name: str, typ: object, decl: Declaration) -> Field:
    typ, metadata = _parsed_type(name, typ)
    field = Field(name=name, typ=typ, decl=decl, constraints=Constraints.read(name, metadata))
    _check_type(field)
    _check_converter(field)
    _check_nargs(field)
    _check_constraints(field)
    return field


def _command_classes(name: str, typ: object) -> tuple[tuple[type[object], ...], bool]:
    """Get the classes in a `cmd()` annotation, and whether it's required (no `| None`)."""
    typ, _ = _unwrap(typ)
    members: tuple[object, ...] = get_args(typ) if get_origin(typ) is UnionType else (typ,)
    required = NoneType not in members
    members = tuple(m for m in members if m is not NoneType)
    classes = tuple(m for m in members if isinstance(m, type))
    if not classes or len(classes) != len(members):
        msg = f"{name!r} must be annotated with a class or a union of classes"
        raise TypeError(msg)
    return classes, required


def _parsed_type(name: str, typ: object) -> tuple[object, tuple[object, ...]]:
    """Get the type to parse values as, and each value's `Annotated` metadata.

    `T | None` becomes `T`, and `type X = ...` aliases and `Annotated` are unwrapped, including
    inside `list[X]`.
    """
    typ, metadata = _unwrap(typ)
    if get_origin(typ) is UnionType:
        args: tuple[object, ...] = get_args(typ)
        # Only `T | None` has one non-None member; `int | str` stays unsupported
        if len(non_none := [arg for arg in args if arg is not NoneType]) == 1:
            typ, inner = _unwrap(non_none[0])
            metadata = (*metadata, *inner)

    if get_origin(typ) is not list:
        return typ, metadata
    if Constraints.read(name, metadata) != Constraints():
        msg = f"{name!r} is a list, so limit its items (list[Annotated[...]]) or count (nargs=)"
        raise TypeError(msg)
    items: tuple[object, ...] = get_args(typ)
    item, metadata = _unwrap(items[0])
    return GenericAlias(list, (item,)), metadata


def _unwrap(typ: object) -> tuple[object, tuple[object, ...]]:
    """Expand `type X = ...` aliases and strip `Annotated`, collecting its metadata."""
    metadata: tuple[object, ...] = ()
    while True:
        if isinstance(typ, TypeAliasType):
            typ = cast("object", typ.__value__)
        elif get_origin(typ) is Annotated:
            inner, *extra = cast("tuple[object, ...]", get_args(typ))
            typ, metadata = inner, (*metadata, *extra)
        else:
            return typ, metadata


def as_text(value: object) -> str:
    """Write a value as it's typed: an enum member's name in kebab-case, else `str(value)`."""
    return value.name.lower().replace("_", "-") if isinstance(value, Enum) else str(value)


def _check_type(field: Field) -> None:
    # Literal can't hold floats (PEP 586), and choices are typed as text
    choices = field.choices.values()
    supported = (
        field.converter is not None
        or (field.is_flag and not field.decl.is_pos)
        or (bool(choices) and all(isinstance(value, str | int | Enum) for value in choices))
    )

    if not supported:
        scalars = ", ".join(t.__name__ for t in _SCALAR_TYPES)
        msg = (
            f"{field.name!r} has unsupported type {field.typ!r} (supported: {scalars}, Enum, "
            "Literal of str/int, a list of those, and bool for flags; use parse= for others)"
        )
        raise TypeError(msg)


def _check_converter(field: Field) -> None:
    """Check `parse=`/`each=` fit the field; type checkers catch most misuse, but not all."""
    if field.decl.parse and field.is_list:
        msg = f"{field.name!r} is a list, so convert its items with each= instead of parse="
    elif field.decl.each and not field.is_list:
        msg = f"{field.name!r} isn't a list, so convert it with parse= instead of each="
    elif (field.decl.parse or field.decl.each) and get_origin(field.value_typ) is Literal:
        msg = f"{field.name!r} is a Literal, so its values are matched as typed (no parse=/each=)"
    else:
        return
    raise TypeError(msg)


def _check_nargs(field: Field) -> None:
    if field.decl.nargs is None:
        return
    if not field.is_list:
        msg = f"{field.name!r} has nargs but isn't a list"
        raise TypeError(msg)

    low, high = field.nargs_range
    if low < 0 or (high is not None and high < max(low, 1)):
        msg = f"{field.name!r} has invalid nargs {field.decl.nargs!r}"
        raise TypeError(msg)


def _check_constraints(field: Field) -> None:
    """Check the limits fit the type, and the default is within them."""
    constraints, typ = field.constraints, field.value_typ
    if constraints.has_bounds and typ is not int and typ is not float:
        msg = f"{field.name!r} has gt/ge/lt/le limits, so it must be an int or float"
        raise TypeError(msg)
    if constraints.has_lengths and typ is not str:
        msg = f"{field.name!r} has min_length/max_length limits, so it must be a str"
        raise TypeError(msg)
    if constraints.path_type and typ is not Path:
        msg = f"{field.name!r} has a path_type, so it must be a Path"
        raise TypeError(msg)

    # A default path may not exist until the program runs, so only given paths are checked
    default = field.decl.default
    if default is MISSING or default is None or constraints.path_type:
        return
    for value in cast("list[object]", default) if field.is_list else [default]:
        if reason := constraints.error(value, repr):
            msg = f"{field.name!r} default: {reason}"
            raise TypeError(msg)


def _check_keys(fields: Sequence[Field]) -> None:
    for field in fields:
        if field.decl.short is not None and not _SHORT_KEY.fullmatch(field.decl.short):
            msg = (
                f"{field.name!r} has invalid short {field.decl.short!r} "
                "(expected '-' plus one letter or digit)"
            )
            raise TypeError(msg)
        if isinstance(field.decl.custom_long, str) and not _LONG_KEY.fullmatch(
            field.decl.custom_long
        ):
            msg = (
                f"{field.name!r} has invalid long {field.decl.custom_long!r} "
                "(expected '--' plus letters, digits or '-')"
            )
            raise TypeError(msg)
        if not field.keys:
            msg = f"{field.name!r} has long=False, so it needs a short key"
            raise TypeError(msg)
        if field.is_flag and field.decl.default is True and not field.negative_key:
            msg = f"{field.name!r} defaults to True, so it needs a long key for its --no- key"
            raise TypeError(msg)

    users: dict[str, list[str]] = {}
    for field in fields:
        for key in field.all_keys:
            user = f"{field.name!r}" + (" (to turn it off)" if key == field.negative_key else "")
            users.setdefault(key, []).append(user)
    for key, names in users.items():
        if len(names) > 1:
            msg = f"option key {key} is used by {' and '.join(names)}"
            raise TypeError(msg)


def _check_inherited(options: Sequence[Field], inherited: Sequence[Field]) -> None:
    """Check a command's options don't reuse a key of the options declared above it."""
    taken = {key for field in inherited for key in field.all_keys}
    for field in options:
        if clashes := [key for key in field.all_keys if key in taken]:
            msg = f"{field.name!r} uses {clashes[0]}, which a global option already uses"
            raise TypeError(msg)


def _tagged(tagged: Iterable[tuple[str | None, Field]]) -> dict[str, tuple[Field, ...]]:
    """Group fields by tag, skipping untagged ones."""
    groups: dict[str, list[Field]] = {}
    for tag, field in tagged:
        if tag is not None:
            groups.setdefault(tag, []).append(field)
    return {tag: tuple(members) for tag, members in groups.items()}


def _check_exclusive(groups: Mapping[str, tuple[Field, ...]]) -> None:
    for tag, members in groups.items():
        if len(members) == 1:
            msg = f"{members[0].name!r} is the only option with exclusive={tag!r}"
            raise TypeError(msg)
        if required := next((field for field in members if field.is_required), None):
            msg = f"{required.name!r} is required, so it can't be exclusive with other options"
            raise TypeError(msg)


def _check_any_of(
    groups: Mapping[str, tuple[Field, ...]], exclusive: Mapping[str, tuple[Field, ...]]
) -> None:
    for tag, members in groups.items():
        # None of the group is `exclusive=` (at least one), or exactly its members are (one)
        first = members[0].decl.exclusive
        if first is None:
            fits_exclusive = all(field.decl.exclusive is None for field in members)
        else:
            fits_exclusive = exclusive[first] == members

        if len(members) == 1:
            msg = f"{members[0].name!r} is the only argument with any_of={tag!r}"
        elif required := next((field for field in members if field.is_required), None):
            msg = f"{required.name!r} is required, so it can't have any_of={tag!r}"
        elif not fits_exclusive:
            msg = f"any_of={tag!r} must tag the same options as an exclusive= tag, or none"
        else:
            continue
        raise TypeError(msg)


def _check_reserved(fields: Sequence[Field], reserved: Mapping[str, str]) -> None:
    for field in fields:
        for key in field.all_keys:
            if setting := reserved.get(key):
                msg = (
                    f"{field.name!r} uses {key!r}, which is reserved by {setting} "
                    f"-- free it with parse_args(..., {setting}=...)"
                )
                raise TypeError(msg)


def _check_positional_order(fields: Sequence[Field]) -> None:
    # False (required) sorts before True (optional)
    is_optional = [not field.is_required for field in fields if field.decl.is_pos]

    if is_optional != sorted(is_optional):
        msg = "required positionals must precede optional ones"
        raise TypeError(msg)

    # A variable-count list takes the remaining values, so nothing can follow it;
    # a fixed-count list (nargs=N) can go anywhere
    pos_fields = [field for field in fields if field.decl.is_pos]
    if any(field.is_list and len(set(field.nargs_range)) > 1 for field in pos_fields[:-1]):
        msg = "only the last positional can take a variable number of values (use nargs=N)"
        raise TypeError(msg)
