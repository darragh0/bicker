import re

import pytest

from bicker import flag, opt, parse_args, pos


class Args:
    folder: str | None = pos(None, metavar="DIR", any_of="input")
    grammar: str | None = opt(short="-g", metavar="BNF", any_of="input")
    verbose: bool = flag(short="-v")


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["d"], ("d", None)),
        (["-g", "x.bnf"], (None, "x.bnf")),
        (["d", "-g", "x.bnf"], ("d", "x.bnf")),
    ],
)
def test_any_of_takes_one_or_more(argv: list[str], expected: tuple[str | None, ...]) -> None:
    args = parse_args(Args, argv)
    assert (args.folder, args.grammar) == expected


class Format:
    json: bool = flag(exclusive="format", any_of="format")
    yaml: bool = flag(exclusive="format", any_of="format")


@pytest.mark.parametrize(
    ("spec", "argv", "message"),
    [
        (Args, ["-v"], "missing one of: DIR, --grammar"),
        (Format, [], "missing one of: --json, --yaml"),
        (Format, ["--json", "--yaml"], "--json, --yaml can't be used together"),
    ],
)
def test_errors(
    spec: type[object], argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        _ = parse_args(spec, argv)
    assert f"error: {message}\n" in capsys.readouterr().err


def test_exactly_one_with_exclusive() -> None:
    assert parse_args(Format, ["--yaml"]).yaml


@pytest.mark.parametrize(
    ("spec", "shorthand", "usage"),
    [
        (Args, False, "Usage: tool [-v] (DIR | -g BNF)..."),
        (Args, True, "Usage: tool [options] (DIR | -g BNF)..."),
        (Format, False, "Usage: tool (--json | --yaml)"),
    ],
)
def test_usage_shows_the_group(
    spec: type[object], *, shorthand: bool, usage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        _ = parse_args(spec, ["-h"], prog="tool", use_shorthand_usage=shorthand)
    assert capsys.readouterr().out.startswith(usage + "\n")


class Lonely:
    a: bool = flag(any_of="x")


class RequiredMember:
    a: str = pos(any_of="x")
    b: str | None = opt(any_of="x")


class PartlyExclusive:
    a: bool = flag(exclusive="e", any_of="x")
    b: bool = flag(exclusive="e", any_of="x")
    c: bool = flag(any_of="x")


class LargerExclusive:
    a: bool = flag(exclusive="e", any_of="x")
    b: bool = flag(exclusive="e", any_of="x")
    c: bool = flag(exclusive="e")


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (Lonely, "'a' is the only argument with any_of='x'"),
        (RequiredMember, "'a' is required, so it can't have any_of='x'"),
        (PartlyExclusive, "any_of='x' must tag the same options as an exclusive= tag, or none"),
        (LargerExclusive, "any_of='x' must tag the same options as an exclusive= tag, or none"),
    ],
)
def test_declaration_errors(spec: type[object], message: str) -> None:
    with pytest.raises(TypeError, match=re.escape(message)):
        _ = parse_args(spec, [])
