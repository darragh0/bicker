from __future__ import annotations

import re
import shutil
from dataclasses import MISSING, dataclass
from typing import TYPE_CHECKING, Final, Literal, TextIO, cast, final

from bicker._spec import as_text
from bicker._style import Style, Styles, style, use_color, value_style, visible_len

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Sequence

    from bicker._spec import Field, Spec

type HelpKey = Literal["-h", "--help"]
type VersionKey = Literal["-V", "--version"]

_PAD: Final = "  "

# A Markdown code span: text between equal runs of backticks, e.g. `x` or ``a `b` c``; or an
# escaped backtick, \`
_CODE_SPAN: Final = re.compile(r"\\`|(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")

# Descriptions wrap at the terminal width, but never narrower than this
_MIN_TEXT_WIDTH: Final = 20

# A help line before alignment and wrapping: the styled keys or name, and the description's
# words (a `[default: ...]` note counts as one word, so it's never split)
type _Entry = tuple[str, list[str]]


@final
@dataclass(frozen=True, kw_only=True)
class HelpConfig:
    """The `parse_args` settings that shape help and usage output."""

    prog: str
    help_keys: Sequence[HelpKey]
    help_description: str
    # Empty when there's no version to show
    version_keys: Sequence[VersionKey]
    version_description: str
    description: str | None
    epilog: str | None
    examples: Sequence[str]
    use_shorthand_usage: bool
    show_defaults: bool


@final
class HelpRenderer:
    """Build help and usage text, styled for `stream` (stdout for help, stderr for errors).

    `path` holds the specs from the program down to the command the help is for.
    """

    def __init__(self, path: Sequence[Spec], cfg: HelpConfig, stream: TextIO) -> None:
        self._cfg = cfg
        self._stream = stream
        self._spec = path[-1]
        self._is_command = len(path) > 1
        self._prog = " ".join([cfg.prog, *(spec.name for spec in path[1:])])
        self._columns = shutil.get_terminal_size().columns

        # Required positionals always precede optional ones, so these are in display order
        self._positionals = self._spec.positionals
        self._options = self._spec.options
        self._global_options = [field for spec in path[:-1] for field in spec.options]

        # A code span naming an argument, e.g. `-v`, is styled like the argument
        self._styles_by_name = _styles_by_key([*self._options, *self._global_options])
        self._styles_by_name |= {field.label: field.style for field in self._positionals}
        self._styles_by_name |= dict.fromkeys([*cfg.help_keys, *cfg.version_keys], Styles.FLAG)
        self._styles_by_name |= {
            name: Styles.COMMAND
            for command in self._spec.commands.values()
            for name in (command.name, *command.aliases)
        }

    def help(self) -> str:
        cfg = self._cfg

        command_entries = [
            (self._command_entry(command), self._words(_summary(command.description)))
            for command in self._spec.commands.values()
        ]
        pos_entries = [
            (self._pos_label(field, Styles.OPTIONAL_POS), self._field_words(field))
            for field in self._positionals
        ]

        # Ungrouped options first, then each group in the order it first appears
        groups: dict[str, list[_Entry]] = {"Options": []}
        for field in self._options:
            groups.setdefault(field.decl.group, []).append(self._field_entry(field))

        if cfg.help_keys:
            help_entry = self._option_entry(cfg.help_keys, Styles.FLAG, None)
            groups["Options"].append((help_entry, self._words(cfg.help_description)))
        if cfg.version_keys:
            version_entry = self._option_entry(cfg.version_keys, Styles.FLAG, None)
            groups["Options"].append((version_entry, self._words(cfg.version_description)))

        entry_sections = [
            ("Commands", command_entries),
            ("Positionals", pos_entries),
            *groups.items(),
            ("Global options", [self._field_entry(field) for field in self._global_options]),
        ]

        # Descriptions start in one column across all sections, and wrap within the terminal
        width = max(
            (visible_len(entry) for _, entries in entry_sections for entry, _ in entries),
            default=0,
        )
        text_width = max(self._columns - len(_PAD) - width - 2, _MIN_TEXT_WIDTH)

        # A command's help is described by its docstring; examples and epilog are the program's
        description = self._spec.description if self._is_command else cfg.description
        examples = () if self._is_command else cfg.examples
        epilog = None if self._is_command else cfg.epilog

        sections = [self.usage()]
        if description:
            sections.append(self._code(description))
        for title, entries in entry_sections:
            if entries:
                lines = [
                    line
                    for entry, words in entries
                    for line in _described(entry, words, width, text_width)
                ]
                sections.append(self._section(title, lines))
        if examples:
            sections.append(self._section("Examples", map(self._example, examples)))

        text = "\n\n".join(sections)
        if epilog:
            # Whitespace (e.g. "\n" for a trailing blank line) is added as is, not as a section
            text += epilog if epilog.isspace() else f"\n\n{self._code(epilog)}"
        return text

    def usage(self) -> str:
        spec = self._spec
        # Required options and `any_of=` groups are listed even in shorthand usage, since they
        # must be given
        shown = self._options
        options: list[str] = []
        if self._options and self._cfg.use_shorthand_usage:
            shown = tuple(f for f in self._options if f.is_required or f.decl.any_of is not None)
            options.append(self._st("options", Styles.USAGE_OPT))

        # An `any_of=` group is shown once, in place of its first positional or else first member
        anchors = {
            next((field for field in members if field.decl.is_pos), members[0]): members
            for members in spec.any_of.values()
        }

        for field in shown:
            if field in anchors:
                options.append(self._any_of_usage(anchors[field]))
            elif field.decl.any_of is not None:
                continue
            elif (tag := field.decl.exclusive) is None:
                options.append(self._usage_option(field))
            elif field is spec.exclusive[tag][0]:
                # Options that can't be given together are shown as one: `[--json | --yaml]`
                choices = " | ".join(
                    self._usage_key(member) + self._ellipsis(member)
                    for member in spec.exclusive[tag]
                )
                options.append(self._st(choices, Styles.USAGE_OPT))

        positionals = [
            self._any_of_usage(anchors[field])
            if field in anchors
            else self._pos_label(field, Styles.USAGE_OPTIONAL_POS)
            for field in self._positionals
            if field in anchors or field.decl.any_of is None
        ]
        if attr := spec.command_attr:
            optional_style = Styles.USAGE_OPTIONAL_POS
            command_style = Styles.COMMAND if spec.command_required else optional_style
            positionals.append(self._st(attr, command_style))
        heading = [self._st("Usage", Styles.HEADING), self._st(self._prog, Styles.PROG)]

        return " ".join([*heading, *options, *positionals])

    def _any_of_usage(self, members: Sequence[Field]) -> str:
        """`(DIR | -g BNF)...` for at least one of them, or `(--json | --yaml)` for exactly one."""
        choices = " | ".join(
            self._pos_label(member, Styles.POS)
            if member.decl.is_pos
            else self._usage_key(member) + self._ellipsis(member)
            for member in members
        )
        exactly_one = members[0].decl.exclusive is not None
        many = "" if exactly_one else self._st("...", Styles.ELLIPSIS)
        return self._st(choices, Styles.USAGE_GROUP) + many

    def _words(self, text: str | None) -> list[str]:
        return self._code(text).split() if text else []

    def _code(self, text: str) -> str:
        """Style Markdown code spans when colored; uncolored text is left as written."""
        if not use_color(self._stream):
            return text

        def styled(span: re.Match[str]) -> str:
            if not span[1]:  # An escaped backtick
                return "`"
            code = span[2]
            # As in Markdown, one space each side is dropped, so a span can start with a backtick
            if code.startswith(" ") and code.endswith(" ") and code.strip():
                code = code[1:-1]
            return self._st(code, self._styles_by_name.get(code, Styles.CODE))

        return _CODE_SPAN.sub(styled, text)

    def _st(self, text: str, style_: Style) -> str:
        return style(text, style_, self._stream)

    def _section(self, title: str, lines: Iterable[str]) -> str:
        styled_title = self._st(title, Styles.HEADING)

        return "\n".join([styled_title, *(_PAD + line for line in lines)])

    def _pos_label(self, field: Field, optional_style: Style) -> str:
        """Style the positional's name, plus `...` if it takes many values."""
        style_ = Styles.POS if field.is_required else optional_style
        return self._st(field.label + self._ellipsis(field), style_)

    def _usage_option(self, field: Field) -> str:
        """`[-v]`, `[-t TAG]...` or `-n NAME`: brackets mark an option as optional."""
        # "..." after a list option: it can be repeated
        if field.is_required:
            return self._usage_key(field) + self._ellipsis(field)
        return self._st(self._usage_key(field), Styles.USAGE_OPT) + self._ellipsis(field)

    def _usage_key(self, field: Field) -> str:
        """`-c COUNT` or `--color {red,blue}`: the first key, plus a placeholder."""
        return self._st(_shown_keys(field)[0], field.style) + self._metavar(field.metavar)

    def _command_entry(self, command: Spec) -> str:
        """`ls, l`: the command's name, then its aliases."""
        return ", ".join(
            self._st(name, Styles.COMMAND) for name in (command.name, *command.aliases)
        )

    def _field_entry(self, field: Field) -> _Entry:
        entry = self._option_entry(_shown_keys(field), field.style, field.metavar)
        return entry, self._field_words(field)

    def _field_words(self, field: Field) -> list[str]:
        """Split the description into words, then add `[default: ...]` if it's shown."""
        note = self._default_note(field) if self._cfg.show_defaults else None
        return [*self._words(field.decl.description), *([note] if note else [])]

    def _default_note(self, field: Field) -> str | None:
        """`[default: 800]`, or `None` for a default not worth showing: none, `False` or empty."""
        if field.decl.default_help:
            return self._st(f"[default: {field.decl.default_help}]", Styles.DEFAULT)
        default = field.decl.default
        if default is MISSING or default is None or field.is_flag:
            return None

        values = cast("list[object]", default) if field.is_list else [default]
        if not values:
            return None
        shown = ", ".join(self._st(as_text(value), value_style(value)) for value in values)
        return self._st(f"[default: {shown}]", Styles.DEFAULT)

    def _option_entry(self, keys: Collection[str], style_: Style, metavar: str | None) -> str:
        """`-c, --count COUNT`, `    --color {a,b}` or `-h`, with long keys in one column."""
        ordered = sorted(keys, key=len)  # Short first
        # Shorts are always 2 chars ("-c"), so "-c, " or 4 spaces lines up every long key
        indent = "    " if ordered[0].startswith("--") else ""
        styled_keys = ", ".join(self._st(key, style_) for key in ordered)
        return indent + styled_keys + self._metavar(metavar)

    def _example(self, example: str) -> str:
        """Prefix `prog`, and style commands and known keys (e.g. `-w`) as in the help lists."""
        spec = self._spec
        styles_by_key = _styles_by_key(self._options)
        words = [self._st(self._prog, Styles.PROG)]

        for word in example.split():
            # Past a command's name, its own options are known too
            if command := spec.find_command(word):
                spec = command
                styles_by_key |= _styles_by_key(command.options)
                words.append(self._st(word, Styles.COMMAND))
            elif word in styles_by_key:
                words.append(self._st(word, styles_by_key[word]))
            else:
                words.append(word)

        return " ".join(words)

    def _metavar(self, metavar: str | None) -> str:
        """` COUNT`, with its leading space, or `""` if there's no metavar."""
        return f" {self._st(metavar, Styles.METAVAR)}" if metavar else ""

    def _ellipsis(self, field: Field) -> str:
        """`...` if the field takes many values, else `""`."""
        return self._st("...", Styles.ELLIPSIS) if field.is_list else ""


def _described(entry: str, words: Sequence[str], width: int, text_width: int) -> list[str]:
    """Put the words after `entry`, starting at `width` + 2, wrapped to `text_width`."""
    if not words:
        return [entry]
    first, *rest = _wrap(words, text_width)
    indent = " " * (width + 2)
    return [
        entry + " " * (width - visible_len(entry) + 2) + first,
        *(indent + line for line in rest),
    ]


def _wrap(words: Sequence[str], width: int) -> list[str]:
    """Fill lines with words up to `width` visible characters; a longer word gets its own line."""
    lines = [words[0]]
    for word in words[1:]:
        if visible_len(lines[-1]) + 1 + visible_len(word) > width:
            lines.append(word)
        else:
            lines[-1] += " " + word
    return lines


def _summary(description: str | None) -> str | None:
    """Get the first line of a command's description, without its period, for the commands list."""
    return description.partition("\n")[0].removesuffix(".") if description else None


def _styles_by_key(options: Iterable[Field]) -> dict[str, Style]:
    return {key: field.style for field in options for key in field.all_keys}


def _shown_keys(field: Field) -> tuple[str, ...]:
    """Get the keys as help shows them: a negatable flag's long key as `--[no-]color`."""
    if not field.negative_key:
        return field.keys
    return tuple(f"--[no-]{key[2:]}" if key == field.long_key else key for key in field.keys)
