# Business carousels

A skill that helps any AI assistant turn an idea, reel, post or article into a clear, good-looking carousel for a real business. It keeps what made the original work, plans the slides with you first, designs every slide as one picture that teaches, and is honest about which tools made what.

**Who it's for:** business owners and marketers making Instagram, LinkedIn or Facebook carousels with Claude, Claude Code, ChatGPT or Codex.

## Start here

| You use | Do this |
| --- | --- |
| Claude Code or Codex | Ask your agent to follow [SETUP-PROMPT.md](SETUP-PROMPT.md) in this folder. It copies the skill into place on a Mac or on Windows |
| Claude (web or app) or ChatGPT | Paste [PROMPT.md](PROMPT.md) into a chat and attach your files |
| Anything else | See [QUICKSTART.md](QUICKSTART.md) |

## Starting points

Fifteen examples, each showing a different way to make a slide teach. Click one to open it at phone size. None of them sets your colours, fonts, people, wording or layout. The prompts behind them are in [GENERATION-PROMPTS.json](GENERATION-PROMPTS.json).

**Same brief, two assistants**

The same skill and plumbing brief, run in Claude and in Codex. Different looks, same teaching. Slides, prompts and what each one fixed: [live tests](examples/live-tests/README.md).

<a href="showcase/07-same-brief-two-assistants.jpg"><img src="showcase/07-same-brief-two-assistants.jpg" width="760" alt="The same four-slide plumbing carousel made in Claude (top row) and in Codex (bottom row)."></a>

**Trades and products**

<a href="examples/phone/01-plumbing.jpg"><img src="examples/phone/01-plumbing.jpg" width="180" alt="Plumbing cover: Your drain keeps blocking. Here's why."></a>
<a href="examples/phone/02-roofing.jpg"><img src="examples/phone/02-roofing.jpg" width="180" alt="Roofing cover: A leak isn't always where the stain is."></a>
<a href="examples/phone/03-skincare.jpg"><img src="examples/phone/03-skincare.jpg" width="180" alt="Skincare cover: Less in your routine. More intention."></a>
<a href="examples/phone/04-bakery.jpg"><img src="examples/phone/04-bakery.jpg" width="180" alt="Bakery cover: Why our croissants take 3 days."></a>
<a href="examples/phone/05-accountant.jpg"><img src="examples/phone/05-accountant.jpg" width="180" alt="Accountant cover: Profit isn't money in the bank."></a>

**People in Australian settings**

<a href="examples/phone/11-electrician.jpg"><img src="examples/phone/11-electrician.jpg" width="180" alt="Electrician cover: Old house. Old switchboard?"></a>
<a href="examples/phone/12-physio.jpg"><img src="examples/phone/12-physio.jpg" width="180" alt="Physio cover: Your knee hurts. What happens next?"></a>
<a href="examples/phone/13-childcare.jpg"><img src="examples/phone/13-childcare.jpg" width="180" alt="Childcare cover: The first drop-off is a big moment."></a>
<a href="examples/phone/14-hair-salon.jpg"><img src="examples/phone/14-hair-salon.jpg" width="180" alt="Hair salon cover: A cut that works after you leave."></a>
<a href="examples/phone/15-cafe.jpg"><img src="examples/phone/15-cafe.jpg" width="180" alt="Café cover: Your morning coffee. Someone's early start."></a>

**One scene, three type treatments (final, alternative, trial)**

<a href="examples/phone/21-editorial-restrained-bold-final.jpg"><img src="examples/phone/21-editorial-restrained-bold-final.jpg" width="180" alt="Editorial cover, restrained bold: $2 trillion IPO?"></a>
<a href="examples/phone/22-editorial-strong-alternative.jpg"><img src="examples/phone/22-editorial-strong-alternative.jpg" width="180" alt="Editorial cover, strong alternative: $2 trillion IPO?"></a>
<a href="examples/phone/23-editorial-light-trial.jpg"><img src="examples/phone/23-editorial-light-trial.jpg" width="180" alt="Editorial cover, light trial: $2 trillion IPO?"></a>

**Interiors get the same care as the cover**

<a href="examples/phone/24-interior-illustrative-comparison.jpg"><img src="examples/phone/24-interior-illustrative-comparison.jpg" width="180" alt="Interior slide: Revenue grew 12x, labelled illustrative comparison."></a>
<a href="examples/phone/25-interior-keep-the-qualification.jpg"><img src="examples/phone/25-interior-keep-the-qualification.jpg" width="180" alt="Interior slide: $42B lost. But look closer."></a>

Examples 01 to 15 are fictional demonstrations: invented businesses and generated people, not staff, customers, testimonials or results. Examples 21 to 25 use figures from a Reuters report dated 28 September 2026 and belong to that story only. Downloaded the folder? Open `gallery.html` in a browser for a captioned view.

## What's inside

| Item | What it is |
| --- | --- |
| `skills/business-carousels/` | The skill: `SKILL.md`, three reference pages for special cases, and `scripts/slides.py`, which draws slides at the exact size with text that fits, checks drawings for small or clashing labels, writes the caption file and the PDF LinkedIn needs, checks slides someone else made, and remembers your colours, font and handle for next time |
| [SETUP-PROMPT.md](SETUP-PROMPT.md) | The setup for Claude Code and Codex, Mac and Windows: your agent follows it from this folder |
| [PROMPT.md](PROMPT.md) | One copy-paste prompt that works in any chat |
| [QUICKSTART.md](QUICKSTART.md) | Setup notes for Claude, Claude Code, ChatGPT and Codex |
| `examples/` | Phone-size versions of the examples and the two live-test carousels, as JPEGs to keep the kit small |
| `showcase/` | Ready-made panels for sharing: hero, Claude vs Codex, covers, type styles, interiors |
| `gallery.html` | Captioned gallery to open locally |
| [GENERATION-PROMPTS.json](GENERATION-PROMPTS.json) | The prompts behind the examples |
| `fonts/` | Anton and Gloria Hallelujah with their open font licences (examples 21 to 25) |
| [REVIEW.md](REVIEW.md) | What was checked, and what wasn't |
| [SOURCES.md](SOURCES.md) | Official app documentation used for the setup notes |

## Good to know

- The skill doesn't add image generation to your assistant. It uses what your app already has, and says so when it can't make an image. In Claude Code and Codex it still draws teaching diagrams, or sets your words beside your own photos, with the browser already on your computer.
- Before a set is called ready, every slide is checked for the platform's exact size and shape. Image tools often make 1024x1536 pictures, which Instagram would crop.
- It never posts, sends or publishes anything, and never signs in for you.
- In Claude Code and Codex it saves your look and lasting facts in the skill's own `memory` folder on your computer. Setup never overwrites that folder. Delete `brand.json` there to start fresh.
- Apps and plans differ. If something doesn't match these notes, ask your assistant to check its available tools and retry.

Made by Selr AI.
