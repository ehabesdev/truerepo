import time
import unittest

from truerepo import text

BODY = " ".join(f"word{i}" for i in range(200))
OTHER = " ".join(f"other{i}" for i in range(200))
SUMMARY = "Kitchen timer that plays quiet songs on old tablets"


class NameTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(text.name_match("paper-boat", "PaperBoat"), "same")
        self.assertEqual(text.name_match("paperboat", "paperboat-app"), "contains")
        self.assertIsNone(text.name_match("bob", "bobcat"))
        self.assertIsNone(text.name_match("项目", "工具"))


class OverlapTest(unittest.TestCase):
    def test_copy_and_unrelated(self):
        self.assertEqual(text.text_overlap(BODY, BODY), 1)
        self.assertEqual(text.text_overlap(BODY, OTHER), 0)
        self.assertIsNone(text.text_overlap("hello world", BODY))

    def test_cjk(self):
        body = "".join(chr(0x4E00 + i) for i in range(100))
        self.assertEqual(text.text_overlap(body, body), 1)

    def test_invisible_characters_do_not_hide_a_copy(self):
        self.assertEqual(text.text_overlap(BODY, BODY.replace("word", "wo\u200brd")), 1)

    def test_topic(self):
        self.assertEqual(text.topic_overlap(SUMMARY, "tool", SUMMARY), 1)
        self.assertEqual(text.topic_overlap("Hammer: " + SUMMARY, "hammer", "Hammer time"), 0)
        self.assertEqual(text.topic_overlap(SUMMARY, "tool", OTHER), 0)
        self.assertIsNone(text.topic_overlap("A tool", "tool", SUMMARY))

    def test_topic_in_a_language_without_spaces(self):
        summary = "安静的厨房定时器在平板电脑上播放音乐"
        self.assertEqual(text.topic_overlap(summary, "tool", summary), 1)
        self.assertLess(text.topic_overlap(summary, "tool", "一个完全不同的天气应用程序"), 0.1)


class VisibleTest(unittest.TestCase):
    def test_what_a_reader_cannot_see_is_removed(self):
        for hidden in ("<!-- x -->", "<!--x\n-->", "\n<!-- x", "\n[//]: # (x)", "[](x)"):
            with self.subTest(hidden):
                self.assertEqual(text.visible("shown" + hidden).split(), ["shown"])
        self.assertEqual(text.visible("<!-->shown<!-- x -->").split(), ["shown"])

    def test_comment_marks_in_code_hide_nothing(self):
        for page in (
            "```html\n<!--\n```\nshown", "Use `<!--` here.\nshown", "~~~\n<!--\n~~~\nshown",
            "````\n```\n<!--\n```\n````\nshown", "> ```\n> <!--\n> ```\nshown", "a <!-- b\nshown",
            "<!--\n```\n-->\nshown",
        ):  # fmt: skip
            with self.subTest(page):
                self.assertIn("shown", text.visible(page))
        for page in ("```\nx\n```\n<!-- hidden -->", "```npm i```\n<!-- hidden -->", "<!--\n```\nhidden\n-->"):
            with self.subTest(page):
                self.assertNotIn("hidden", text.visible(page))

    def test_less_than_signs_do_not_hide_text(self):
        self.assertEqual(text.text_overlap(BODY, "a < b, <150ms " + BODY + " > c"), 1)

    def test_unusual_letters_are_read_like_ordinary_ones(self):
        self.assertEqual(text.visible("ｔｏｏｌ：ｖ１"), "tool:v1")

    def test_very_long_number_entity(self):
        text.visible("&#" + "9" * 5000 + ";")


class LinkTest(unittest.TestCase):
    def links(self, candidate, *known):
        found = text.new_links(list(known), candidate, "a/tool", "b/tool")
        return {kind: urls for kind, urls in found.items() if urls}

    def test_relative_release_link_is_a_download(self):
        for link in ("[tool.7z](../../releases)", '<a href="../../releases">x</a>', "[x]: ../../releases"):
            self.assertEqual(self.links(link), {"own": ["https://github.com/b/tool/releases"]})

    def test_link_from_the_top_of_the_repository(self):
        self.assertEqual(
            self.links("[x](/dist/tool.exe)"),
            {"own": ["https://github.com/b/tool/blob/HEAD/dist/tool.exe"]},
        )

    def test_link_written_in_unusual_ways(self):
        for link in (
            "[x](<https://github.com/b/tool/releases/download/v1/a b.exe>)",
            "[x](https://github.com/b/tool/releases/download/v1/a_(64).exe)",
            "<a href=https://github.com/b/tool/releases/download/v1/a.exe>x</a>",
            "https&#58;//github.com/b/tool/releases/download/v1/a.exe",
            "https://b-tool.example/setup%2Eexe",
            "https://raw.githubusercontent.com/b/tool/releases/setup.exe",
            "https://github.com/b/tool/raw/main/setup.exe",
        ):
            with self.subTest(link):
                self.assertEqual(list(self.links(link)), ["own"])

    def test_capital_letters_make_no_difference(self):
        found = text.new_links([""], "https://GitHub.com/b/TOOL/releases/latest", "A/Tool", "B/Tool")
        self.assertEqual(len(found["own"]), 1)
        self.assertEqual(self.links("https://CDN.example/a.exe", "https://cdn.example/a.exe"), {})
        self.assertTrue(text.links_to("https://GitHub.com/A/Tool", "a/tool"))

    def test_only_the_release_page_and_raw_files_have_these_names(self):
        self.assertEqual(self.links("https://raw.githubusercontent.com/b/tool/releases/notes.md"), {})

    def test_inherited_links_are_not_new(self):
        for link in ("[x](../../releases)", "https://github.com/a/tool/releases"):
            self.assertEqual(self.links(link, link), {})
            self.assertEqual(self.links(link, "a newer README", link), {})

    def test_link_kinds(self):
        found = self.links(
            "https://raw.githubusercontent.com/b/tool/main/install.ps1 "
            "https://github.com/c/dep/releases/download/v1/x.zip "
            "https://github.com/c/tool-files/releases/latest "
            "https://raw.githubusercontent.com/c/tool-files/main/setup.exe "
            "https://tailscale.com/install.sh https://b-tool.example/install.sh "
            "https://drive.google.com/file/d/1/view "
            "https://t.me/someone https://mega.nz/file/x https://www.mediafire.com/file/x "
            "https://b-tool.example/setup.exe?v=1 https://b-tool.example/docs "
            "https://data.example/set.zip "
            "https://www.python.org/ftp/python.exe https://go.dev/dl/go.tar.gz "
            "https://github.com/b/tool/archive/refs/heads/main.zip "
            "https://github.com/user-attachments/files/1/setup.zip "
        )
        self.assertEqual(
            found,
            {
                "script": [
                    "https://b-tool.example/install.sh",
                    "https://raw.githubusercontent.com/b/tool/main/install.ps1",
                ],
                "other_account": [
                    "https://github.com/c/tool-files/releases/latest",
                    "https://raw.githubusercontent.com/c/tool-files/main/setup.exe",
                ],
                "elsewhere": [
                    "https://data.example/set.zip",
                    "https://drive.google.com/file/d/1/view",
                    "https://github.com/c/dep/releases/download/v1/x.zip",
                    "https://github.com/user-attachments/files/1/setup.zip",
                    "https://tailscale.com/install.sh",
                ],
                "contact": ["https://t.me/someone"],
                "file_host": ["https://mega.nz/file/x", "https://www.mediafire.com/file/x"],
                "own": ["https://b-tool.example/setup.exe?v=1"],
            },
        )

    def test_not_a_download_of_this_project(self):
        self.assertEqual(self.links("[tests](scripts/run_tests.sh)"), {})
        self.assertEqual(self.links("https://github.com/b/game/releases/latest"), {})
        other = "https://github.com/b/game/releases/download/v1/tool.exe"
        self.assertEqual(self.links(other), {"own": [other]})

    def test_a_site_the_original_uses_belongs_to_the_original(self):
        self.assertEqual(
            list(self.links("https://tool.example/new.exe", "See https://tool.example")), ["elsewhere"]
        )

    def test_files_of_the_original_are_left_out(self):
        for link in ("https://github.com/a/tool/releases/download/v0/x.exe", "https://a.github.io/i.sh"):
            self.assertEqual(self.links(link), {})

    def test_release_pages(self):
        for url, expected in {
            "https://github.com/b/tool/releases": True,
            "http://www.github.com/b/tool/releases/latest": True,
            "https://github.com/b/releases-tool/x.exe": False,
            "https://dl.b-tool.example/releases/latest/setup.exe": False,
        }.items():
            self.assertEqual(text.is_release_page(url), expected, url)

    def test_broken_url_does_not_crash(self):
        self.links("[x](http://[broken/setup.exe) https://[::1/x.zip")


class CreditTest(unittest.TestCase):
    def test_links_to(self):
        for value in (
            "https://github.com/a/tool/issues",
            "git clone https://github.com/a/tool.git",
            "git@github.com:a/tool.git",
            "https://raw.githubusercontent.com/a/tool/main/x.sh",
            "https://a.github.io/tool/",
            "based on a/tool.",
            "基于a/tool项目",
            "_Forked from https://github.com/a/tool_",
            "Upstream:a/tool",
        ):
            self.assertTrue(text.links_to(value, "a/tool"), value)
        for value in (
            "https://github.com/a/tool-two", "https://github.com/ba/tool", "a tool", "x/a/tool",
            "https://notgithub.com/a/tool", "https://evil-a.github.io/tool", "a/tool_extra",
        ):
            self.assertFalse(text.links_to(value, "a/tool"), value)

    def test_only_new_lines_count(self):
        original = "Clone https://github.com/a/tool now"
        for expected, readme in {
            "copied": original,
            "added": "A fork of https://github.com/a/tool",
            "account": "Made by https://github.com/a",
            None: "Mine",
        }.items():
            self.assertEqual(text.readme_credit([original], readme, "a/tool"), expected)

    def test_any_wording_and_place_counts(self):
        for readme in (
            "## Credits\n\n- [tool](https://github.com/a/tool) by Jane",
            "Adapted from [tool][1]\n\n[1]: https://github.com/a/tool",
            "Chinese translation of https://github.com/a/tool",
        ):
            self.assertEqual(text.readme_credit(["Tool"], readme, "a/tool"), "added", readme)

    def test_a_copied_line_with_another_address_is_still_copied(self):
        known = "[Download](https://github.com/a/tool/releases)"
        changed = "[Download](https://github.com/a/tool/releases?x=1)"
        self.assertEqual(text.readme_credit([known], changed, "a/tool"), "copied")

    def test_an_old_wording_that_now_names_the_original_is_new(self):
        known, changed = "Forked from https://github.com/x/base", "Forked from https://github.com/a/tool"
        self.assertEqual(text.readme_credit([known], changed, "a/tool"), "added")

    def test_embedded_pictures_are_no_credit(self):
        for picture in (
            "![logo](https://github.com/a/tool/raw/main/logo.png)",
            '<img src="https://raw.githubusercontent.com/a/tool/main/logo.png" width="90">',
            "https://github.com/a.png",
        ):
            self.assertIsNone(text.readme_credit([""], picture, "a/tool"), picture)
        badge = "[![original](https://img.example/x.svg)](https://github.com/a/tool)"
        self.assertEqual(text.readme_credit([""], badge, "a/tool"), "added")

    def test_hidden_credit_does_not_count(self):
        for hidden in (
            "<!-- fork of https://github.com/a/tool -->",
            "[unused]: https://github.com/a/tool",
            "[](https://github.com/a/tool)",
        ):
            self.assertIsNone(text.readme_credit([""], hidden, "a/tool"), hidden)


class LicenceTest(unittest.TestCase):
    def test_copyright_holders(self):
        for line, expected in {
            "Copyright (c) 2026 Jane Doe": {"jane doe"},
            "Copyright © 2024-present Jane Doe <jane@example.com>": {"jane doe"},
            "Copyright 2025, 2026 [Jane Doe](https://example.com). All rights reserved.": {"jane doe"},
            "Copyright Jane Doe": {"jane doe"},
            "Copyright (c) 2026 51doe": {"51doe"},
            "(c) 2026 Jane Doe": {"jane doe"},
            "© 2026 Jane Doe": {"jane doe"},
            "> Copyright © 2026 Jane Doe": {"jane doe"},
            "(a) You must give any other recipients a copy": set(),
            "Copyright (C) <year>  <name of author>": set(),
            "Copyright [yyyy] [name of copyright owner]": set(),
            "The above copyright notice shall be": set(),
            "Copyright (C) 2007 Free Software Foundation, Inc. <https://fsf.org/>": set(),
            "copyright on the Program, and are irrevocable provided the stated": set(),
            "COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM": set(),
            "Copyright (c) 2026 The Project Authors": set(),
            "Copyright (c) 2026 Your Name": set(),
            "Copyright (c) 2026 username": set(),
            "Copyright (c) 2026 The Example Company": {"the example company"},
            "Copyright (c) 2026 Tool Contributors": {"tool contributors"},
        }.items():
            with self.subTest(line):
                self.assertEqual(text.copyright_holders("MIT License\n\n" + line), expected)

    def test_names_original(self):
        def named(licence, holders):
            return text.names_original([licence], "a/tool", holders)

        self.assertTrue(named("(c) Jane Doe", {"jane doe"}))
        self.assertTrue(named("See https://github.com/a/tool", set()))
        self.assertFalse(named("WARRANTIES OF MERCHANTABILITY", {"ant"}))
        self.assertFalse(named("(c) Bob", {"jane doe"}))
        # Another project called Tool has contributors as well.
        self.assertFalse(named("(c) The Tool Contributors", {"tool contributors"}))
        self.assertTrue(named("(c) The Hammer Contributors", {"hammer contributors"}))
        # But a licence that is the original's, word for word, was taken from there.
        licence = "(c) The Tool Contributors"
        for own, expected in ((licence, True), (licence + " 2025", False)):
            found = text.names_original([licence], "a/tool", {"tool contributors"}, [own])
            self.assertEqual(found, expected)
        self.assertFalse(text.names_original([licence], "a/tool", set(), [licence]))


class HostileInputTest(unittest.TestCase):
    def test_no_input_is_slow(self):
        size = 512 * 1024
        for unit in (
            "<!--", "a<!--", "<", "<a", "<img ", "[", "![", "[](", "](", "](a(", "![a](", "&#9",
            "\u0300\u0316", "https://a(", 'href="', "`", "```\n", "~~~\n~~", "`a",
        ):  # fmt: skip
            body = (unit * size)[:size]
            start = time.perf_counter()
            text.new_links([""], body, "a/tool", "b/tool")
            text.readme_credit([""], body, "a/tool")
            text.text_overlap(body, BODY)
            text.copyright_holders(body[:65536])
            with self.subTest(unit):
                self.assertLess(time.perf_counter() - start, 10)


if __name__ == "__main__":
    unittest.main()
