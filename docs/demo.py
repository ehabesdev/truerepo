"""Draw the animations of the README: what TrueRepo really prints, for made-up repositories.

Needs Pillow and a monospace font, for example Cascadia Mono:

    python docs/demo.py CascadiaMono.ttf
"""

import contextlib
import io
import os
import re
import sys
import tempfile
import textwrap
from pathlib import Path
from unittest import mock

from PIL import Image, ImageColor, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from tests.test_scan import World, content  # noqa: E402
from truerepo import cli, gitdata, github  # noqa: E402

SCALE = 2  # drawn larger than shown, so that it stays sharp on every screen
COLUMNS = 92
WIDTH, MARGIN, BAR, CAPTION = 840, 26, 30, 62
FONT, LINE = 14, 22
BACK, WINDOW, BORDER = "#0d1117", "#161b22", "#30363d"
TEXT, HEAD, DIM, GREEN, BLUE = "#e6edf3", "#ffffff", "#8b949e", "#3fb950", "#79c0ff"
ACCENT, MARK = "#f0b72f", "#3a2f14"
DOTS = ("#ff5f57", "#febc2e", "#28c840")
RULE = ("", BORDER)

# Captions for each file. "points" are lines of the output, which are marked one after the other.
FILMS = {
    "check.gif": {
        "start": "Name the project you want to check",
        "wait": "TrueRepo compares files, history and README",
        "points": {
            "3 source files": "Same name, but 3 source files instead of 480",
            "0 identical files": "It shares no files and no history",
            "links its own download": "But it offers its own download",
        },
        "end": "You get the facts. You decide.",
    },
    "check.tr.gif": {
        "start": "Kontrol edeceğiniz projenin adını yazın",
        "wait": "TrueRepo dosyaları, geçmişi ve README'yi karşılaştırır",
        "points": {
            "3 source files": "Aynı adlı bir depo: 480 yerine 3 kaynak dosya",
            "0 identical files": "Ortak dosyası da ortak geçmişi de yok",
            "links its own download": "Ama kendi indirme bağlantısını sunuyor",
        },
        "end": "Kanıtlar önünüzde, karar sizin.",
    },
    "copy.gif": {
        "start": "Found a project? Check it before you run it",
        "wait": "TrueRepo looks for projects that resemble it",
        "points": {
            "links its own download": "This project offers its own download",
            "Older and with more stars": "But another one is older and has more stars",
            "470 identical files": "470 files are exactly the same",
            "commit dates": "By date, the other project had the files first",
        },
        "end": "The one you found may be the copy.",
    },
    "copy.tr.gif": {
        "start": "Bulduğunuz projeyi çalıştırmadan önce kontrol edin",
        "wait": "TrueRepo ona benzeyen projeleri arar",
        "points": {
            "links its own download": "Bu proje kendi indirme bağlantısını sunuyor",
            "Older and with more stars": "Ama daha eski ve daha çok yıldızlı bir proje var",
            "470 identical files": "470 dosya bire bir aynı",
            "commit dates": "Tarihlere göre dosyalar önce öteki projedeydi",
        },
        "end": "Bulduğunuz proje bir kopya olabilir.",
    },
    "scan.gif": {
        "start": "Check many new projects at once",
        "wait": "Stop at any time and continue later",
        "table": "The report sorts everything it found",
        "points": {
            "Same name and its own": "Three almost empty lookalikes offer their own download",
            "Similar to:": "Each one resembles a different project",
            "• contact": "But all three link to the same contact",
        },
        "end": "Review every entry before you share it.",
    },
    "scan.tr.gif": {
        "start": "Birçok yeni projeyi tek komutla kontrol edin",
        "wait": "İstediğiniz zaman durdurup sonra sürdürebilirsiniz",
        "table": "Rapor, bulunan her şeyi türüne göre ayırır",
        "points": {
            "Same name and its own": "Neredeyse boş üç depo kendi indirme bağlantısını sunuyor",
            "Similar to:": "Her biri başka bir projeye benziyor",
            "• contact": "Ama üçü de aynı iletişim adresini veriyor",
        },
        "end": "Paylaşmadan önce her sonucu kendiniz inceleyin.",
    },
}

# Names, dates and numbers are invented and must not fit any real repository. On GitHub, only the
# accounts that a company manages have an underscore in their name, and those cannot own a public
# repository. Telegram names have no hyphen. So nobody can take these.
CREATED, LATER = "2025-05-06T09:00:00Z", "2025-05-21T10:00:00Z"
ABOUT = """# Tool

A kitchen timer that plays quiet songs on old tablets.

Pick a song, set the minutes and put the tablet next to the stove. The music gets louder very
slowly, so the rest of the family can sleep. The timer needs no account and no network. It
remembers your last ten dishes and how long each of them took. Old tablets can keep running it
for years, because it uses very little memory.

    git clone https://github.com/original_owner/tool"""
# Four projects, and how many repositories resemble them: plain copies, copies with a new download,
# those that also name the project, others with the same topic, and others with the same name only.
PROJECTS = {
    "maple_team/atlas": ("Offline maps for long walks in the mountains", (5, 1, 1, 3, 3)),
    "north_lab/ember": ("Keeps the fire in a wood stove burning until the morning", (2, 0, 0, 1, 5)),
    "stone_works/quill": ("Turns handwriting on paper into plain text files", (3, 1, 0, 2, 4)),
    "river_code/nimbus": ("Shows rain clouds above your street for the next hour", (1, 0, 0, 0, 3)),
}
FIRST = next(iter(content(1)))  # a source file
COMMENT = {FIRST: "# Plays the next quiet song before the last one has faded out"}  # to search for


def download(full_name):
    return f"\n\n[Download](https://github.com/{full_name}/releases)"


def small_lookalike():
    """A project, an almost empty repository of the same name and eleven other namesakes."""
    world = World()
    world.add("original_owner/tool", content(480) | COMMENT | {"README.md": ABOUT}, CREATED, 12000)
    readme = {"README.md": ABOUT.split("\n\nPick")[0] + download("other_owner/tool")}
    world.add("other_owner/tool", content(3, "own", "app") | readme, LATER, 40, tags=1)
    return with_namesakes(world, "tool")


def with_namesakes(world, name):
    for number in range(11):
        full_name = f"namesake_{number}/{name}"
        world.add(full_name, content(20, full_name, f"lib{number}") | {"README.md": "Reads files."})
        world.repos[full_name][0]["description"] = "Reads files"
    return world


def copy_with_download():
    """A copy with another name, some changed files and a download link, and the real project."""
    world, original, copy = World(), "original_owner/kitchen-timer", "other_owner/quiet-timer"
    about = ABOUT.replace("# Tool", "# Kitchen Timer").replace("original_owner/tool", original)
    world.add(original, content(480) | COMMENT | {"README.md": about}, CREATED, 12000)
    readme = about.replace("# Kitchen", "# Quiet").replace(original, copy) + download(copy)
    changed = {path: text + " changed" for path, text in list(content(478).items())[470:]}
    files = content(478) | COMMENT | changed | content(5, "own", "app") | {"README.md": readme}
    world.add(copy, files, LATER, 40, tags=1)
    world.with_phrase = [original]
    return with_namesakes(world, "quiet-timer")


def many_projects():
    """Three of the four projects have an almost empty lookalike with one and the same contact."""
    world = World()
    world.targets = list(PROJECTS)

    def add(full_name, files, about, stars=1, created=LATER, new=""):
        readme = {"README.md": f"# {full_name.split('/')[1].title()}\n\n{about}.{new}"}
        world.add(full_name, files | readme, created, stars, tags=1)
        world.repos[full_name][0]["description"] = about

    for number, (project, (about, counts)) in enumerate(PROJECTS.items()):
        name, code = project.split("/")[1], content(300, project) | {FIRST: f"# {about}"}
        add(project, code, about, 9000 - 1000 * number, CREATED)
        repositories = (f"other_{n}/{name}" for n in range(99))
        for kind, count in enumerate(counts):
            for full_name in (next(repositories) for _ in range(count)):
                own = code if kind < 3 else content(20, full_name, "lib")
                new = download(full_name) if kind in (1, 2) else ""
                new += f"\n\nBased on https://github.com/{project}" if kind == 2 else ""
                add(full_name, own, about if kind < 4 else "Reads files", new=new)
        if number < 3:
            full_name = f"other_{('first', 'second', 'third')[number]}/{name}"
            new = download(full_name) + "\n\n[Contact](https://t.me/same-contact)"
            add(full_name, content(3, full_name, "app"), about, 200, new=new)
    return world


class Screen(io.StringIO):
    """Keeps what a program prints on a terminal."""

    def isatty(self):
        return True


def run(world, command):
    """Run a command in the made-up world and return the lines it prints."""
    screen = Screen()
    with (
        mock.patch.multiple(github, **world.github(), get_repo=lambda name: world.repos[name][0]),
        mock.patch.object(gitdata, "snapshot", world.snapshot),
        mock.patch.object(cli, "time", mock.Mock(strftime=lambda form: "2025-06-02")),
        mock.patch.dict(os.environ, {"COLUMNS": str(COLUMNS + 1)}),
        contextlib.redirect_stdout(screen),
        contextlib.redirect_stderr(screen),
    ):
        cli.main(command.split()[1:])
    return screen.getvalue().rstrip().splitlines()


def rendered(report):
    """The rows of a Markdown file, the way a viewer shows them.

    A row is a list of (text, colour). One that starts with RULE has a line above it.
    """
    rows = []
    for line in report.splitlines():
        head, table = re.match("#+ ", line), re.fullmatch(r"\| (.*) \| (.*) \|", line)
        if line.startswith("|--"):
            continue
        if table:
            first, *more = textwrap.wrap(table[1], COLUMNS - 14)
            wrapped = [f"{first:{COLUMNS - 11}}{table[2]:>14}", *more]
        else:
            text = re.sub("^- ", "• ", line[head.end() :] if head else line)
            wrapped = textwrap.wrap(text, COLUMNS, subsequent_indent="  " * text.startswith("•"))
        code = False
        for row in wrapped or [""]:
            parts = [RULE] if table and row is wrapped[0] else []
            for number, part in enumerate(row.split("`")):
                code ^= number > 0
                parts.append((part, HEAD if head else BLUE if code else TEXT))
            rows.append(parts)
    return rows


def palette():
    """Each colour with the steps between it and its background: smooth letters, few colours."""

    def rgb(colour):
        return ImageColor.getrgb(colour)

    pairs = [(c, WINDOW) for c in (TEXT, HEAD, DIM, GREEN, BLUE, BORDER, *DOTS)]
    pairs += [(TEXT, MARK), (BLUE, MARK), (ACCENT, MARK), (DIM, WINDOW)]
    pairs += [(TEXT, BACK), (ACCENT, BACK), (BORDER, BACK)]
    steps = [
        tuple(round(b + (f - b) * step / 15) for f, b in zip(rgb(front), rgb(back)))
        for front, back in pairs
        for step in range(16)
    ]
    colours = list(dict.fromkeys(steps))
    assert len(colours) <= 256, "too many colours for a GIF"
    image = Image.new("P", (1, 1))
    image.putpalette([value for colour in colours for value in colour])
    return image


class Painter:
    def __init__(self, font, rows):
        self.font, self.rows = ImageFont.truetype(font, FONT * SCALE), rows
        self.bold, self.large = self.font.font_variant(), self.font.font_variant(size=23 * SCALE)
        with contextlib.suppress(OSError):  # not a variable font
            self.font.set_variation_by_name("Regular")
            self.bold.set_variation_by_name("SemiBold")
            self.large.set_variation_by_name("SemiBold")
        self.height = BAR + rows * LINE + 2 * MARGIN + CAPTION

    def frame(self, rows, caption, marked=(), title="", cursor=False):
        """Draw a window with rows of (text, colour), some of them marked, and a caption below."""
        s, image = SCALE, Image.new("RGB", (WIDTH * SCALE, self.height * SCALE), BACK)
        draw, bottom = ImageDraw.Draw(image), self.height - CAPTION
        box = (8 * s, 8 * s, (WIDTH - 8) * s, bottom * s)
        draw.rounded_rectangle(box, 10 * s, WINDOW, BORDER, s)
        for number, colour in enumerate(DOTS):
            x, y = (30 + 20 * number) * s, 27 * s
            draw.ellipse((x - 6 * s, y - 6 * s, x + 6 * s, y + 6 * s), colour)
        draw.text((WIDTH * s / 2, 27 * s), title, DIM, self.font, "mm")
        for number, row in enumerate(rows[: self.rows]):
            x, y = MARGIN * s, (BAR + MARGIN - 6 + number * LINE) * s
            if number in marked:
                left = x + 22 * s if row[0][0].startswith("    ") else x - 10 * s
                draw.rectangle((left, y - 2 * s, (WIDTH - MARGIN) * s, y + 20 * s), MARK)
                draw.rectangle((left, y - 2 * s, left + 3 * s, y + 20 * s), ACCENT)
            elif row[0] == RULE:
                draw.rectangle((x, y - 2 * s, (WIDTH - MARGIN) * s, y - s), BORDER)
            for text, colour in row:
                font = self.bold if colour == HEAD else self.font
                draw.text((x, y), text, colour, font)
                x += font.getlength(text)
            if cursor and number == 0:
                draw.rectangle((x, y + s, x + 8 * s, y + 18 * s), TEXT)
        middle = (WIDTH * s / 2, (bottom + CAPTION / 2) * s)
        draw.text(middle, caption, ACCENT if marked else TEXT, self.large, "mm")
        return image


def prompt(typed):
    return [[("$ ", GREEN), (typed, TEXT)]]


def typing(painter, command, caption):
    yield painter.frame(prompt(""), caption, cursor=True), 600
    for end in range(2, len(command) + 2, 2):
        yield painter.frame(prompt(command[:end]), caption, cursor=True), 50
    yield painter.frame(prompt(command), caption), 300


def points(rows, wanted):
    """Yield the numbers of the rows that belong to each wanted line, and its caption."""
    lines = ["".join(text for text, _ in row) for row in rows]
    for pattern, caption in wanted.items():
        first = next(n for n, line in enumerate(lines) if re.match(pattern, line.strip()))
        last, indent = first + 1, len(lines[first]) - len(lines[first].lstrip())
        while lines[last].startswith(" " * (indent + 1)):  # the rest of a long line
            last += 1
        yield range(first, last), caption


def film_check(font, world, project, say):
    """Yield (picture, milliseconds) for a check of one project."""
    command = f"truerepo check {project}"
    lines = run(world, command)
    # What comes before the result tells what the program is waiting for.
    waits = next(n for n, line in enumerate(lines) if line.startswith("Checked project: "))
    rows = prompt(command) + [[(line, DIM if n < waits else TEXT)] for n, line in enumerate(lines)]
    painter = Painter(font, len(rows))
    # The end comes first too, because a paused GIF shows its first picture.
    yield painter.frame(rows, say["end"]), 100
    yield from typing(painter, command, say["start"])
    for end in range(2, waits + 2):
        yield painter.frame(rows[:end], say["wait"]), 1000 if end == waits + 1 else 700
    for end in range(waits + 2, len(rows) + 1):
        yield painter.frame(rows[:end], say["wait"]), 60
    yield painter.frame(rows, say["wait"]), 500
    for marked, caption in points(rows, say["points"]):
        yield painter.frame(rows, caption, marked), 2500
    yield painter.frame(rows, say["end"]), 3600


def film_scan(font, world, say):
    """Yield (picture, milliseconds) for a scan and its report."""
    command, before = "truerepo scan --since 2025-05-01 --limit 4", os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        try:
            lines = [line.replace("\\", "/") for line in run(world, command)]
            report = rendered(Path("data/report.md").read_text("utf-8"))
        finally:
            os.chdir(before)
    rows = prompt(command) + [[(line, TEXT)] for line in lines]
    starts = ["".join(text for text, _ in row) for row in report]
    table = next(n for n, line in enumerate(starts) if line.startswith("Finding"))
    group = next(n for n, line in enumerate(starts) if line.startswith("Shared contacts"))
    painter, title = Painter(font, 15), "data/report.md"
    first, *others = points(report, say["points"])
    yield painter.frame(report[group:], say["end"], title=title), 100
    yield from typing(painter, command, say["start"])
    for number in range(2, len(rows) + 1):
        yield painter.frame(rows[:number], say["wait"]), 400
    yield painter.frame(rows, say["wait"]), 1000
    yield painter.frame(report[table - 2 :], say["table"], title=title), 2500
    yield painter.frame(report[table - 2 :], first[1], [2 + n - table for n in first[0]], title), 2500
    for row in range(table + 3, group, 5):
        yield painter.frame(report[row:], first[1], title=title), 60
    for marked, caption in others:
        yield painter.frame(report[group:], caption, [n - group for n in marked], title), 2500
    yield painter.frame(report[group:], say["end"], title=title), 3600


def main(font):
    colours = palette()
    films = {
        "check": lambda say: film_check(font, small_lookalike(), "original_owner/tool", say),
        "copy": lambda say: film_check(font, copy_with_download(), "other_owner/quiet-timer", say),
        "scan": lambda say: film_scan(font, many_projects(), say),
    }
    for name, say in FILMS.items():
        pictures, times = zip(*films[name.split(".")[0]](say))
        flat = [p.quantize(palette=colours, dither=Image.Dither.NONE) for p in pictures]
        flat[0].save(HERE / name, save_all=True, append_images=flat[1:], duration=times, loop=0)
        size = (HERE / name).stat().st_size
        print(f"{name}: {len(flat)} pictures, {sum(times) / 1000:.0f} seconds, {size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
