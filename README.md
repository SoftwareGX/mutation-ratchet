# mutation-ratchet

Your tests are green. Would they notice if the code were wrong?

mutation-ratchet breaks your code on purpose, one line at a time, and runs your tests. If they stay green, nobody is watching that line. That is a blind spot. The ratchet makes sure no new one gets in.

It is a small tool for Python and pytest, with no dependencies of its own.

## How it differs

Most mutation testing tools generate every possible change. That is thorough, but slow, and many of the results do not matter. Here you write down the mistakes that would really hurt, each with its reason. The list is short enough to run before every merge, and it documents what your tests protect.

If you want full coverage without writing a list, use [mutmut](https://github.com/boxed/mutmut) or [cosmic-ray](https://github.com/sixty-north/cosmic-ray).

## Try it

You need Python 3.11 or newer and git.

```bash
git clone https://github.com/SoftwareGX/mutation-ratchet
cd mutation-ratchet
pip install -e ".[dev]"
mutation-ratchet --config examples/shop/mutations.toml
```

The example shop has two passing tests, and still (run times left out):

```text
control  prices: green
SURVIVED 51e7be89b0  shop.py  An order of exactly 50 euros would pay for shipping
caught   124d49328d  shop.py  Regular customers would lose their discount

1 of 2 caught
New blind spots, no test notices these changes:
  51e7be89b0  shop.py  An order of exactly 50 euros would pay for shipping
```

No test orders for exactly 50 euros.

## Use it in your project

Put a `mutations.toml` next to your code:

```toml
modules = ["shop"]              # must be loaded from the copy, see below
python_path = ["."]             # use ["src"] for a src layout

[groups.prices]
tests = ["tests/test_shop.py"]  # only the tests that should notice

[[mutations]]
group = "prices"
file = "shop.py"
old = "if total >= 50:"
new = "if total > 50:"
why = "An order of exactly 50 euros would pay for shipping"
```

`old` is one whole line, without its indentation. If it occurs more than once, set `after` to a unique line above it.

```bash
mutation-ratchet                  # everything
mutation-ratchet --group prices   # one group
mutation-ratchet --parallel 2     # two copies at a time
```

## The ratchet

Adopting this in an existing project will reveal blind spots you cannot fix today. Put their ids in the list:

```toml
allowed_survivors = ["0123456789"]
```

They no longer fail the run, new ones do. Once a test catches a listed mutant, the tool tells you to remove it. The list should only get shorter.

| Exit code | Meaning |
|---|---|
| 0 | No new blind spot |
| 1 | A mutant survived that is not on the list |
| 2 | The setup is broken, so there is no result |

## What it guards against

A mutation test that measures the wrong thing looks just like a good one. So the tool checks itself first:

- **Control run.** Each group must be green without a mutation. Tests that already fail would report every mutant as caught.
- **Right code.** An editable install can load your original code instead of the mutated copy. For everything in `modules`, the tool checks where it comes from.
- **Clear lines.** A line that is missing or ambiguous stops the run.
- **Clear verdicts.** Only pytest's "tests failed" counts as caught. A collection error, such as a syntax error in the mutant, is unclear and ends with exit code 2.
- **Your files stay untouched.** Mutations happen in temporary copies of the files git knows or would add.

A mutant that runs into the time limit counts as caught. The limit is 30 seconds plus ten times the control run.

This repository runs the tool on itself, see [mutations.toml](mutations.toml).

## Limits

- One mutation changes one line.
- Files ignored by git are not copied. If your tests need them, they will not find them.
- Tests with side effects outside the project, such as a shared database, can disturb each other when run in parallel.

## Origin

Built at [SoftwareGX](https://tablegx.com) while developing TableGX, desktop software for checking Excel files, where mutation testing is part of every release.

MIT licensed.
