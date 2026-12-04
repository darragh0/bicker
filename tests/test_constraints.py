import re
from dataclasses import dataclass
from typing import Annotated

import pytest

from bicker import (
    NonNegativeFloat,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    opt,
    parse_args,
    pos,
)


# Markers are recognized by attribute, like annotated-types' `Ge` or `Len`
@dataclass(frozen=True)
class Ge:
    ge: int


@dataclass(frozen=True)
class Lt:
    lt: float


@dataclass(frozen=True)
class Le:
    le: int


@dataclass(frozen=True)
class Len:
    min_length: int = 0
    max_length: int | None = None


class Args:
    name: Annotated[str, Len(2, 5)] = pos("ab")
    runs: PositiveInt = opt(1, short="-r")
    seed: NonNegativeInt | None = opt()
    rate: PositiveFloat = opt(0.5)
    delay: NonNegativeFloat = opt(0.0)
    under: Annotated[int, Lt(10)] = opt(0)
    ratio: Annotated[float, Lt(1)] = opt(0.0)
    cap: Annotated[int, Le(3)] = opt(0)
    sizes: list[Annotated[int, Ge(2), "not a marker"]] = opt([])
    level: Annotated[int, Ge(1)] = opt(1, parse=int)


def test_values_within_limits() -> None:
    args = parse_args(Args, ["abcde", "-r", "3", "--seed", "0", "--sizes", "2", "--rate", "1e-9"])
    assert (args.name, args.runs, args.seed, args.sizes) == ("abcde", 3, 0, [2])


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["-r", "0"], "-r: must be at least 1, got 0"),
        (["--seed", "-1"], "--seed: must be at least 0, got -1"),
        (["--rate", "0"], "--rate: must be greater than 0, got 0.0"),
        (["--delay", "-0.5"], "--delay: must be at least 0, got -0.5"),
        (["--under", "10"], "--under: must be at most 9, got 10"),
        (["--ratio", "1"], "--ratio: must be less than 1, got 1.0"),
        (["--cap", "4"], "--cap: must be at most 3, got 4"),
        (["--sizes", "2", "--sizes", "1"], "--sizes: must be at least 2, got 1"),
        (["--level", "0"], "--level: must be at least 1, got 0"),
        (["a"], "name: must be at least 2 characters, got 1"),
        (["abcdef"], "name: must be at most 5 characters, got 6"),
    ],
)
def test_values_out_of_limits(
    argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        _ = parse_args(Args, argv)
    assert f"error: {message}\n" in capsys.readouterr().err


class OneCharacter:
    letter: Annotated[str, Len(max_length=1)] = pos()


def test_length_is_singular_for_one(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        _ = parse_args(OneCharacter, ["ab"])
    assert "error: letter: must be at most 1 character, got 2\n" in capsys.readouterr().err


class BoundOnStr:
    name: Annotated[str, Ge(1)] = opt("a")


class LengthOnInt:
    count: Annotated[int, Len(1)] = opt(1)


class LimitOnList:
    sizes: Annotated[list[int], Len(1)] = opt([])


class BadDefault:
    runs: PositiveInt = opt(0)


class BadListDefault:
    sizes: list[PositiveInt] = opt([1, 0])


@dataclass(frozen=True)
class Weird:
    ge: str = "x"
    min_length: int = -1


class NotANumber:
    runs: Annotated[int, Weird(min_length=0)] = opt(1)


class NotALength:
    name: Annotated[str, Len(-1)] = opt("a")


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (BoundOnStr, "'name' has gt/ge/lt/le limits, so it must be an int or float"),
        (LengthOnInt, "'count' has min_length/max_length limits, so it must be a str"),
        (LimitOnList, "'sizes' is a list, so limit its items (list[Annotated[...]]) or count"),
        (BadDefault, "'runs' default: must be at least 1, got 0"),
        (BadListDefault, "'sizes' default: must be at least 1, got 0"),
        (NotANumber, "'runs' has ge='x', which isn't a number"),
        (NotALength, "'name' has min_length=-1, which isn't a length"),
    ],
)
def test_declaration_errors(spec: type[object], message: str) -> None:
    with pytest.raises(TypeError, match=re.escape(message)):
        _ = parse_args(spec, [])
