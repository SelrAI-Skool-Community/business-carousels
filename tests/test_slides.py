"""Offline tests for skills/business-carousels/scripts/slides.py.
Run: python3 -m unittest discover -s tests   (Windows: py -m unittest discover -s tests)"""
import contextlib
import html.parser
import importlib.util
import io
import json
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "business-carousels" / "scripts" / "slides.py"
spec = importlib.util.spec_from_file_location("slides", SCRIPT)
slides = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slides)


def png(path, w, h):
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = zlib.compress((b"\x00" + b"\x80\x80\x80" * w) * h)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


def jpeg(path, w, h):
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    scan = b"\xff\xda" + struct.pack(">HBBBBBB", 8, 1, 1, 0, 0, 63, 0) + b"\x12\x34" * 8
    Path(path).write_bytes(b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9 + sof + scan + b"\xff\xd9")


def webp(path, w, h):
    body = b"VP8X" + struct.pack("<I", 10) + b"\x00\x00\x00\x00" + (w - 1).to_bytes(3, "little") + (h - 1).to_bytes(3, "little")
    Path(path).write_bytes(b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP" + body)


def snapshot(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(Path(root).rglob("*"))}


def font_families(page):
    """The font-family values from every style attribute, with HTML and CSS escapes undone."""
    found = []

    class P(html.parser.HTMLParser):
        def handle_starttag(self, tag, attrs):
            for k, v in attrs:
                if k == "style" and "font-family:" in v:
                    found.append(v)

    P().feed(page)
    out = []
    for style in found:
        m = re.search(r'font-family:("(?:[^"\\]|\\.)*")', style)
        if m:
            out.append(re.sub(r"\\([0-9a-f]{1,6}) ?", lambda h: chr(int(h.group(1), 16)), m.group(1)[1:-1]))
    return out


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = slides.main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue() + err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)


class Sizes(Base):
    def test_png_jpeg_and_webp_sizes_come_from_the_header(self):
        png(self.root / "a.png", 1080, 1350)
        jpeg(self.root / "b.jpg", 1024, 1536)
        webp(self.root / "c.webp", 1080, 1080)
        self.assertEqual(slides.image_size(self.root / "a.png"), (1080, 1350))
        self.assertEqual(slides.image_size(self.root / "b.jpg"), (1024, 1536))
        self.assertEqual(slides.image_size(self.root / "c.webp"), (1080, 1080))
        (self.root / "d.png").write_text("not an image")
        self.assertIsNone(slides.image_size(self.root / "d.png"))

    def test_a_generated_2_by_3_image_is_flagged_as_the_wrong_shape(self):
        png(self.root / "1.png", 1080, 1350)
        png(self.root / "2.png", 1024, 1536)
        png(self.root / "3.png", 2160, 2700)
        problems = slides.check_images([self.root / "1.png", self.root / "2.png", self.root / "3.png"], "instagram-portrait")
        self.assertEqual(len(problems), 2)
        self.assertIn("2.png is 1024x1536, a different shape", problems[0])
        self.assertIn("3.png is 2160x2700: the right shape", problems[1])

    def test_a_cut_off_file_is_never_passed_as_a_slide(self):
        for make, name in ((png, "1-a.png"), (jpeg, "1-a.jpg"), (webp, "1-a.webp")):
            make(self.root / name, 1080, 1350)
            whole = (self.root / name).read_bytes()
            self.assertEqual(slides.check_images([self.root / name], "instagram-portrait"), [], name)
            # Every length through the header, then inside the picture data and one byte short.
            for cut in sorted(set(range(min(64, len(whole)))) | {len(whole) // 2, len(whole) - 12, len(whole) - 1}):
                with self.subTest(name=name, cut=cut):
                    (self.root / name).write_bytes(whole[:cut])
                    problems = slides.check_images([self.root / name], "instagram-portrait")
                    self.assertEqual(len(problems), 1, problems)
        png(self.root / "1-a.png", 1080, 1350)
        header_only = (self.root / "1-a.png").read_bytes()[:24]
        (self.root / "1-a.png").write_bytes(header_only)
        self.assertEqual(slides.image_size(self.root / "1-a.png"), (1080, 1350))
        self.assertIn("1-a.png is cut off", slides.check_images([self.root / "1-a.png"], "instagram-portrait")[0])

    def test_slide_limits_per_platform(self):
        files = []
        for i in range(11):
            png(self.root / f"{i}.png", 1080, 1080)
            files.append(self.root / f"{i}.png")
        self.assertEqual(slides.check_images(files, "instagram-square"), [])
        self.assertIn("at most 10 slides", slides.check_images(files, "facebook-square")[0])
        self.assertEqual(slides.check_images([], "instagram-square"), ["No slide images were given."])
        with self.assertRaises(slides.Stop):
            slides.check_images(files, "tiktok")

    def test_numbered_files_sort_as_numbers_and_others_are_ignored(self):
        for name in ["10-end.png", "2-two.png", "1-cover.png", "notes.png", "03-three.jpg", "4-four.txt"]:
            png(self.root / name, 10, 10)
        self.assertEqual([p.name for p in slides.numbered(self.root)], ["1-cover.png", "2-two.png", "03-three.jpg", "10-end.png"])


class Plans(Base):
    def plan(self, **kw):
        p = {"platform": "instagram-portrait", "name": "x", "slides": [{"headline": "Hello"}]}
        p.update(kw)
        return p

    def test_a_good_plan_passes_with_notes_for_typos_and_dashes(self):
        p = slides.check_plan(self.plan(slides=[{"headline": "Fast \u2014 cheap", "suport": "x"}]), self.root)
        self.assertTrue(any("suport" in n for n in p["_notes"]))
        self.assertTrue(any("long dash" in n for n in p["_notes"]))

    def test_plan_errors_are_named_before_anything_renders(self):
        cases = [
            (self.plan(slides=[]), "at least one slide"),
            (self.plan(platform="tiktok"), 'Unknown platform "tiktok"'),
            (self.plan(slides=[{"support": "no headline"}]), 'needs a "headline"'),
            (self.plan(slides=[{"headline": "Hi", "place": "left"}]), "top, center or bottom"),
            (self.plan(slides=[{"headline": "Hi", "image": "missing.jpg"}]), "missing.jpg is not there"),
            (self.plan(slides=[{"headline": "Comment now", "keyword": "GUIDE"}]), 'keyword "GUIDE" is not in'),
            (self.plan(slides=[{"headline": "Our guidelines", "keyword": "GUIDE"}]), 'keyword "GUIDE" is not in'),
            (self.plan(slides=[{"headline": 2026, "support": ["x"]}]), "headline, support must be words in quotes"),
            (self.plan(slides=[{"headline": None}]), 'needs a "headline"'),
            (self.plan(slides=[{"headline": "Roots in pipes", "highlight": "drains"}]), 'highlight "drains" is not in'),
            (self.plan(brand={"accent": "yellow"}), "must be a colour"),
            (self.plan(brand={"font_file": "nope.ttf"}), "nope.ttf is not there"),
            (self.plan(slides=[{"headline": "x"}] * 21), "at most 20 slides"),
        ]
        for plan, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(slides.Stop) as ctx:
                    slides.check_plan(plan, self.root)
                self.assertIn(message, str(ctx.exception))

    def test_a_plan_that_is_not_json_is_a_plain_error(self):
        (self.root / "plan.json").write_text("{not json")
        with self.assertRaises(slides.Stop) as ctx:
            slides.load_plan(self.root / "plan.json")
        self.assertIn("not valid JSON", str(ctx.exception))
        (self.root / "bom.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(self.plan()).encode())
        self.assertEqual(slides.load_plan(self.root / "bom.json")["name"], "x")

    def test_text_is_escaped_and_the_keyword_is_highlighted(self):
        p = slides.check_plan(self.plan(slides=[{"headline": "Tom & Jo <b>", "support": "Comment GUIDE below", "keyword": "GUIDE"}]), self.root)
        page, _ = slides.slide_html(p, 0)
        self.assertIn("Tom &amp; Jo &lt;b&gt;", page)
        self.assertRegex(page, r"<span style=\"background:#F5C518[^>]*>GUIDE</span>")
        self.assertIn("width:1080px; height:1350px", page)

    def test_the_keyword_box_keeps_the_words_as_written(self):
        def boxed(**slide):
            page, _ = slides.slide_html(slides.check_plan(self.plan(slides=[slide]), self.root), 0)
            return re.findall(r"-webkit-box-decoration-break:clone\">([^<]*)</span>", page), page
        self.assertEqual(boxed(headline="Are your drains slow?", support="Comment DRAINS", keyword="DRAINS")[0], ["DRAINS"])
        self.assertEqual(boxed(headline="Are your drains slow?", keyword="DRAINS")[0], ["drains"])
        self.assertEqual(boxed(headline="Our guidelines", support="Comment guide", keyword="GUIDE")[0], ["guide"])
        self.assertEqual(boxed(headline="\u8bc4\u8bba\u6307\u5357\u9886\u53d6", keyword="\u6307\u5357")[0], ["\u6307\u5357"])
        words, page = boxed(headline="Today, pick your STYLE", highlight="Today", keyword="STYLE")
        self.assertEqual(words, ["STYLE"])
        self.assertIn('<span style="color:#F5C518">Today</span>', page)

    def test_a_null_line_is_left_out(self):
        p = slides.check_plan(self.plan(slides=[{"headline": "Hi", "support": None, "label": None, "place": None, "keyword": None}]), self.root)
        self.assertNotIn("None", slides.slide_html(p, 0)[0])

    def test_the_highlight_prints_in_the_brand_colour(self):
        p = slides.check_plan(self.plan(brand={"background": "#0B1F33", "accent": "#F5C518"}, slides=[{"headline": "Your drain keeps blocking. Here's why.", "highlight": "Here's why."}]), self.root)
        page, _ = slides.slide_html(p, 0)
        self.assertIn('<span style="color:#F5C518">Here&#x27;s why.</span>', page)

    def test_font_names_cannot_break_out_of_the_page(self):
        names = ['Bad"Font', "Bad'Font", "Bad\\Font", "</style><script>alert(1)</script>", "Brand Sans"]
        for name in names:
            with self.subTest(name=name):
                p = slides.check_plan(self.plan(brand={"font": name, "body_font": name, "handle": "@shop"},
                                                slides=[{"label": "One", "headline": "Hi", "support": "There"}]), self.root)
                page, _ = slides.slide_html(p, 0)
                self.assertEqual(page.count("<script"), 1, "only the fitting script")
                self.assertEqual(page.count("</style"), 1)
                families = font_families(page)
                self.assertEqual(len(families), 4, "label, headline, support and handle")
                self.assertEqual(set(families), {name})
        for bad in ["Bad\nFont", "Bad\x00Font", "Bad\x7fFont", 12]:
            with self.subTest(bad=bad):
                with self.assertRaises(slides.Stop) as ctx:
                    slides.check_plan(self.plan(brand={"font": bad}), self.root)
                self.assertIn('brand "font" must be the plain name', str(ctx.exception))

    def test_the_handle_is_part_of_the_fitting_check(self):
        p = slides.check_plan(self.plan(brand={"handle": "@shop"}), self.root)
        page, _ = slides.slide_html(p, 0)
        self.assertRegex(page, r'<div id="handle" data-min="0\.933"[^>]*white-space:nowrap')
        self.assertIn("getElementById('handle')", page)

    def test_text_colour_always_reads_on_the_background(self):
        self.assertEqual(slides.readable_text("#F5C518", "#F5F0EB"), "#111111")
        self.assertEqual(slides.readable_text("#F5C518", "#0B1F33"), "#F5C518")
        self.assertEqual(slides.readable_text(None, "#0B1F33"), "#FFFFFF")


class Files(Base):
    def test_finalise_numbers_in_the_given_order_and_never_overwrites(self):
        project = self.root / "proj"
        trials = project / "trials"
        trials.mkdir(parents=True)
        for name in ["b.png", "a.png"]:
            png(trials / name, 1080, 1350)
        slides.finalise([trials / "b.png", trials / "a.png"], project, "Drain Tips", "instagram-portrait", log=lambda *_: None)
        self.assertEqual(sorted(p.name for p in (project / "final").iterdir()), ["01-drain-tips.png", "02-drain-tips.png"])
        self.assertEqual((project / "final" / "01-drain-tips.png").read_bytes(), (trials / "b.png").read_bytes())
        first = (project / "final" / "01-drain-tips.png").read_bytes()
        png(trials / "c.png", 1080, 1350)
        slides.finalise([trials / "c.png"], project, "Drain Tips", "instagram-portrait", log=lambda *_: None)
        moved = list((project / "alternates").glob("replaced-*/01-drain-tips.png"))
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0].read_bytes(), first)
        self.assertEqual(sorted(p.name for p in (project / "final").iterdir()), ["01-drain-tips.png"])

    def test_finalise_twice_changes_nothing_the_second_time(self):
        project = self.root / "proj"
        (project / "trials").mkdir(parents=True)
        png(project / "trials" / "a.png", 1080, 1350)
        png(project / "trials" / "b.png", 1080, 1350)
        files = [project / "trials" / "a.png", project / "trials" / "b.png"]
        slides.finalise(files, project, "x", "instagram-portrait", log=lambda *_: None)
        before = snapshot(project)
        logged = []
        slides.finalise(files, project, "x", "instagram-portrait", log=logged.append)
        self.assertEqual(snapshot(project), before)
        self.assertIn("Unchanged", logged[0])
        self.assertFalse((project / "alternates").exists())
        code, out = run("finalise", *map(str, files), "--project", str(project), "--name", "x", "--platform", "instagram-portrait", "--dry-run")
        self.assertIn("Unchanged", out)
        self.assertEqual(snapshot(project), before)

    def test_finalise_leaves_something_else_in_the_way_alone(self):
        project = self.root / "proj"
        (project / "final" / "01-x.png").mkdir(parents=True)
        (project / "final" / "notes.txt").write_text("mine")
        png(self.root / "a.png", 1080, 1350)
        before = snapshot(project)
        with self.assertRaises(slides.Stop) as ctx:
            slides.finalise([self.root / "a.png"], project, "x", "instagram-portrait", log=lambda *_: None)
        self.assertIn("01-x.png", str(ctx.exception))
        self.assertIn("left alone", str(ctx.exception))
        self.assertEqual(snapshot(project), before)

    def test_writes_use_a_new_temporary_file_and_never_replace(self):
        folder = self.root / "final"
        folder.mkdir()
        png(self.root / "a.png", 1080, 1350)
        # The person's own files with the names an older version used for its temporary file.
        (folder / ".01-x.png.tmp").write_text("mine")
        os.symlink(self.root / "elsewhere.png", folder / ".02-x.png.tmp")
        slides.write_new(self.root / "a.png", folder / "01-x.png")
        slides.write_new(self.root / "a.png", folder / "02-x.png")
        self.assertEqual((folder / "01-x.png").read_bytes(), (self.root / "a.png").read_bytes())
        self.assertEqual((folder / ".01-x.png.tmp").read_text(), "mine")
        self.assertFalse((self.root / "elsewhere.png").exists())
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [".01-x.png.tmp", ".02-x.png.tmp", "01-x.png", "02-x.png"])
        # Something already there is refused, not replaced, and no temporary file is left.
        (folder / "03-x.png").write_text("mine too")
        with self.assertRaises(slides.Stop):
            slides.write_new(self.root / "a.png", folder / "03-x.png")
        self.assertEqual((folder / "03-x.png").read_text(), "mine too")
        self.assertEqual(len(list(folder.iterdir())), 5)

    def test_an_interrupted_copy_leaves_no_partial_slide(self):
        folder = self.root / "out"
        folder.mkdir()
        png(self.root / "a.png", 1080, 1350)
        real = slides.shutil.copyfileobj

        def broken(src, dst, *a):
            dst.write(src.read(100))
            raise OSError("disk full")

        slides.shutil.copyfileobj = broken
        self.addCleanup(setattr, slides.shutil, "copyfileobj", real)
        with self.assertRaises(OSError):
            slides.write_new(self.root / "a.png", folder / "01-x.png")
        self.assertEqual(list(folder.iterdir()), [])

    def test_finalise_stops_on_a_wrong_size_and_changes_nothing(self):
        project = self.root / "proj"
        (project / "trials").mkdir(parents=True)
        png(project / "trials" / "1.png", 1080, 1350)
        png(project / "trials" / "2.png", 1024, 1536)
        before = snapshot(project)
        with self.assertRaises(slides.Stop) as ctx:
            slides.finalise([project / "trials" / "1.png", project / "trials" / "2.png"], project, "x", "instagram-portrait")
        self.assertIn("2.png is 1024x1536", str(ctx.exception))
        self.assertEqual(snapshot(project), before)

    def test_check_and_finalise_stop_on_a_cut_off_slide_and_change_nothing(self):
        project = self.root / "proj"
        (project / "trials").mkdir(parents=True)
        png(project / "trials" / "1-a.png", 1080, 1350)
        png(project / "trials" / "2-b.png", 1080, 1350)
        whole = (project / "trials" / "2-b.png").read_bytes()
        for cut in (24, len(whole) - 1):
            with self.subTest(cut=cut):
                (project / "trials" / "2-b.png").write_bytes(whole[:cut])
                before = snapshot(project)
                code, out = run("check", str(project / "trials"), "--platform", "instagram-portrait")
                self.assertEqual(code, 1)
                self.assertIn("2-b.png is cut off", out)
                with self.assertRaises(slides.Stop) as ctx:
                    slides.finalise([project / "trials" / "1-a.png", project / "trials" / "2-b.png"], project, "x", "instagram-portrait")
                self.assertIn("2-b.png is cut off", str(ctx.exception))
                self.assertEqual(snapshot(project), before)

    def test_finalise_refuses_duplicates_and_files_already_final(self):
        project = self.root / "proj"
        (project / "final").mkdir(parents=True)
        png(project / "final" / "01-x.png", 1080, 1350)
        png(self.root / "a.png", 1080, 1350)
        with self.assertRaises(slides.Stop):
            slides.finalise([self.root / "a.png", self.root / "a.png"], project, "x", "instagram-portrait")
        with self.assertRaises(slides.Stop):
            slides.finalise([project / "final" / "01-x.png"], project, "x", "instagram-portrait")

    def test_dry_runs_write_nothing(self):
        project = self.root / "proj"
        (project / "final").mkdir(parents=True)
        png(project / "final" / "01-old.png", 1080, 1350)
        png(self.root / "a.png", 1080, 1350)
        (self.root / "plan.json").write_text(json.dumps({"name": "x", "slides": [{"headline": "Hi"}]}))
        before = snapshot(self.root)
        code, out = run("finalise", str(self.root / "a.png"), "--project", str(project), "--name", "x", "--platform", "instagram-portrait", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("Would move 1 earlier final", out)
        code, out = run("render", str(self.root / "plan.json"), "--out", str(self.root / "out"), "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("01-x.png", out)
        self.assertEqual(snapshot(self.root), before)

    def test_set_aside_moves_only_this_carousels_numbered_files(self):
        out = self.root / "slides"
        out.mkdir()
        for name in ["01-tips.png", "02-tips.png", "tips-caption.txt", "tips.pdf", "01-other.png", "notes.txt"]:
            (out / name).write_text(name)
        dest = slides.set_aside(out, "tips")
        self.assertEqual(dest.parent, (self.root / "slides-earlier").resolve())
        self.assertEqual(sorted(p.name for p in dest.iterdir()), ["01-tips.png", "02-tips.png", "tips-caption.txt", "tips.pdf"])
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["01-other.png", "notes.txt"], "the slides folder holds no drafts")
        self.assertIsNone(slides.set_aside(out, "tips"))

    def test_the_saved_brand_is_kept_used_and_never_lost(self):
        (self.root / "Brand.ttf").write_bytes(b"font")
        (self.root / "plan.json").write_text(json.dumps({"brand": {"background": "#1E4D2B", "font_file": "Brand.ttf"}, "slides": [{"headline": "Hi"}]}))
        with mock.patch.dict(os.environ, {"CAROUSEL_MEMORY": str(self.root / "memory")}):
            self.assertIn("Nothing saved", run("brand")[1])
            self.assertEqual(run("brand", "--save", str(self.root / "plan.json"), "--note", "Guide not written")[0], 0)
            self.assertIn("Unchanged", run("brand", "--note", "Guide not written")[1])
            later = slides.check_plan({"slides": [{"headline": "Hi"}]}, self.root / "elsewhere")
            self.assertEqual(later["brand"]["background"], "#1E4D2B")
            self.assertTrue(Path(later["brand"]["font_file"]).is_file())
            run("brand", "--note", "Based in Geelong")
            self.assertEqual(slides.saved_brand()["notes"], ["Guide not written", "Based in Geelong"])
            self.assertTrue((self.root / "memory" / "brand-earlier-1.json").is_file())


class CommandLine(Base):
    def test_help_prints_usage_and_a_misspelt_option_stops(self):
        before = snapshot(self.root)
        code, out = run("--help")
        self.assertEqual(code, 0)
        self.assertIn("usage: slides.py", out)
        code, out = run("finalise", "a.png", "--projekt", str(self.root), "--name", "x", "--platform", "instagram-portrait")
        self.assertEqual(code, 2)
        self.assertIn("error:", out)
        code, out = run("check", str(self.root), "--plat", "instagram-portrait")
        self.assertEqual(code, 2, "an abbreviated option is not guessed")
        code, out = run("render", "plan.json")
        self.assertEqual(code, 2)
        self.assertIn("--out", out)
        self.assertEqual(snapshot(self.root), before)

    def test_check_reports_a_folder(self):
        png(self.root / "1-a.png", 1080, 1350)
        png(self.root / "2-b.png", 1080, 1080)
        code, out = run("check", str(self.root), "--platform", "instagram-portrait")
        self.assertEqual(code, 1)
        self.assertIn("2-b.png is 1080x1080", out)
        code, out = run("check", str(self.root / "missing"), "--platform", "instagram-portrait")
        self.assertEqual(code, 2)

    def test_check_names_a_numbered_slide_of_another_kind(self):
        png(self.root / "01-a.png", 1080, 1350)
        png(self.root / "02-b.png", 1080, 1350)
        (self.root / "01-a.svg").write_text("the drawing slide 1 was made from")
        (self.root / "._01-a.png").write_bytes(b"a hidden Mac file")
        code, out = run("check", str(self.root), "--platform", "instagram-portrait")
        self.assertEqual(code, 0, out)
        (self.root / "03-c.heic").write_bytes(b"a phone photo")
        code, out = run("check", str(self.root), "--platform", "instagram-portrait")
        self.assertEqual(code, 1)
        self.assertIn("not a PNG, JPEG or WebP image: 03-c.heic.", out)
        (self.root / "03-c.heic").rename(self.root / "03.heic")
        code, out = run("check", str(self.root), "--platform", "instagram-portrait")
        self.assertEqual(code, 1)
        self.assertIn("not a PNG, JPEG or WebP image: 03.heic.", out)

    def test_check_notes_a_gap_in_the_slide_numbers(self):
        check = lambda: run("check", str(self.root), "--platform", "instagram-portrait")
        png(self.root / "01-a.png", 1080, 1350)
        png(self.root / "03-c.png", 1080, 1350)
        code, out = check()
        self.assertEqual(code, 0, "a folder of only the changed slides has gaps on purpose")
        self.assertIn("there is no slide 2 in this folder", out)
        (self.root / "02-b.heic").write_bytes(b"a phone photo")
        code, out = check()
        self.assertEqual(code, 1)
        self.assertNotIn("there is no slide", out, "slide 2 is there, and already named as not checked")
        png(self.root / "02-b.png", 1080, 1350)
        code, out = check()
        self.assertEqual(code, 0)
        self.assertNotIn("there is no slide", out)
        png(self.root / "12-z.png", 1080, 1080)
        code, out = check()
        self.assertEqual(code, 1)
        self.assertIn("there is no slide 4, 5, 6, 7, 8 and more in this folder", out)

    def test_the_help_gives_the_real_smallest_text_sizes(self):
        points = {k: round(v * 390 / 1080) for k, v in slides.FLOOR.items()}
        words = " ".join(slides.__doc__.split())
        self.assertIn(f"never below about {points['headline']} points (headline), {points['support']} points (support line) "
                      f"or {points['label']} points (label, handle", words)

    def test_selftest_without_a_browser_says_what_still_works(self):
        env = mock.patch.dict(os.environ, {"CAROUSEL_BROWSER": str(self.root / "no-browser")})
        env.start()
        self.addCleanup(env.stop)
        code, out = run("selftest")
        self.assertEqual(code, 2)
        self.assertIn("can still be checked and finalised", out)

    def test_finding_a_browser_on_each_system(self):
        mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        self.assertEqual(slides.find_browser(env={}, exists=lambda p: p == mac, which=lambda n: None, system="darwin"), mac)
        edge = os.path.join(r"C:\Program Files (x86)", r"Microsoft\Edge\Application\msedge.exe")
        self.assertEqual(slides.find_browser(env={"ProgramFiles(x86)": r"C:\Program Files (x86)"}, exists=lambda p: p == edge, which=lambda n: None, system="win32"), edge)
        self.assertEqual(slides.find_browser(env={}, exists=lambda p: False, which=lambda n: "/usr/bin/chromium" if n == "chromium" else None, system="linux"), "/usr/bin/chromium")
        self.assertIsNone(slides.find_browser(env={}, exists=lambda p: False, which=lambda n: None, system="linux"))
        self.assertIsNone(slides.find_browser(env={"CAROUSEL_BROWSER": "/nope"}, exists=lambda p: False, which=lambda n: None))

    def test_the_browser_never_asks_for_a_keychain(self):
        cmd = slides.browser_command("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/tmp/profile", ["--dump-dom", "file:///x.html"])
        self.assertIn("--headless=new", cmd)
        self.assertIn("--use-mock-keychain", cmd)
        self.assertIn("--password-store=basic", cmd)
        self.assertIn("--user-data-dir=/tmp/profile", cmd)
        self.assertEqual(cmd[-2:], ["--dump-dom", "file:///x.html"])
        calls = []
        real = slides.subprocess.run
        slides.subprocess.run = lambda cmd, **kw: calls.append(cmd)
        self.addCleanup(setattr, slides.subprocess, "run", real)
        slides._browser("chrome", ["--dump-dom", "file:///x.html"])
        self.assertIn("--use-mock-keychain", calls[0])
        self.assertIn("--password-store=basic", calls[0])

    def test_the_browser_is_told_to_make_no_background_calls(self):
        cmd = slides.browser_command("chrome", "/tmp/profile", ["--dump-dom", "file:///x.html"])
        for flag in ("--disable-background-networking", "--disable-component-update", "--disable-sync"):
            self.assertIn(flag, cmd)


@unittest.skipUnless(slides.find_browser(), "no Chrome, Edge, Chromium or Brave on this computer")
class Render(Base):
    def test_slides_render_at_the_exact_size_and_an_overfull_slide_saves_nothing(self):
        plan = slides.check_plan({"platform": "instagram-portrait", "name": "Drain tips", "brand": {"background": "#0B1F33", "handle": "@shop"},
                                  "slides": [{"headline": "Your drain keeps blocking", "support": "Here's why."}, {"headline": "Comment DRAINS", "keyword": "DRAINS"}]}, self.root)
        names = slides.render(plan, self.root / "out", log=lambda *_: None)
        self.assertEqual(names, ["01-drain-tips.png", "02-drain-tips.png"])
        for n in names:
            self.assertEqual(slides.image_size(self.root / "out" / n), (1080, 1350))
        before = snapshot(self.root / "out")
        logged = []
        slides.render(plan, self.root / "out", log=logged.append)
        self.assertEqual(snapshot(self.root / "out"), before, "a second run with the same plan changes nothing")
        self.assertTrue(any("Unchanged" in line for line in logged))
        long = slides.check_plan({"name": "long", "slides": [{"headline": "Why " * 60, "support": "words " * 120}]}, self.root)
        with self.assertRaises(slides.Stop) as ctx:
            slides.render(long, self.root / "out2", log=lambda *_: None)
        self.assertIn("do not fit", str(ctx.exception))
        self.assertFalse((self.root / "out2").exists())

    def drawn(self, svg, **plan):
        plan = slides.check_plan({"name": "d", "slides": [{"headline": "Hi", "draw": svg}], **plan}, self.root)
        return slides.render(plan, self.root / "out", log=lambda *_: None)

    def test_a_drawing_with_small_clashing_or_cut_off_words_saves_nothing(self):
        text = "<svg viewBox='0 0 936 700'><text x='%s' y='300' font-size='%s'>Pipe</text><text x='300' y='%s' font-size='40'>Roots</text></svg>"
        for svg, word in [(text % (20, 12, 500), "make it at least 28"), (text % (310, 40, 305), "on top of each other"), (text % (925, 40, 500), "runs outside")]:
            with self.subTest(word), self.assertRaises(slides.Stop) as ctx:
                self.drawn(svg)
            self.assertIn(word, str(ctx.exception))
        self.assertFalse((self.root / "out").exists())
        for bad in ["<script>1</script>", "<img src='https://example.com/a.png'>", "<b onclick='x()'>a</b>"]:
            with self.subTest(bad), self.assertRaises(slides.Stop):
                self.drawn(bad)
        self.drawn(text % (20, 40, 500), platform="linkedin-portrait", caption="Post this")
        self.assertEqual(sorted(p.name for p in (self.root / "out").iterdir()), ["01-d.png", "d-caption.txt", "d.pdf"])
        self.assertEqual((self.root / "out" / "d.pdf").read_bytes()[:5], b"%PDF-")

    def test_a_photo_stays_whole_beside_the_words(self):
        png(self.root / "wide.png", 1920, 1080)
        plan = slides.check_plan({"brand": {"background": "#1F7A78"}, "slides": [{"headline": "Hi", "image": "wide.png", "focus": "20% 50%"}]}, self.root)
        page, _ = slides.slide_html(plan, 0)
        self.assertIn("20% 50%/cover", page)
        self.assertNotIn('id="scrim"', page)

    def test_a_long_word_shrinks_to_the_stated_smallest_headline(self):
        plan = slides.check_plan({"name": "word", "slides": [{"headline": "Electroencephalography", "support": "What it shows"}]}, self.root)
        self.assertEqual(slides.render(plan, self.root / "out", log=lambda *_: None), ["01-word.png"])

    def test_the_dark_layer_reaches_as_far_as_the_words(self):
        png(self.root / "pale.png", 108, 135)
        words = {"headline": "Your drain keeps blocking and nobody can tell you why it does", "support": "Tree roots, old clay pipes and wipes. " * 6}
        for place in ("top", "bottom"):
            plan = slides.check_plan({"slides": [dict(words, image="pale.png", photo="full", place=place)]}, self.root)
            page = self.root / f"{place}.html"
            page.write_text(slides.slide_html(plan, 0)[0], encoding="utf-8")
            dom = slides._browser(slides.find_browser(), ["--dump-dom", page.as_uri()]).stdout
            self.assertGreater(float(re.search(r'style="[^"]*--t: ?([0-9.]+)px', dom).group(1)), 1350 * 0.6)

    def test_a_handle_too_long_for_the_slide_saves_nothing(self):
        plan = slides.check_plan({"name": "handle", "brand": {"handle": "@" + "harbourplumbingandgas" * 6},
                                  "slides": [{"headline": "Short"}]}, self.root)
        with self.assertRaises(slides.Stop) as ctx:
            slides.render(plan, self.root / "out", log=lambda *_: None)
        self.assertIn("handle", str(ctx.exception))
        self.assertIn("too long", str(ctx.exception))
        self.assertFalse((self.root / "out").exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "only on Linux does the browser take its proxy from the environment")
    def test_a_render_makes_no_background_calls(self):
        # A stand-in proxy that answers nothing and notes who asked: the browser's updater used to, on every render.
        seen = []
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(8)
        self.addCleanup(server.close)

        def note():
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    return
                with conn:
                    seen.append(conn.recv(200).split(b"\r\n")[0])

        threading.Thread(target=note, daemon=True).start()
        proxy = f"http://127.0.0.1:{server.getsockname()[1]}"
        with mock.patch.dict(os.environ, {k: proxy for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")}):
            code, out = run("selftest")
        time.sleep(0.5)
        self.assertEqual(code, 0, out)
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
