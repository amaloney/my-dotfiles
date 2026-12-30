"""Decide what a tool call reaches: outside paths, broad searches and system programs.

Shared by `boundary_report.py` and `boundary_guard.py`, so that the two can't disagree. Shell commands are read just
closely enough to know which words run, which folder they run in, and which text is only written or searched for.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills" / "chat-provenance" / "scripts"))
from shared import find_repo_root  # pyrefly: ignore[missing-import]

SHELL_TOOLS = ("Bash", "Monitor")
PATH_KEYS = ("file_path", "path", "notebook_path")
SYSTEM_ROOTS = tuple(map(Path, ("/root", "/etc", "/run", "/mnt", "/media", "/srv", "/Users")))
ALLOWED_IN_HOME = (".config/harnesses", ".claude/skills", "miniconda3")

# `file://` names a local file, so it stays in the command and is checked like any other path.
URL = re.compile(r"\b(?!file:)[a-zA-Z][\w+.-]*://[^\s\"'`;|<>)]*")
VARIABLE = r"\$(?:(?:HOME|PWD|TMPDIR|CLAUDE_PROJECT_DIR)\b|\{(?:HOME|PWD|TMPDIR|CLAUDE_PROJECT_DIR)\})"
QUOTED_VARIABLE = re.compile(rf"({VARIABLE})[\"']/")
LEADING_VARIABLE = re.compile(rf"~(?=/|$)|{VARIABLE}")
PATH = re.compile(
    rf"""
    (?: (?<![\w./~$}}%+*?\]-]) | (?<=\s-\w) )     # a word start, or glued to a short flag as in -I/etc
    (?:
        ~(?=/) | (?<!=)~(?![^\s"'`;|&<>(),:])     # `~/x` or a lone `~`, but not the `=~` operator
      | {VARIABLE}
      | (?:[\w.@+-]+/)*\.\.(?![^\s"'`;|&<>(),:/]) # relative paths matter only when they climb with `..`
      | (?=/)
    )
    [^\s"'`;|&<>(),:${{}}\\]*
    """,
    re.VERBOSE,
)
SYSTEM_PROGRAMS = frozenset(
    ["tmux", "wl-paste", "wl-copy", "pbpaste", "xclip", "xsel", "sudo", "systemctl", "podman", "docker", "ssh"],
)
# For program text in another language, where a line that starts with one of the names is the best available sign.
SYSTEM_PROGRAM = re.compile(
    rf"""
    (?:^|[;&|(`\n])\s*
    (?:\w+=(?:"[^"]*"|'[^']*'|[^\s"']*)\s+)*
    (?:[\w.~/-]*/)?
    ({"|".join(sorted(SYSTEM_PROGRAMS))})
    (?![\w./=-])
    """,
    re.VERBOSE,
)

REDIRECT = re.compile(r"\d*(?:<<<|<<-?|<>|<&|<(?!\()|>>|>\||>&|>(?!\())|&>>?")
OPERATOR = re.compile(r"&&|\|\||;;&?|;&|\|&|[;|&()]")
ANSI_QUOTED = re.compile(r"\$'((?:[^'\\]|\\.)*)'?", re.DOTALL)
BACKTICKS = re.compile(r"`((?:[^`\\]|\\.)*)`?", re.DOTALL)
PARAMETER = re.compile(r"\$\{[^{}`(]*\}")
WORD_END = " \t\n;|&()<>"
# Stands for output that can't be known; keeps a path glued to it from being read as part of a longer word.
UNKNOWN_OUTPUT = "$()"

SHELLS = frozenset(("bash", "sh", "zsh", "dash", "ksh"))
WRITERS = frozenset(("cat", "tee"))
KEYWORDS = frozenset(("!", "{", "}", "if", "then", "elif", "else", "do", "while", "until"))
ASSIGNMENT = re.compile(r"\w+\+?=")
# Programs that run the rest of their arguments, with the options that take a separate value.
WRAPPERS: dict[str, frozenset[str]] = {
    "sudo": frozenset(("-u", "-g", "-C", "-h", "-p", "-U", "-D", "-R", "-T", "--user", "--group")),
    "doas": frozenset(("-u", "-C")),
    "nice": frozenset(("-n", "--adjustment")),
    "ionice": frozenset(("-c", "-n")),
    "time": frozenset(("-f", "-o", "--format", "--output")),
    "timeout": frozenset(("-s", "-k", "--signal", "--kill-after")),
    "xargs": frozenset(("-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s", "--max-args", "--max-procs", "--delimiter")),
    "env": frozenset(("-u", "-C", "--unset", "--chdir")),
    "stdbuf": frozenset(("-i", "-o", "-e")),
    "command": frozenset(),
    "builtin": frozenset(),
    "exec": frozenset(("-a",)),
    "nohup": frozenset(),
    "setsid": frozenset(),
}


@dataclass(frozen=True)
class Options:
    """How one program reads its command line, as far as search roots and patterns depend on it."""

    valued: frozenset[str] = frozenset()
    pattern: frozenset[str] = frozenset()  # options that give the pattern itself
    pattern_elsewhere: frozenset[str] = frozenset()  # options that leave no pattern among the plain arguments
    pattern_first: bool = False
    recursive: frozenset[str] = frozenset()  # needed for a recursive search; empty when every run is one
    roots: frozenset[str] = frozenset()
    rest_is_command: frozenset[str] = frozenset()
    prefers_input: bool = False  # searches piped input when it is given no root


GREP = Options(
    valued=frozenset(
        [
            "-A",
            "-B",
            "-C",
            "-D",
            "-d",
            "-m",
            "--include",
            "--exclude",
            "--exclude-dir",
            "--max-count",
            "--label",
            "--directories",
        ]
    ),
    pattern=frozenset(("-e", "--regexp")),
    pattern_elsewhere=frozenset(("-f", "--file")),
    pattern_first=True,
    recursive=frozenset(
        ["-r", "-R", "--recursive", "--dereference-recursive", "-d=recurse", "--directories=recurse"],
    ),
)
RIPGREP = Options(
    valued=frozenset(
        [
            "-A",
            "-B",
            "-C",
            "-E",
            "-M",
            "-T",
            "-d",
            "-g",
            "-j",
            "-m",
            "-r",
            "-t",
            "--after-context",
            "--before-context",
            "--color",
            "--colors",
            "--context",
            "--encoding",
            "--engine",
            "--glob",
            "--iglob",
            "--ignore-file",
            "--max-columns",
            "--max-count",
            "--max-depth",
            "--max-filesize",
            "--pre",
            "--replace",
            "--sort",
            "--sortr",
            "--threads",
            "--type",
            "--type-add",
            "--type-not",
        ],
    ),
    pattern=frozenset(("-e", "--regexp")),
    pattern_elsewhere=frozenset(("-f", "--file", "--files", "--type-list")),
    pattern_first=True,
    prefers_input=True,
)
FD = Options(
    valued=frozenset(
        [
            "-E",
            "-S",
            "-c",
            "-d",
            "-e",
            "-j",
            "-o",
            "-t",
            "--changed-before",
            "--changed-within",
            "--color",
            "--exclude",
            "--extension",
            "--max-depth",
            "--max-results",
            "--min-depth",
            "--owner",
            "--size",
            "--threads",
            "--type",
        ],
    ),
    pattern_first=True,
    roots=frozenset(("--search-path", "--base-directory", "-C")),
    rest_is_command=frozenset(("-x", "-X", "--exec", "--exec-batch")),
)
EZA = Options(
    valued=frozenset(["-I", "-L", "-s", "-t", "--ignore-glob", "--level", "--sort", "--time", "--time-style"]),
    recursive=frozenset(("-T", "-R", "--tree", "--recurse")),
)
SEARCHES: dict[str, Options] = {
    "grep": GREP,
    "egrep": GREP,
    "fgrep": GREP,
    "ugrep": GREP,
    "rgrep": replace(GREP, recursive=frozenset()),
    "rg": RIPGREP,
    "ag": Options(
        valued=frozenset(
            ["-A", "-B", "-C", "-G", "-m", "-p", "--depth", "--file-search-regex", "--ignore", "--ignore-dir"]
        ),
        pattern_first=True,
        prefers_input=True,
    ),
    "fd": FD,
    "fdfind": FD,
    "tree": Options(
        valued=frozenset(["-H", "-I", "-L", "-P", "-T", "-o", "--charset", "--filelimit", "--sort", "--timefmt"])
    ),
    "du": Options(
        valued=frozenset(["-B", "-X", "-d", "-t", "--block-size", "--exclude", "--max-depth", "--threshold"])
    ),
    "ls": Options(valued=frozenset(("-I", "-T", "-w")), recursive=frozenset(("-R", "--recursive"))),
    "eza": EZA,
    "exa": EZA,
}
SED = Options(
    valued=frozenset(("-l", "--line-length")),
    pattern=frozenset(("-e", "--expression")),
    pattern_elsewhere=frozenset(("-f", "--file")),
    pattern_first=True,
)
LOCATORS = frozenset(("locate", "plocate"))
FIND_LEADING_OPTION = re.compile(r"-(?:[HLP]+|O\d*|D)")


@dataclass
class Word:
    """One shell word: its value without quotes, its text as written, and the scripts it runs through `$(…)`."""

    value: str = ""
    raw: str = ""
    role: str = "argument"  # or "target" of a redirection, or "comment"
    scripts: list[list[Segment | str]] = field(default_factory=list)


@dataclass
class Segment:
    """One simple command, up to the next shell operator."""

    words: list[Word] = field(default_factory=list)
    heredocs: list[Word] = field(default_factory=list)
    reads_file: bool = False


@dataclass(frozen=True)
class Place:
    """Where a shell currently is; a folder of None can't be known."""

    folder: Path | None
    previous: Path | None = None
    stack: tuple[Path | None, ...] = ()


@dataclass(frozen=True)
class Reached:
    """What a tool call reaches, each in order of appearance and without repeats."""

    outside: tuple[str, ...]
    searches: tuple[str, ...]
    programs: tuple[str, ...]


class ShellReader:
    """Split shell text into segments and the operators between them."""

    def __init__(self, text: str) -> None:
        """Start at the beginning of the text.

        Args:
            text: Shell source.
        """
        self.text = text
        self.position = 0
        self.pending: list[tuple[Segment, Word, bool]] = []

    def read_script(self, closer: str = "") -> list[Segment | str]:
        """Read commands until the text ends or an unmatched closer turns up.

        Args:
            closer: Character that ends a nested script; empty at the top level.

        Returns:
            list[Segment | str]: Commands in order, with the operators between them.
        """
        items: list[Segment | str] = []
        segment = Segment()
        depth = 0
        while self.position < len(self.text):
            character = self.text[self.position]
            if self.text.startswith("\\\n", self.position):
                self.position += 2
            elif character in " \t":
                self.position += 1
            elif character == "#":
                end = self.text.find("\n", self.position)
                end = len(self.text) if end < 0 else end
                segment.words.append(Word(raw=self.text[self.position : end], role="comment"))
                self.position = end
            elif character == closer and depth == 0:
                self.position += 1
                break
            elif character == "\n":
                self.position += 1
                items += [segment, ";"]
                segment = Segment()
                self.read_heredocs(closer)
            elif self.text.startswith("((", self.position) and self.text.find("))", self.position) > 0:
                segment.words.append(self.read_arithmetic(2))
            elif redirect := REDIRECT.match(self.text, self.position):
                self.position = redirect.end()
                self.read_redirect(segment, redirect.group().lstrip("0123456789"))
            elif operator := OPERATOR.match(self.text, self.position):
                self.position = operator.end()
                depth += {"(": 1, ")": -1}.get(character, 0)
                items += [segment, "|" if operator.group() == "|&" else operator.group()]
                segment = Segment()
            else:
                segment.words.append(self.read_word())
        items.append(segment)
        return [item for item in items if isinstance(item, str) or item.words]

    def read_redirect(self, segment: Segment, operator: str) -> None:
        """Keep a redirection's target apart, since it is no argument of the program.

        Args:
            segment: Command the redirection belongs to.
            operator: Redirection operator without its file number.
        """
        while self.text[self.position : self.position + 1] in (" ", "\t"):
            self.position += 1
        word = self.read_word()
        if operator in ("<<", "<<-"):
            self.pending.append((segment, word, operator == "<<-"))
            return
        word.role = "target"
        segment.words.append(word)
        segment.reads_file = segment.reads_file or operator.startswith("<")

    def read_heredocs(self, closer: str) -> None:
        """Attach the bodies that start on this line to the commands that asked for them.

        Args:
            closer: Character that ends the nested script being read; empty at the top level.
        """
        for segment, delimiter, strips_tabs in self.pending:
            lines = []
            while self.position < len(self.text):
                end = self.text.find("\n", self.position)
                end = len(self.text) if end < 0 else end
                line = self.text[self.position : end]
                content = line.lstrip("\t") if strips_tabs else line
                # Bash also ends the body at `EOF)` when the heredoc sits in `$(…)`.
                if closer and content.startswith(delimiter.value + closer):
                    self.position = end - len(content) + len(delimiter.value)
                    break
                self.position = end + 1
                if content == delimiter.value:
                    break
                lines.append(content)
            body = "\n".join(lines)
            word = Word(body, body)
            if delimiter.raw == delimiter.value:
                word = Word()
                ShellReader(body).read_quoted(word, "")
            segment.heredocs.append(word)
        self.pending = []

    def read_word(self) -> Word:
        """Read up to the next unquoted blank or operator.

        Returns:
            Word: The word, empty when none starts here.
        """
        word = Word()
        if self.text.startswith(("<(", ">("), self.position):
            self.position += 2
            word.scripts.append(self.read_script(")"))
            word.value = word.raw = UNKNOWN_OUTPUT
        while self.position < len(self.text) and self.text[self.position] not in WORD_END:
            character = self.text[self.position]
            if character == "\\":
                pair = self.text[self.position : self.position + 2]
                self.position += 2
                if pair != "\\\n":
                    word.raw += pair
                    word.value += pair[1:]
            elif character == "'":
                end = self.text.find("'", self.position + 1)
                end = len(self.text) if end < 0 else end
                word.raw += self.text[self.position : end + 1]
                word.value += self.text[self.position + 1 : end]
                self.position = end + 1
            elif character == '"':
                self.position += 1
                word.raw += '"'
                self.read_quoted(word, '"')
                word.raw += '"'
            elif quoted := ANSI_QUOTED.match(self.text, self.position):
                self.position = quoted.end()
                word.raw += quoted.group()
                word.value += quoted.group(1)
            elif not self.read_substitution(word):
                word.raw += character
                word.value += character
                self.position += 1
        return word

    def read_quoted(self, word: Word, closer: str) -> None:
        """Read text in which only substitutions are special, as in double quotes.

        Args:
            word: Word that receives the text.
            closer: Character that ends the text; empty to read all of it.
        """
        while self.position < len(self.text):
            character = self.text[self.position]
            if character == closer:
                self.position += 1
                return
            if character == "\\":
                pair = self.text[self.position : self.position + 2]
                word.raw += pair
                word.value += pair[1:] if pair[1:] in tuple('$`"\\') else pair
                self.position += 2
            elif not self.read_substitution(word):
                word.raw += character
                word.value += character
                self.position += 1

    def read_arithmetic(self, opening: int) -> Word:
        """Read `((…))` as text, because `<<` is a shift there and no heredoc.

        Args:
            opening: Length of the opening, which is one longer for `$((`.

        Returns:
            Word: The text, with any scripts nested in it.
        """
        end = self.text.find("))", self.position)
        inner = ShellReader(self.text[self.position + opening : end])
        self.position = end + 2
        # `<<` is a shift here and must not start a heredoc, so the text is read as if it were quoted.
        word = Word(role="comment")
        inner.read_quoted(word, "")
        return word

    def read_substitution(self, word: Word) -> bool:
        """Read a `$…` or backtick expression, if one starts here.

        Args:
            word: Word that receives it.

        Returns:
            bool: False when ordinary text starts here.
        """
        if self.text.startswith("$((", self.position) and self.text.find("))", self.position) > 0:
            inner = self.read_arithmetic(3)
            word.scripts += inner.scripts
            word.raw += f"$(({inner.raw}))"
            word.value += UNKNOWN_OUTPUT
        elif self.text.startswith("$(", self.position):
            self.position += 2
            word.scripts.append(self.read_script(")"))
            word.raw += UNKNOWN_OUTPUT
            word.value += UNKNOWN_OUTPUT
        elif parameter := PARAMETER.match(self.text, self.position):
            self.position = parameter.end()
            word.raw += parameter.group()
            word.value += parameter.group()
        elif backticks := BACKTICKS.match(self.text, self.position):
            self.position = backticks.end()
            script = re.sub(r"\\([`$\\])", r"\1", backticks.group(1))
            word.scripts.append(ShellReader(script).read_script())
            word.raw += UNKNOWN_OUTPUT
            word.value += UNKNOWN_OUTPUT
        else:
            return False
        return True


def find_programs(segment: Segment) -> tuple[list[str], list[Word]]:
    """Look past assignments, keywords and wrappers such as `sudo` for what really runs.

    Args:
        segment: Command to read.

    Returns:
        tuple[list[str], list[Word]]: Wrappers and the final program, then its arguments.
    """
    words = [word for word in segment.words if word.role == "argument"]
    programs: list[str] = []
    position = 0
    while position < len(words):
        value = words[position].value
        position += 1
        if ASSIGNMENT.match(value) or value in KEYWORDS:
            continue
        program = value.rsplit("/", 1)[-1]
        programs.append(program)
        if program not in WRAPPERS:
            break
        while position < len(words) and words[position].value.startswith("-"):
            option = words[position].value
            if program == "command" and option in ("-v", "-V"):
                return programs, []
            position += 2 if option in WRAPPERS[program] else 1
        position += program == "timeout"
    return programs, words[position:]


def read_options(arguments: list[Word], options: Options) -> tuple[list[Word], list[tuple[str, str]], list[Word]]:
    """Tell search roots from option values and patterns, which only look like paths.

    Args:
        arguments: Words after the program name.
        options: How the program reads its options.

    Returns:
        tuple[list[Word], list[tuple[str, str]], list[Word]]: Plain arguments, options with values, and patterns.
    """
    plain: list[Word] = []
    given: list[tuple[str, str]] = []
    patterns: list[Word] = []
    takes_value = options.valued | options.pattern | options.pattern_elsewhere | options.roots
    # These share a set with options that do take a value, but stand alone.
    takes_value -= {"--files", "--type-list"}
    remaining = list(arguments)
    while remaining:
        word = remaining.pop(0)
        value = word.value
        if value == "--":
            plain += remaining
            break
        if not value.startswith("-") or value == "-":
            plain.append(word)
            continue
        if value.startswith("--"):
            name, separator, attached = value.partition("=")
            names = [name]
        else:
            names = []
            separator = attached = ""
            for index, letter in enumerate(value[1:], start=2):
                names.append(f"-{letter}")
                if names[-1] in takes_value:
                    separator = attached = value[index:]
                    break
        if options.rest_is_command.intersection(names):
            break
        source = word
        if names[-1] in takes_value and not separator and remaining:
            source = remaining.pop(0)
            attached = source.value
        if names[-1] in options.pattern:
            patterns.append(source)
        given += [(name, "") for name in names[:-1]]
        given.append((names[-1], attached))
    has_pattern = any(name in options.pattern | options.pattern_elsewhere for name, _value in given)
    if options.pattern_first and not has_pattern and plain:
        patterns.append(plain.pop(0))
    return plain, given, patterns


def heredoc_reader(items: list[Segment | str], index: int) -> str:
    """Find the program that ends up with a heredoc's text.

    Args:
        items: Script that holds the command.
        index: Position of the command with the heredoc.

    Returns:
        str: Program name; `cat` or `tee` when the text is only written.
    """
    # `cat` and `tee` pass the text on, so in a pipe the first other program is the one that gets it.
    while True:
        segment = items[index]
        programs = find_programs(segment)[0] if isinstance(segment, Segment) else ["("]
        program = programs[-1] if programs else "cat"
        if program not in WRITERS or items[index + 1 : index + 2] != ["|"] or index + 2 >= len(items):
            return program
        index += 2


class Survey:
    """Collect what a tool call reaches while following its commands from folder to folder."""

    def __init__(self, start_dir: Path, project_root: Path, extra_allowed: Iterable[Path]) -> None:
        """Prepare the folders that count as inside.

        Args:
            start_dir: Folder the call starts in.
            project_root: Folder of the project.
            extra_allowed: Further folders that never count as outside.
        """
        self.home = Path.home()
        self.homes = (self.home, self.home.resolve())
        self.project_root = project_root
        self.projects = [project_root, project_root.resolve()]
        # A project reached through a symlink keeps that spelling in its commands, so it counts as inside too.
        resolved = start_dir.resolve()
        if resolved.is_relative_to(self.projects[-1]):
            climb = len(resolved.relative_to(self.projects[-1]).parts)
            spelled = (start_dir, *start_dir.parents)[climb : climb + 1]
            self.projects += [root for root in spelled if root.resolve() == self.projects[-1]]
        self.allowed = [*self.projects, *extra_allowed, *(self.home / folder for folder in ALLOWED_IN_HOME)]
        self.outside: dict[str, None] = {}
        self.searches: dict[str, None] = {}
        self.programs: dict[str, None] = {}

    def resolve(self, raw_path: str, folder: Path | None) -> Path | None:
        """Turn a path as written into an absolute one, without following symlinks.

        Args:
            raw_path: Path that may start with `~` or a known variable, or be relative.
            folder: Current folder, or None when it can't be known.

        Returns:
            Path | None: The path, or None when it depends on something unknown.
        """
        leading = LEADING_VARIABLE.match(raw_path)
        if leading:
            name = leading.group().strip("${}")
            temp_folder = os.environ.get("TMPDIR")
            base = {
                "~": self.home,
                "HOME": self.home,
                "PWD": folder,
                "TMPDIR": Path(temp_folder) if temp_folder else None,
                "CLAUDE_PROJECT_DIR": self.project_root,
            }[name]
            if base is None:
                return None
            raw_path = f"{base}{raw_path[leading.end() :]}"
        if folder is None and not raw_path.startswith("/"):
            return None
        normalized = os.path.normpath((folder or Path("/")) / raw_path)
        # normpath keeps a leading double slash, which would compare unequal to every root.
        return Path("/" + normalized.lstrip("/"))

    def locate(self, value: str, folder: Path | None) -> Path | None:
        """Resolve a word that must name one folder, as for `cd`.

        Args:
            value: Word without quotes.
            folder: Current folder, or None when it can't be known.

        Returns:
            Path | None: The folder, or None when a variable or wildcard hides it.
        """
        leading = LEADING_VARIABLE.match(value)
        rest = value[leading.end() :] if leading else value
        if re.search(r"[$*?\[]", rest) or rest.startswith("~"):
            return None
        return self.resolve(value, folder)

    def note_path(self, raw_path: str, folder: Path | None) -> None:
        """Record a path that lands in the home folder or a system folder, away from the allowed ones.

        Args:
            raw_path: Path as written.
            folder: Current folder, or None when it can't be known.
        """
        path = self.resolve(raw_path, folder)
        if path is None:
            # An unknown folder could be anywhere, but only a path that climbs can leave it.
            if ".." in Path(raw_path).parts:
                self.outside[raw_path] = None
        elif not any(path.is_relative_to(root) for root in self.allowed) and any(
            path.is_relative_to(root) for root in (*self.homes, *SYSTEM_ROOTS)
        ):
            self.outside[str(path)] = None

    def note_text(self, text: str, folder: Path | None) -> None:
        """Check everything in a text that looks like a path.

        Args:
            text: Command text with its quotes, or program text.
            folder: Current folder, or None when it can't be known.
        """
        searchable = QUOTED_VARIABLE.sub(r"\1/", URL.sub(" ", text)).replace("file://", " ")
        for match in PATH.finditer(searchable):
            self.note_path(match.group(), folder)

    def note_search(self, value: str, folder: Path | None) -> None:
        """Record a search root that holds far more than the project.

        Args:
            value: Search root as written.
            folder: Current folder, or None when it can't be known.
        """
        # `/*` hands over everything in `/`, which is the same search.
        path = self.locate(re.sub(r"(?<=/)\*+/?$", "", value), folder)
        if path is None:
            return
        above_project = any(path in root.parents for root in self.projects)
        if path == Path("/") or path in self.homes or above_project:
            self.searches[str(path)] = None

    def walk(self, items: list[Segment | str], place: Place) -> None:
        """Visit the commands of a script, following each change of folder.

        Args:
            items: Commands and operators.
            place: Where the shell starts.
        """
        saved: list[Place] = []
        for index, item in enumerate(items):
            if item == "(":
                saved.append(place)
            elif item == ")":
                place = saved.pop() if saved else place
            elif isinstance(item, Segment):
                before = items[index - 1] if index else ""
                after = items[index + 1] if index + 1 < len(items) else ""
                reader = heredoc_reader(items, index) if item.heredocs else ""
                self.visit(item, place, before == "|", reader)
                # Parts of a pipe and background jobs run in a shell of their own.
                if before != "|" and after not in ("|", "&"):
                    place = self.move(item, place)

    def visit(self, segment: Segment, place: Place, piped: bool, reader: str) -> None:
        """Record what one command reaches.

        Args:
            segment: Command to read.
            place: Where the shell is before the command.
            piped: Whether another command feeds it.
            reader: Program that ends up with its heredocs.
        """
        for word in (*segment.words, *segment.heredocs):
            for script in word.scripts:
                self.walk(script, place)
        programs, arguments = find_programs(segment)
        self.programs.update(dict.fromkeys(name for name in programs if name in SYSTEM_PROGRAMS))
        program = programs[-1] if programs else ""

        skipped: list[Word] = []
        if program == "eval":
            skipped = arguments
            self.walk(ShellReader(" ".join(word.value for word in arguments)).read_script(), place)
        elif program in SHELLS:
            skipped = self.shell_script(arguments)
            for word in skipped:
                self.walk(ShellReader(word.value).read_script(), place)
        elif program == "ssh":
            self.visit_remote(" ".join(word.value for word in arguments[1:]))
        elif program == "sed":
            skipped = read_options(arguments, SED)[2]
        elif program in SEARCHES:
            reads_input = piped or segment.reads_file or bool(segment.heredocs)
            skipped = self.visit_search(program, arguments, place, reads_input, "xargs" in programs)
        elif program == "find":
            self.visit_find(arguments, place, "xargs" in programs)
        elif program in LOCATORS:
            self.searches["/"] = None
        elif program == "cd" and not arguments:
            self.note_path("~", place.folder)

        kept = [word.raw for word in segment.words if not any(word is other for other in skipped)]
        self.note_text(" ".join(kept), place.folder)
        for heredoc in segment.heredocs:
            if reader in SHELLS:
                self.walk(ShellReader(heredoc.value).read_script(), place)
            elif reader not in WRITERS:
                self.note_text(heredoc.raw, place.folder)
                self.programs.update(dict.fromkeys(SYSTEM_PROGRAM.findall(heredoc.raw)))

    def shell_script(self, arguments: list[Word]) -> list[Word]:
        """Find the script in `bash -c '…'`, which is quoted but does run.

        Args:
            arguments: Words after the shell's name.

        Returns:
            list[Word]: The word that holds the script, or nothing.
        """
        for index, word in enumerate(arguments):
            if not word.value.startswith(("-", "+")):
                break
            if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", word.value):
                return next(([later] for later in arguments[index + 1 :] if not later.value.startswith("-")), [])
        return []

    def visit_remote(self, script: str) -> None:
        """Record the programs an `ssh` command starts on the other machine.

        Args:
            script: Command given to `ssh`.
        """
        # Paths and searches in it are on another machine; the raw text is still checked like any other argument.
        remote = Survey(Path("/"), Path("/"), ())
        remote.walk(ShellReader(script).read_script(), Place(None))
        self.programs.update(remote.programs)

    def visit_search(
        self,
        program: str,
        arguments: list[Word],
        place: Place,
        reads_input: bool,
        through_xargs: bool,
    ) -> list[Word]:
        """Record the roots of a search program.

        Args:
            program: Name of the program.
            arguments: Words after the program name.
            place: Where the shell is before the command.
            reads_input: Whether it is given input to search.
            through_xargs: Whether xargs adds more arguments later.

        Returns:
            list[Word]: Patterns, which are not paths.
        """
        options = SEARCHES[program]
        plain, given, patterns = read_options(arguments, options)
        names = {name for name, _value in given} | {f"{name}={value}" for name, value in given}
        if options.recursive and not options.recursive & names:
            return patterns
        roots = [word.value for word in plain] + [value for name, value in given if name in options.roots]
        # xargs adds the roots later, where they can't be seen.
        if not roots and not through_xargs and not (options.prefers_input and reads_input):
            roots = ["."]
        for root in roots:
            self.note_search(root, place.folder)
        return patterns

    def visit_find(self, arguments: list[Word], place: Place, through_xargs: bool) -> None:
        """Record the roots of `find`, whose options follow rules of their own.

        Args:
            arguments: Words after the program name.
            place: Where the shell is before the command.
            through_xargs: Whether xargs adds more arguments later.
        """
        values = [word.value for word in arguments]
        while values and FIND_LEADING_OPTION.fullmatch(values[0]):
            values = values[2:] if values[0] == "-D" else values[1:]
        ends = [index for index, value in enumerate(values) if value.startswith("-") or value in ("(", "!")]
        roots = values[: ends[0]] if ends else values
        for root in roots or ([] if through_xargs else ["."]):
            self.note_search(root, place.folder)

    def move(self, segment: Segment, place: Place) -> Place:
        """Follow `cd`, `pushd` and `popd`.

        Args:
            segment: Command to read.
            place: Where the shell is before the command.

        Returns:
            Place: Where the shell is afterwards.
        """
        programs, arguments = find_programs(segment)
        program = programs[-1] if programs else ""
        values = [word.value for word in arguments if word.value == "-" or not word.value.startswith("-")]
        target = values[0] if values else ""
        if program == "cd":
            folder = place.previous if target == "-" else self.locate(target or "~", place.folder)
            return Place(folder, place.folder, place.stack)
        if program == "pushd":
            if target and not target.startswith("+"):
                return Place(self.locate(target, place.folder), place.folder, (*place.stack, place.folder))
            top = place.stack[-1] if place.stack and not target else None
            return Place(top, place.folder, (*place.stack[:-1], place.folder))
        if program == "popd":
            return Place(place.stack[-1] if place.stack else None, place.folder, place.stack[:-1])
        return place


def file_tool_paths(tool_name: str, tool_input: dict) -> list[str]:
    """Collect the paths a file tool is given.

    Args:
        tool_name: Tool name.
        tool_input: Tool input.

    Returns:
        list[str]: Paths as written, without URLs.
    """
    values = [tool_input.get(key) for key in PATH_KEYS]
    paths = [value for value in values if isinstance(value, str) and value and not URL.match(value)]
    pattern = tool_input.get("pattern")
    if tool_name == "Glob" and isinstance(pattern, str):
        # The folder a pattern starts from is as good as a path; without one, the pattern stays in `path`.
        literal = re.split(r"[*?\[{]", pattern, maxsplit=1)[0]
        folder = literal if literal == pattern else literal[: literal.rfind("/") + 1]
        if folder.startswith(("/", "~")):
            return [folder]
        if ".." in Path(folder).parts:
            return [f"{paths[0]}/{folder}" if paths else folder]
    return paths


def find_project_root(transcript: Path | None, payload_dir: Path) -> Path:
    """Find the project a session belongs to, whatever folder it has moved to since.

    Args:
        transcript: Session transcript, if known; it may not exist yet.
        payload_dir: Folder to fall back to when the transcript names none.

    Returns:
        Path: Folder of the project.
    """
    from_environment = os.environ.get("CLAUDE_PROJECT_DIR")
    if from_environment:
        return Path(from_environment)
    start = payload_dir
    if transcript and transcript.is_file():
        with transcript.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:  # a broken line can't name a folder; the report raises the alarm about it
                    continue
                if isinstance(record, dict) and record.get("cwd"):
                    start = Path(record["cwd"])
                    break
    return find_repo_root(start) or start


def reached(
    tool_name: str,
    tool_input: dict,
    start_dir: Path,
    project_root: Path,
    extra_allowed: Iterable[Path] = (),
) -> Reached:
    """Work out what a tool call reaches, before or after it runs.

    Args:
        tool_name: Tool name.
        tool_input: Tool input.
        start_dir: Folder the call starts in.
        project_root: Folder of the project.
        extra_allowed: Further folders that never count as outside.

    Returns:
        Reached: Outside paths, broad searches and system programs.
    """
    survey = Survey(start_dir, project_root, extra_allowed)
    if tool_name in SHELL_TOOLS:
        survey.walk(ShellReader(str(tool_input.get("command", ""))).read_script(), Place(start_dir))
    else:
        paths = file_tool_paths(tool_name, tool_input)
        for path in paths:
            survey.note_path(path, start_dir)
        if tool_name in ("Grep", "Glob"):
            for path in paths or ["."]:
                survey.note_search(path, start_dir)
    return Reached(tuple(survey.outside), tuple(survey.searches), tuple(survey.programs))
