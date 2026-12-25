"""The words Claude always sees and the words a member reads.
Run: python3 -m unittest discover -s tests   (Windows: py -m unittest discover -s tests)"""
import json
import re
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
SKILL = KIT / "skills" / "business-carousels"


def read(path):
    return Path(path).read_text(encoding="utf-8")


class Words(unittest.TestCase):
    def test_the_description_carries_the_wait_for_a_yes_rule(self):
        front = read(SKILL / "SKILL.md").split("---\n")[1]
        d = re.search(r"^description: (.*)$", front, re.M).group(1)
        self.assertIn("Wait for a yes to the plan even if told to go", d)
        # Trials: without the size words "check my slides are the right size" stopped opening the skill,
        # and without this sentence, word for word, a smaller model stopped opening it for "make the 3 slides".
        self.assertIn("Checks sizes", d)
        self.assertIn("Use for a carousel, post slides, or turning a reel, post, article or notes into one.", d)
        self.assertLessEqual(len(d), 200)  # the upload limit REVIEW.md records
        self.assertIn(f"description {len(d)} characters", read(KIT / "REVIEW.md"))
        # Plain YAML on one line: nothing a reader would cut off at " #" or ": ", or take as a quote or a block.
        self.assertNotRegex(d, r" #|: |^[\s'\">|&*!%@`\[{]|\s$")

    def test_just_make_it_is_not_a_yes_and_a_yes_is_asked_for_once(self):
        skill = read(SKILL / "SKILL.md")
        self.assertIn("is not a yes to a plan the person has not seen", skill)
        self.assertIn("Ask once only", skill)
        # Trials: told outright not to show a plan, models skipped it until the rule said a hurried message does not cancel it,
        # and a smaller model asked again about a plan already approved until the rule said why that one goes straight to slides.
        self.assertIn("a hurried message does not cancel it", skill)
        self.assertIn("because they have seen every word of it", skill)
        self.assertIn("is not approval of a plan they have not seen", read(SKILL / "references" / "source-and-plan.md"))
        self.assertIn('even if I said "just make it"', read(KIT / "PROMPT.md"))

    def test_no_page_calls_the_phone_size_examples_full_size(self):
        for name in ("README.md", "gallery.html"):
            text = read(KIT / name)
            self.assertIn("examples/phone/", text)
            self.assertNotIn("for full size", text)
            self.assertIn("phone size", text)
        self.assertNotIn("the full-size examples", read(KIT / "SETUP-PROMPT.md"))

    def test_setup_explains_loup_and_its_link_stop_suits_an_unzipped_kit(self):
        text = read(KIT / "SETUP-PROMPT.md")
        self.assertIn("Loup is the tool that", text)
        self.assertEqual(text.count("is reached through a link. Run setup from the real folder the kit was delivered or unzipped to"), 2)

    def test_every_link_in_the_skill_and_the_readme_opens_a_file(self):
        for page in [KIT / "README.md", SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")]:
            for link in re.findall(r"\]\((?!https?:|#)([^)]+)\)", read(page)):
                self.assertTrue((page.parent / link).exists(), f"{page.name}: {link}")

    def test_the_plan_format_on_the_page_is_one_the_script_reads(self):
        plan = json.loads(re.search(r"```json\n(.*?)```", read(SKILL / "SKILL.md"), re.S).group(1))
        script = read(SKILL / "scripts" / "slides.py")
        for key in {k for s in plan["slides"] for k in s} | set(plan["brand"]):
            self.assertIn(f'"{key}"', script)


if __name__ == "__main__":
    unittest.main()
