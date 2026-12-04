# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [2.6.0] - 2026-12-04

### Added

- `default_help=` on `pos()` and `opt()`: shown as `[default: ...]` in place of the default, e.g. for one computed after
  parsing
- Code spans in help text, as in Markdown: `` `x` `` is styled as code on a terminal, or like the argument it names (e.g.
  `` `-v` ``)

## [2.5.0] - 2026-12-04

### Added

- Limits from `Annotated` markers, read by attribute so annotated-types, pydantic and custom markers all work:
  - `gt`, `ge`, `lt`, `le` for numbers, e.g. `--runs: must be at least 1, got 0`
  - `min_length`, `max_length` for strings
  - `path_type` (`"file"`, `"dir"` or `"any"`) for paths that must exist, e.g. `-g: no such file: "x.bnf"`
- Aliases: `PositiveInt`, `NonNegativeInt`, `PositiveFloat`, `NonNegativeFloat`, `ExistingFile`, `ExistingDir` and
  `ExistingPath`

## [2.4.0] - 2026-12-04

### Added

- `metavar=` on `pos()`: the positional's name in help and errors, e.g. `DIR`
- `any_of=` groups: at least one of the tagged arguments must be given, shown in usage as `(DIR | -g BNF)...`; with the
  same `exclusive=` tag, exactly one, shown as `(--json | --yaml)`

### Fixed

- A whitespace-only epilog, e.g. `"\n"`, is added as is instead of as a section after a blank line

## [2.2.1] - 2026-12-04

### Fixed

- Errors from a `parse=`/`each=` converter show its `ValueError` message, e.g.
  `--runs: must be at least 1, got 0`, instead of a misleading "expects int"

## [2.2.0] - 2026-11-27

### Added

- `Path` and `Enum` fields; enum members are given by name in kebab-case
- Converters for any other type on `pos()` and `opt()`: `parse=` for one value, `each=` for a list's
  items, e.g. `parse=date.fromisoformat`
- Negatable flags: `flag(default=True)` also gets a `--no-` key, e.g. `--no-color`
- Mutually exclusive options: options sharing an `exclusive=` tag can't be given together

## [2.1.0] - 2026-11-27

### Added

- Help shows defaults, e.g. `[default: 800]`; turn it off with `parse_args(..., show_defaults=False)`
- Help descriptions wrap at the terminal width

## [2.0.0] - 2026-11-27

### Added

- `parse_args(..., version="1.2.0")` adds a `--version` option that prints the program name and version; `version_keys=`
  adds `-V`
- Required options: `opt(required=True)`
- Options without a default: `name: str | None = opt()` is `None` unless given
- `group=` on `opt()` and `flag()` lists them under their own heading in help
- Short-only options and flags: `opt(1, short="-O", long=False)`
- Commands: `command: Build | Test = cmd()`, including nested commands; optional with `| None`, and renamed or aliased
  with `@command("ls", aliases=("l",))`

### Changed

- **Breaking:** `short` is keyword-only in `opt()` and `flag()`: `opt(1, short="-c")`
- `help_keys` is now typed as a `Sequence`, so mypy accepts one-key tuples like `("-h",)`

### Fixed

- Fields typed with a `type X = ...` alias (e.g. `type Mode = Literal[...]`) were rejected as unsupported

## [1.0.0] - 2026-11-23

Initial release.

- Declare arguments as a class with `pos()`, `opt()` and `flag()`; `parse_args()` returns a typed instance
- `str`, `int`, `float` and `Literal` values, plus lists with `nargs`
- GNU-style parsing: `--key=value`, grouped short flags, unambiguous prefixes and `--`
- Help page with descriptions, examples and an epilog; usage shown after errors
- Colored output on terminals, respecting `NO_COLOR`
- Python 3.12+, no dependencies

[Unreleased]: https://github.com/darragh0/bicker/compare/v2.6.0...HEAD
[2.6.0]: https://github.com/darragh0/bicker/compare/v2.5.0...v2.6.0
[2.5.0]: https://github.com/darragh0/bicker/compare/v2.4.0...v2.5.0
[2.4.0]: https://github.com/darragh0/bicker/compare/v2.2.1...v2.4.0
[2.2.1]: https://github.com/darragh0/bicker/compare/v2.2.0...v2.2.1
[2.2.0]: https://github.com/darragh0/bicker/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/darragh0/bicker/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/darragh0/bicker/compare/v1.0.0...v2.0.0
