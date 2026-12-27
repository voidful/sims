# Sims

[繁體中文](README.md)

Ask Claude to send a group of very different simulated users through your product. They actually operate it, and you get back what they couldn't do, couldn't understand, or broke.

| Submit button hidden by the cookie bar | Typed text invisible in dark mode | Surname 歐陽 (Ouyang) cut to 歐 |
| --- | --- | --- |
| ![Bottom of a booking form; only a sliver of the submit button shows](docs/submit-hidden.png) | ![Dark input fields whose text matches the background](docs/dark-input.png) | ![Surname field keeps only the first character](docs/surname-cut.png) |

All three are in the report from one real quick check of a [demo site](examples/camping-site/) with 22 planted defects. None of the five simulated users got everything done.

Reports are written in whatever language you use. This one was run in Chinese ([full report](examples/report/report-2026-12-26.md)). Its first page, translated and shortened:

> **Verdict:** Don't launch yet. None of the five simulated users finished what they came to do. Most urgent: the cookie bar covers "Confirm booking". On phones up to 375 px wide it can't be seen or tapped.
>
> | Order | Do this | Size | Where |
> | --- | --- | --- | --- |
> | 1 | Move "Confirm booking" into the form instead of floating it at the bottom | Small | `index.html:62` |
> | 2 | Disable the button on submit and show "Processing…" | Small | `app.js:51-57` |
> | 3 | List the fees and the total before submitting | Small | `app.js:35-39,55` |
>
> **You need to decide:** What are the extra 10% and NT$200? Name the fees or drop them. Which cancellation rule is right, "free anytime" or "no refund within 7 days, 20% otherwise"?

Works on web, iOS, macOS, command-line tools, games, AI products and docs.

## Try an offline example

From the repository root, use Python 3.9+ and a new output directory. No extra packages are required.

```sh
python3 examples/cli/run.py --lang en --out sims/cli-first
python3 examples/cli/run.py --verify sims/cli-first
```

The `--lang en` option creates English task descriptions, need labels and reports. Verification detects the original language. Use `--lang en` with `score.py run` to render an existing panel in English while preserving its labels and notes.

The [surname example](examples/cli/README.md#english-quick-reference) deliberately truncates names. Only two of eight scripted cases should pass. Follow a person ID from the report to the captured input, output and finding, then verify the run without overwriting it. For a separate example of agent observations, see the [camping report notes](examples/report/README.md).

## Install

You need [Claude Code](https://code.claude.com/docs).

```bash
git clone https://github.com/voidful/sims.git ~/.claude/skills/sims
```

Start a new session and type `/sims`. If it shows up in the menu, it's installed.

**For web testing** you need Chrome and Node 18 or later, with no packages to install. **For iOS** you need Xcode and a simulator.

## Use

Open Claude Code in your project and say what you want:

| You say | What it runs | Most agents it starts |
| --- | --- | --- |
| "How does this site feel to use?" | Quick: 5 simulated users | 5 |
| "Check quality with different users and compare competitors" | Standard: 6 users, then more until nothing new turns up, plus 2–4 competitors | 15 |
| "Simulate all kinds of users, satisfy them all, and fix what's wrong" | Full: adds scripted runs across devices, settings and abilities, then fixes and a retest with new people | 15 per round, 3 rounds at most |
| "Prove the new version beats our competitor, with statistical significance" | Head-to-head: works out how many people it takes, has the same people use both, then runs the test | Tells you the number and waits for your OK |
| "I changed it. Is it fixed?" | Retest: repeats every old finding and looks for new breakage | 4 |

You can also name an angle: "How would people in Japan and Saudi Arabia find it?" or "Can you book using only a keyboard?"

For a staging site:

> Use sims for a quick check of https://staging.example.com/checkout. It's a staging site, so submitting with fake data is fine, on that host only.

For a live site:

> Use sims for a quick check of https://example.com. It's live, so don't submit anything. Tell me the scale and wait for my OK.

The report is saved in your project as `sims/report-DATE.md`. Page one has the verdict, what to fix first, and what you need to decide. Each finding after that has steps to reproduce, screenshots and the place in the code.

## How many users is enough?

It depends on what you want to know. More is not always better.

| You want to know | How many | Based on |
| --- | --- | --- |
| What's wrong | 6–12, stopping when nothing new turns up | [Interview research](https://doi.org/10.1371/journal.pone.0232076): 6–7 people raise most themes, 11–12 is safer |
| Does it work in every situation | The script works it out; 56 for the example setup | [Software failure research](https://csrc.nist.gov/pubs/journal/2004/06/software-fault-interactions-and-implications-for-s/final): most failures come from a few conditions combined |
| Are we significantly better | 18 for a large gap, 30 for a medium one, 84 for a small one | Paired test, p < 0.05, 80% chance of detecting the gap |

In the last row, 70%, 50% or 30% of people do better only with ours, and 10% do better only with theirs.

Adding people has a limit. Ten simulated users on the demo site found 13 of the 22 defects between them, and any five found 11.5 on average. The other 9 only showed up by double-clicking, reloading, pasting odd text and reading the code.

**Significant means significant among these simulated users.** One model plays all of them, so hundreds of them are not hundreds of real people. For claims about real people, test real people: [about 40](https://www.nngroup.com/articles/summary-quant-sample-sizes/). All sources are in [sources.md](references/sources.md).

## Cost

Each simulated user is a full agent, so more people cost more. A quick check of the demo site took about 17 minutes and 740,000 tokens in total, as counted by Claude Code. That is a tiny site with three screens. Larger products use more, and the standard and full sizes use several times as much. Head-to-head costs the most: 30 people using two products is 60 runs, which took about 25 minutes and 24 million tokens on a real site. That count includes cached text being read again; only about 1.3 million were new, so don't compare it directly with the demo figure above.

To see the scale first, add: "Tell me the scale and wait for my OK."

## What it touches

- **It edits your product only if you ask for fixes.** "Check" or "look at" gives you a report and nothing else.
- It never commits, pushes, releases or posts unless you say so.
- **Anything not on your own machine counts as live.** It stops before submitting, so no real orders, comments or payments, and the bundled browser blocks submits as well. If you say a host is a test site, it allows submits to that host only. A link from staging to your live site is still blocked there.
- The cost of that: on a live site, nothing after the submit button gets checked. The report says so. Use a test site for that part.
- Two things it can't block: data sent over WebSockets, and sites where opening a plain link changes data. If you aren't sure, ask Claude to check your code for both before it starts.
- It can also block too much. Some sites load data with POST requests (GraphQL, for example), so parts of a live page may stay empty. Use a test site for those.
- If the site needs a login, it opens a browser window where you sign in yourself. Never paste a password into the chat.
- It reads the relevant files in your project, which go to Claude just as in any Claude Code session. It tells you before reading support emails or surveys with personal data. The skill has no server and collects nothing.
- It can start by itself when you talk about user experience or quality checks. To start it only by typing `/sims`, add `disable-model-invocation: true` under `name:` in `SKILL.md`.

To uninstall, delete `~/.claude/skills/sims`. The `sims/` folder in your project holds your reports; keep it or not.

## Why not just ask Claude?

On a small site, just asking works well and costs far less. We ran the same demo site once each way:

| | `sims` quick check | Just asking |
| --- | --- | --- |
| Defects found, out of the 22 we planted | 22 | 21 |
| Time | about 17 min | about 10 min |
| Usage | about 740,000 tokens | about 190,000 tokens |
| After a revision: caught a fix that didn't work and a newly broken feature (tested with the first version) | both | both |

If you only want the obvious bugs, just ask. `sims` is worth the extra when these matter to you:

- **Limits are enforced by the tool.** The keyboard-only user really can't click, and the screen-reader user really gets no screenshots.
- **Scoring rules are locked before the run.** Change them afterwards and the script refuses to score. Unfinished users count as zero.
- **No winner without a test.** If people are missing, too few, or judged from public information only, it won't name one.
- **The same people can retest**, or a fresh group that has never seen the product. The [world-memory script](scripts/world.py) tracks multi-round evolution (flagging false fixes and regressions), gates reports on completeness, audits reports for ungrounded claims, and exports a standalone offline HTML explorer.
- A [checklist of cultural differences](references/culture.md): language, input methods, names, dates, payment.

## This is not testing with real people

Simulated users are good at finding what is impossible, confusing or broken. They are poor at predicting what people will like or buy. Don't use the scores in marketing, and confirm important decisions with a few real people.

The head-to-head flow has been run once on a real site and its competitor (30 people, 60 runs). Not verified yet: the full flow on a real product, and hands-on iOS and macOS runs.

## What's inside

- [SKILL.md](SKILL.md): the workflow. The instructions are in Traditional Chinese; Claude answers in your language.
- [references/](references/) (Chinese): personas, competitors, culture, review angles, multi-round swarm evolution & follow-up interviews ([swarm.md](references/swarm.md)), report format, and [research and similar projects](references/sources.md).
- [scripts/](scripts/): the browser that enforces each user's limits (with structured `events.jsonl` telemetry and `status`), persona sampling, scoring (with `--sensitivity` robustness checks), and `world.py` for cross-round temporal memory, variable injection, grounded follow-up interviews, pre-report barrier/audit checks, and offline HTML export. `--help` on each explains its options in English.
- [evals/](evals/): two test cases in the `claude plugin eval` format.

## License

[MIT](LICENSE)
