""""""
from __future__ import annotations

import importlib
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from installer import checks, environment, runtime

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "migrations"

WEB = checks.WEB

DONE = "done"
ALREADY = "already"
BLOCKED = "blocked"

WAITING = "waiting"

TAIL = 12

QUIET_PREFIXES = (
    "Requirement already satisfied",
    "Obtaining file:",
    "Installing build dependencies",
    "Checking if build backend",
    "Getting requirements to build",
    "Preparing editable metadata",
    "Building wheels for collected packages",
    "Building editable for",
    "Created wheel for",
    "Stored in directory",
    "Attempting uninstall",
    "Found existing installation",
    "Uninstalling ",
    "[notice]",
    "run `npm fund`",
)

def _worth_echoing(line: str) -> bool:
    """"""
    return not line.strip().startswith(QUIET_PREFIXES)

@dataclass(frozen=True)
class Outcome:
    """"""

    name: str
    status: str
    detail: str
    remedy: tuple[str, ...] = ()

@dataclass(frozen=True)
class Migrated:
    """"""

    applied: tuple[str, ...]
    stamp: int

class Narrator:
    """"""

    MARKS = {DONE: "+", ALREADY: ".", BLOCKED: "!", WAITING: "~"}

    def __init__(self, out: TextIO):
        self.out = out
        tty = bool(getattr(out, "isatty", lambda: False)())
        self.dim = "\033[2m" if tty else ""
        self.bold = "\033[1m" if tty else ""
        self.green = "\033[32m" if tty else ""
        self.amber = "\033[33m" if tty else ""
        self.red = "\033[31m" if tty else ""
        self.off = "\033[0m" if tty else ""

    def colour_for(self, status: str) -> str:
        return {DONE: self.green, ALREADY: self.dim,
                BLOCKED: self.red, WAITING: self.amber}.get(status, "")

    def step(self, number: int, total: int, headline: str) -> None:
        print(f"\n  {self.dim}[{number}/{total}]{self.off}  {self.bold}{headline}{self.off}",
              file=self.out, flush=True)

    def detail(self, text: str) -> None:
        print(f"          {text}", file=self.out, flush=True)

    def verdict(self, status: str, text: str) -> None:
        """"""
        colour = self.colour_for(status)
        mark = self.MARKS.get(status, " ")
        print(f"      {colour}{mark}{self.off}   {colour}{text}{self.off}",
              file=self.out, flush=True)

    def child(self, line: str) -> None:
        print(f"        {self.dim}| {line}{self.off}", file=self.out, flush=True)

Runner = Callable[..., tuple[int, list[str]]]

def stream(command: Sequence[str], narrator: Narrator,
           cwd: Path | None = None) -> tuple[int, list[str]]:
    """"""

    argv = list(command)
    if argv:
        resolved = shutil.which(argv[0])
        if resolved:
            argv[0] = resolved

    try:
        process = subprocess.Popen(
            argv,
            cwd=str(cwd) if cwd is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        return 127, [f"{command[0]} could not be run: {exc}"]

    tail: list[str] = []
    for line in process.stdout or ():
        line = line.rstrip()
        if not line:
            continue
        if _worth_echoing(line):
            narrator.child(line)
        tail.append(line)
        del tail[:-TAIL]
    return process.wait(), tail

def _statements(sql: str) -> Iterator[str]:
    """"""
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            buffer = ""
            if statement:
                yield statement
    if buffer.strip():
        yield buffer.strip()

def pending(directory: Path, stamp: int) -> list[tuple[int, Path]]:
    """"""
    found: list[tuple[int, Path]] = []
    for path in directory.glob("*.sql"):
        head, _, _ = path.name.partition("_")
        if head.isdigit() and int(head) > stamp:
            found.append((int(head), path))
    return sorted(found)

def migrate(database: Path, directory: Path) -> Migrated:
    """"""
    connection = sqlite3.connect(database)

    connection.isolation_level = None
    applied: list[str] = []
    try:
        stamp = int(connection.execute("PRAGMA user_version").fetchone()[0])
        for number, path in pending(directory, stamp):
            connection.execute("BEGIN IMMEDIATE")
            try:
                for statement in _statements(path.read_text(encoding="utf-8")):
                    connection.execute(statement)

                connection.execute(f"PRAGMA user_version = {number}")
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise
            applied.append(path.name)
            stamp = number
    finally:
        connection.close()
    return Migrated(tuple(applied), stamp)

def step_interpreter(narrator: Narrator) -> Outcome:
    result = checks.check_python()
    if result.status == checks.FAIL:
        return Outcome("interpreter", BLOCKED, result.summary, result.remedy)
    return Outcome("interpreter", ALREADY, result.summary)

def step_settings(narrator: Narrator) -> Outcome:
    created = False
    if not environment.ENV_FILE.exists():
        if not environment.ENV_TEMPLATE.exists():
            return Outcome(
                "settings", BLOCKED,
                f"there is no {environment.ENV_TEMPLATE.name} to copy",
                (
                    f"Expected {environment.ENV_TEMPLATE}. Restore it:",
                    f"    git checkout -- {environment.ENV_TEMPLATE.name}",
                ),
            )
        shutil.copyfile(environment.ENV_TEMPLATE, environment.ENV_FILE)
        created = True
        narrator.detail(f"wrote {environment.ENV_FILE.name} from the template")

    absent = environment.missing(environment.load())
    detail = "written from the template" if created else "in place"
    if absent:
        detail += f"; {len(absent)} value(s) the application will ask for"
    return Outcome("settings", DONE if created else ALREADY, detail)

def step_dependencies(narrator: Narrator, run: Runner) -> Outcome:
    result = checks.check_dependencies(include_browser=False)
    if result.status == checks.PASS:
        return Outcome("dependencies", ALREADY, result.summary)

    narrator.detail("installing into " + sys.executable)
    narrator.detail("This downloads and builds wheels. Several minutes on a")
    narrator.detail("first run, seconds on every run after it.")
    code, tail = run((sys.executable, "-m", "pip", "install", "-e", str(ROOT)), narrator)
    if code != 0:
        return Outcome(
            "dependencies", BLOCKED,
            f"pip exited {code}",
            tuple(
                ["The last lines it printed:"]
                + [f"    {line}" for line in tail]
                + [
                    "Run it again yourself to see the whole output:",
                    f'    "{sys.executable}" -m pip install -e .',
                ]
            ),
        )

    importlib.invalidate_caches()
    checks.forget_installed_modules()

    confirmed = checks.check_dependencies(include_browser=False)
    if confirmed.status != checks.PASS:

        return Outcome("dependencies", BLOCKED, confirmed.summary, confirmed.remedy)
    return Outcome("dependencies", DONE, confirmed.summary)

def step_runtime_directory(narrator: Narrator, settings: dict[str, str]) -> Outcome:
    try:
        directory = runtime.data_directory(settings)
    except runtime.RuntimeLocationError as exc:
        return Outcome("runtime directory", BLOCKED, "could not be resolved", (str(exc),))

    if runtime.is_inside_checkout(directory):
        return Outcome(
            "runtime directory", BLOCKED,
            f"{directory} is inside this repository",
            (
                "Runtime state does not live in the checkout. A .gitignore line",
                "does not reach a file-sync client, and a live SQLite database",
                "in a synced folder is three files replicated independently.",
                "Unset FARM_DATA to use the per-platform default, or point it",
                "outside this tree.",
            ),
        )

    existed = directory.exists()
    if not existed:
        try:
            directory.mkdir(parents=True)
        except OSError as exc:
            return Outcome(
                "runtime directory", BLOCKED,
                f"{directory} could not be created",
                (
                    f"{type(exc).__name__}: {exc}",
                    "Create it by hand, or set FARM_DATA to a directory this",
                    "user can write to.",
                ),
            )
    problem = runtime.writable(directory)
    if problem:
        return Outcome(
            "runtime directory", BLOCKED,
            f"{directory} cannot be written to",
            (problem, "Fix its permissions, or set FARM_DATA elsewhere."),
        )
    return Outcome(
        "runtime directory",
        ALREADY if existed else DONE,
        f"{'ready' if existed else 'created'} at {directory}",
    )

def step_database(narrator: Narrator, settings: dict[str, str]) -> Outcome:
    if not MIGRATIONS.is_dir():
        return Outcome(
            "database", WAITING,
            "no library database yet -- this checkout ships no migrations",
            (
                f"Numbered files at {checks.short(MIGRATIONS)}, named 001_init.sql",
                "and upward, arrive with server/. This step applies every one of",
                "them the moment they exist, and needs no change here to do it.",
                "It will not invent a schema in the meantime: a database whose",
                "shape came from a guess is worse than no database, and the",
                "guess is invisible until the first reindex.",
            ),
        )
    try:
        directory = runtime.data_directory(settings)
    except runtime.RuntimeLocationError as exc:
        return Outcome("database", BLOCKED, "the data directory is unresolved", (str(exc),))
    if not directory.is_dir():
        return Outcome(
            "database", BLOCKED, "the runtime directory is not ready",
            ("Fix the runtime directory step above; the database lives inside it.",),
        )

    database = directory / runtime.LIBRARY_DB
    narrator.detail(str(database))
    try:
        migrated = migrate(database, MIGRATIONS)
    except (sqlite3.Error, OSError) as exc:
        return Outcome(
            "database", BLOCKED,
            "a migration failed and was rolled back",
            (
                f"{type(exc).__name__}: {exc}",
                "The database is unchanged: each migration and its stamp land",
                "in one transaction. Fix the SQL and run setup again.",
            ),
        )
    if not migrated.applied:
        return Outcome("database", ALREADY, f"already at stamp {migrated.stamp}")
    for name in migrated.applied:
        narrator.detail(f"applied {name}")
    return Outcome(
        "database", DONE,
        f"{len(migrated.applied)} migration(s) applied, now at stamp {migrated.stamp}",
    )

def step_browser_application(narrator: Narrator, run: Runner) -> Outcome:
    manifest = WEB / "package.json"
    if not manifest.exists():
        return Outcome(
            "browser application", WAITING,
            f"nothing to install yet -- this checkout ships no {checks.short(manifest)}",
            (
                "The browser application is built in its own session. This step",
                "installs its dependencies the moment the manifest exists, and",
                "will not guess at them before that.",
            ),
        )
    if (WEB / "node_modules").is_dir():
        return Outcome("browser application", ALREADY, "dependencies already installed")
    if shutil.which("npm") is None:
        return Outcome(
            "browser application", BLOCKED,
            "npm is not on PATH",
            (
                "Install Node, which brings npm with it, then run setup again.",
                "Only the browser application needs it -- the server and the",
                "render farm are Python and are already handled above.",
            ),
        )

    narrator.detail("npm ci in " + str(WEB))
    narrator.detail("A few minutes on a first run; nothing on later ones.")
    code, tail = run(("npm", "ci", "--no-audit", "--no-fund"), narrator, cwd=WEB)
    if code != 0:

        return Outcome(
            "browser application", BLOCKED, f"npm exited {code}",
            tuple(
                ["The last lines it printed:"]
                + [f"    {line}" for line in tail]
                + [
                    "",
                    "`npm ci` installs exactly what web/package-lock.json"
                    " records and",
                    "refuses when that file disagrees with web/package.json."
                    " If it does,",
                    "the lockfile in this repository needs regenerating and"
                    " that is not",
                    "something to fix on your machine.",
                    "",
                    f"To carry on anyway, in {WEB}:",
                    "    npm install",
                    "",
                    "That works, and it rewrites web/package-lock.json, which"
                    " is tracked --",
                    "so `git pull` will later refuse to update this checkout."
                    " Undo it with:",
                    "    git checkout -- web/package-lock.json",
                ]
            ),
        )
    return Outcome("browser application", DONE, "dependencies installed")

def step_starter_studio(narrator: Narrator) -> Outcome:
    """"""
    return Outcome(
        "starter studio", WAITING,
        "nothing to seed yet -- this checkout ships no starter studio",
        (
            "A world, a recipe bank and a small cast arrive with server/ and",
            "worlds/. This step installs them the moment they exist and needs no",
            "change here to do it. Until then a first screen has nothing to open",
            "on, and that is a fact about the checkout rather than about this",
            "machine.",
        ),
    )

def run_setup(*, out: TextIO, run: Runner = stream) -> list[Outcome]:
    narrator = Narrator(out)
    print("\n  Castmaker -- setup", file=out)

    total = 7
    outcomes: list[Outcome] = []

    def record(number: int, headline: str, step: Callable[[], Outcome]) -> Outcome:
        """"""
        narrator.step(number, total, headline)
        outcome = step()

        narrator.verdict(outcome.status, outcome.detail)
        outcomes.append(outcome)
        return outcome

    interpreter = record(1, "Python", lambda: step_interpreter(narrator))
    if interpreter.status == BLOCKED:

        narrator.detail("stopping here -- every step below runs on this interpreter")
        return outcomes

    record(2, "Settings", lambda: step_settings(narrator))
    record(3, "Python dependencies", lambda: step_dependencies(narrator, run))

    settings = environment.load()

    record(4, "Runtime directory", lambda: step_runtime_directory(narrator, settings))
    record(5, "Library database", lambda: step_database(narrator, settings))
    record(6, "Browser application", lambda: step_browser_application(narrator, run))
    record(7, "Starter studio", lambda: step_starter_studio(narrator))

    return outcomes

def handover(outcomes: list[Outcome], uncollected: Sequence[str] = ()) -> list[str]:
    """"""
    blocked = [outcome for outcome in outcomes if outcome.status == BLOCKED]
    waiting = [outcome for outcome in outcomes if outcome.status == WAITING]

    lines: list[str] = []
    if blocked:
        lines += ["", f"  {len(blocked)} step(s) need you. In order:", ""]
        for number, outcome in enumerate(blocked, 1):
            lines.append(f"  {number}. {outcome.name}: {outcome.detail}")
            lines += [f"     {line}" for line in outcome.remedy]
            lines.append("")
        lines += [
            "  Everything else is done and will not be redone. Fix what you can",
            "  and run setup again -- it is safe to repeat.",
        ]

    if not blocked:

        lines += [
            "",
            "  Start it with:",
            "      npm start",
        ]

    lines.append("")
    return lines

def report(outcomes: list[Outcome], uncollected: Sequence[str] = ()) -> str:
    counted = {status: 0 for status in (DONE, ALREADY, BLOCKED, WAITING)}
    for outcome in outcomes:
        counted[outcome.status] = counted.get(outcome.status, 0) + 1

    if counted[BLOCKED]:
        headline = f"SETUP STOPPED -- {counted[BLOCKED]} step(s) need you."
    elif counted[WAITING]:

        headline = f"SETUP INCOMPLETE -- {counted[WAITING]} step(s) are waiting on the checkout (see above)."
    else:
        headline = "SETUP OK"

    lines = [
        "",
        f"  {headline}",
        f"  {counted[DONE]} installed, {counted[ALREADY]} already in place, "
        f"{counted[BLOCKED]} need you.",
    ]
    lines += handover(outcomes, uncollected)
    return "\n".join(lines)

def finished(outcomes: list[Outcome]) -> bool:
    """"""
    return not any(o.status in (BLOCKED, WAITING) for o in outcomes)

def main() -> int:
    outcomes = run_setup(out=sys.stdout)
    print(report(outcomes, environment.missing(environment.load())))
    return 0 if finished(outcomes) else 1

if __name__ == "__main__":
    sys.exit(main())
