import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import pytest

from bicker import ExistingDir, ExistingFile, ExistingPath, opt, parse_args, pos


class Args:
    folder: ExistingDir = pos()
    grammar: ExistingFile | None = opt(short="-g")
    out: ExistingPath = opt(Path("not/made/yet"))
    configs: list[ExistingFile] = opt([])


@pytest.fixture(autouse=True)
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    Path("dir").mkdir()
    Path("a.bnf").touch()


def test_existing_paths() -> None:
    args = parse_args(Args, ["dir", "-g", "a.bnf", "--out", "dir", "--configs", "a.bnf"])
    assert (args.folder, args.grammar, args.out) == (Path("dir"), Path("a.bnf"), Path("dir"))


def test_default_path_is_not_checked() -> None:
    assert parse_args(Args, ["dir"]).out == Path("not/made/yet")


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["nope"], 'folder: no such directory: "nope"'),
        (["a.bnf"], 'folder: not a directory: "a.bnf"'),
        (["dir", "-g", "x.bnf"], '-g: no such file: "x.bnf"'),
        (["dir", "-g", "dir"], '-g: not a file: "dir"'),
        (["dir", "--out", "x"], '--out: no such file or directory: "x"'),
        (["dir", "--configs", "dir"], '--configs: not a file: "dir"'),
    ],
)
def test_path_errors(argv: list[str], message: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        _ = parse_args(Args, argv, prog="tool")
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert err.startswith(f"error: {message}\n")
    assert "Usage: tool" in err


@dataclass(frozen=True)
class PathType:
    path_type: str


class NewPath:
    out: Annotated[Path, PathType("new")] = opt(Path("x"))


class NotAPath:
    name: Annotated[str, PathType("file")] = opt("x")


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (NewPath, "'out' has unsupported path_type='new' (supported: file, dir, any)"),
        (NotAPath, "'name' has a path_type, so it must be a Path"),
    ],
)
def test_declaration_errors(spec: type[object], message: str) -> None:
    with pytest.raises(TypeError, match=re.escape(message)):
        _ = parse_args(spec, [])
