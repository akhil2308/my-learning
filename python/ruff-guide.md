# Ruff: One Fast Tool for Linting and Formatting Python

## In plain words

Ruff is a tool that reads your Python code and does two jobs. It points out mistakes and bad habits, like an unused variable or an outdated way of writing something, and it can often fix them for you. It also rewrites your code's layout, like spacing, indentation and quotes, so every file looks the same no matter who wrote it. It's written in Rust, which makes it extremely fast, and it replaces a whole pile of older tools with one tool and one config file.

## Why it matters: the problem

Picture a FastAPI project with five developers. Before Ruff, a typical setup needed a stack of separate tools: **Black** for formatting, **isort** for sorting imports, **Flake8** for style checks, **Pylint** for logic checks, and **pyupgrade** for modernizing syntax. Each had its own config, its own version to pin, and its own opinions, and sometimes two of them fought over the same line. Running all of them in CI took long enough that people skipped it locally, so pull requests filled up with review comments like "unused import" and "please sort these".

Ruff covers that whole job. Ruff's own benchmarks put it at roughly 10 to 100 times faster than the tools it replaces, and it reads one section of `pyproject.toml`. It's fast enough to run on every save, so problems get fixed before anyone sees them. One nuance: Ruff fully covers Black, isort, Flake8 and pyupgrade, but it only reimplements a subset of Pylint's checks, so it replaces Pylint for most teams rather than for everyone.

You'll see it in most modern Python repos, in pre-commit hooks, and as the lint step in CI pipelines.

## How it works

Let's follow one messy file through Ruff. Say `app/routes.py` has imports in a random order, uses `List[str]` from `typing`, formats a string with the old `%` style, and has a variable that's assigned and never used.

First, you run `ruff check .`. Ruff parses each file, without running it, and applies the lint rules you've turned on. It prints a list of problems, each with a rule code, like `F841` for the unused variable.

Second, you run `ruff check . --fix`. For rules that have a safe automatic fix, Ruff rewrites the file: it sorts the imports, swaps `List[str]` for `list[str]`, and turns the `%` formatting into an f-string. Problems that need a human decision, like whether that unused variable should be deleted or was meant to be used, stay in the report.

Third, you run `ruff format .`. Now Ruff acts as the formatter. It rewrites spacing, indentation, line breaks and quote style. It never changes what the code does, only how it looks.

Finally, you set up your editor to do all of this every time you save, so you rarely run these commands by hand.

*Pause here: does `ruff format` sort your imports?*

No. Import sorting is a lint rule, the `I` rule, so it runs as part of `ruff check --fix`, not `ruff format`. That's why the usual sequence is check with fix first, then format.

## The mental model

Think of a newspaper. Before a story is printed, two different people handle it. The **copy editor** reads for mistakes: a sentence that goes nowhere, an outdated phrase, a fact that contradicts itself. The **typesetter** doesn't care what the story says; they make the columns, fonts and spacing match the paper's house style.

Mapping it back: the copy editor is the **linter**, `ruff check`. The typesetter is the **formatter**, `ruff format`. The paper's **style guide** is the `[tool.ruff]` section of `pyproject.toml`. The copy editor's notes in the margin are the rule codes, like `F841`, and the corrections they make directly are the `--fix` changes. Ruff is unusual because it's one very fast person doing both jobs from one style guide.

Where the analogy breaks: a human copy editor understands meaning. Ruff doesn't run or understand your code. It matches patterns in the code's structure, so it can catch "this variable is never read", but not "this business logic is wrong".

## The types, from simple to deep

### Linting versus formatting

These are Ruff's two distinct jobs. **Linting**, with `ruff check`, looks for bugs, unused variables and bad coding practices. **Formatting**, with `ruff format`, rewrites your code to look consistent, fixing indentation, spacing and quotes. Keep them separate in your head: linting can change behavior when it fixes things, while formatting never should.

### Installing it

Since this project uses `uv`, install Ruff like this.

```bash
uv pip install ruff
```

That installs Ruff into the current environment. In a project managed by `uv`, `uv add --dev ruff` is usually better, because it also records Ruff as a development dependency in `pyproject.toml`, so every teammate and CI gets the same version.

### Rule families, from simplest to deepest

Ruff groups its rules into families, each named by a short prefix. The prefixes come from the original tools the rules were copied from.

**The `I` rule: sorting imports.** This replaces isort. Ruff orders imports alphabetically and separates them into groups: standard library first, then third-party packages, then your own code. Here's a file before Ruff touches it.

```python
from my_app import utils
import os
import fastapi
from datetime import datetime
```

The imports are in random order and mixed together. Here's the same file after `ruff check --fix`.

```python
import os
from datetime import datetime

import fastapi

from my_app import utils
```

Now `os` and `datetime`, from the standard library, sit at the top. `fastapi`, a third-party package, is in its own group. `my_app`, your own code, comes last. Blank lines separate the groups.

**The `UP` rule: modernizing syntax.** This replaces pyupgrade. If you tell Ruff you're targeting a newer Python, it updates old patterns automatically. Here's some old-style code.

```python
x: List[str] = []
y = "User: %s" % user_id
```

The first line uses `List` from the `typing` module, and the second uses the old percent-style string formatting. Here's the result.

```python
x: list[str] = []       # Native list (no need for Typing import)
y = f"User: {user_id}"  # f-strings are faster
```

The first line now uses the built-in `list`, so you don't need the `typing` import. That works on Python 3.9 and later; on 3.10 and later, Ruff will also turn `Optional[X]` into `X | None`. The second line becomes an f-string, which is easier to read and a little faster. Once `List` is no longer used, the `F` rule below flags the leftover import as unused, and the fix removes it.

**The `F` rule: catching bugs.** This comes from Pyflakes, and it finds logical mistakes like unused variables and imports. Here's a small function with a problem.

```python
def calculate(x):
    y = 10  # Ruff detects 'y' is never used
    return x * 2
```

The variable `y` is assigned and then never read. Ruff reports it like this: `F841 Local variable 'y' is assigned to but never used`. That's often a sign of a real bug, for example you meant to return `x * y`.

**The other families in this project's config.** `E` and `W` come from pycodestyle and cover standard spacing and style errors and warnings. `B` comes from flake8-bugbear and finds likely bugs and pitfalls, like using a mutable list as a default argument. `SIM` comes from flake8-simplify and suggests simpler logic, like collapsing nested `if` statements.

*Pause here: you inherit a project and a teammate wants to turn on every rule Ruff has. Good idea?*

Usually not. Ruff has hundreds of rules, and some contradict each other or the formatter. Turning them all on buries the useful warnings in noise. Pick a set of families on purpose, like the config below, and add more one at a time.

### Configuring it for the project

Add this to your `pyproject.toml`. It's the recommended setup for this FastAPI project, with comments on every line.

```toml
[tool.ruff]
# The version of Python you are targeting. 
# Ruff will suggest modern syntax based on this.
target-version = "py311"

# maximum line length (standard is 88 or 100)
line-length = 100

[tool.ruff.lint]
# ------------------------------------------------------------------
# The "Select" list is where the magic happens.
# E, W   = pycodestyle (standard spacing/style errors)
# F      = Pyflakes (logical errors, unused variables, imports)
# I      = isort (sort imports)
# UP     = pyupgrade (upgrade old syntax to new syntax)
# B      = flake8-bugbear (finds likely bugs/pitfalls)
# SIM    = flake8-simplify (suggests simpler logic)
# ------------------------------------------------------------------
select = ["E", "W", "F", "I", "UP", "B", "SIM"]

# Rules to ignore
# E501 = Line too long (we let the formatter handle this, or ignore rare cases)
ignore = ["E501"]

[tool.ruff.format]
# Use double quotes for strings (standard in Python)
quote-style = "double"
# Indent with spaces, not tabs
indent-style = "space"
```

Walking through it. Under `[tool.ruff]`, `target-version = "py311"` tells Ruff you're on Python 3.11, which decides which modern syntax the `UP` rules suggest; if you leave it out, Ruff reads `requires-python` from your project metadata instead. `line-length = 100` sets the maximum line length; 88 is Black's standard, and 100 is a common alternative. Under `[tool.ruff.lint]`, `select` is the list of rule families to turn on, the ones we just covered. `ignore = ["E501"]` turns off the "line too long" rule, because the formatter already wraps lines where it can, and the rare long string or URL isn't worth a warning. Under `[tool.ruff.format]`, `quote-style = "double"` uses double quotes for strings, the usual Python convention, and `indent-style = "space"` indents with spaces rather than tabs.

### Running it

Three commands cover daily use. This one finds errors and reports them without changing anything.

```bash
ruff check .
```

This one finds errors and auto-fixes the ones it safely can, like imports and old syntax.

```bash
ruff check . --fix
```

And this one formats the code: spacing, indentation and quotes.

```bash
ruff format .
```

In each, the dot means "the current folder and everything in it". In CI, you'd typically run `ruff check .` and `ruff format --check .`, which fails the build if any file isn't formatted, without rewriting it.

Imagine it's the night before a release and CI fails on a pull request with forty lint errors, all of them unsorted imports and old typing syntax. Nobody ran Ruff locally. Running `ruff check . --fix` clears nearly all of them in under a second, but the real fix is the next section, so it never happens again.

### The senior dev setup: VS Code integration

You shouldn't have to run these commands by hand. You want VS Code to fix your code every time you press `Ctrl + S`.

First, install the **Ruff** extension in VS Code, published by Astral Software. Then open your VS Code `settings.json`, or create `.vscode/settings.json` in your project so the whole team shares it, and add this.

```json
{
  "[python]": {
    "editor.defaultFormatter": "charliermarsh.ruff",
    "editor.formatOnSave": true,
    "editor.codeActionsOnSave": {
      "source.fixAll": "explicit",
      "source.organizeImports": "explicit"
    }
  }
}
```

The `"[python]"` block limits these settings to Python files. `editor.defaultFormatter` makes Ruff the formatter; `charliermarsh.ruff` is the extension's ID, named after Ruff's creator. `editor.formatOnSave` runs the formatter on every save. Under `editor.codeActionsOnSave`, `source.fixAll` applies every safe lint fix, and `source.organizeImports` sorts imports. The value `"explicit"` means these run when you save explicitly, for example with `Ctrl + S`, rather than on auto-save.

Now, whenever you save a file, four things happen: it sorts your imports, upgrades your syntax, formats your spacing, and removes unused imports.

*Pause here: if every developer has this set up, why still run Ruff in CI?*

Because not everyone uses VS Code, settings drift, and some changes come from scripts or quick edits in the browser. The editor setup makes the fast path pleasant; CI is the guarantee.

## Practice rep (45 min, pass/fail)

Forty-five minutes, pass or fail. You build a deliberately messy file, predict exactly what Ruff will say and do, and then wire Ruff in so the mess can't come back. Use a scratch project with the `pyproject.toml` config from this doc, and Ruff added as a dev dependency. Write your predictions down before every command.

1. **Predict the report, 15 minutes.** Write `app/routes.py` with these problems on purpose: imports from the standard library, a third-party package and your own code in random order; `List[str]` imported from `typing`; a string built with `%` formatting; a local variable that's assigned and never read; a function with a mutable list as a default argument; and two nested `if` statements that could be one. Before running anything, write down which rule family you expect to flag each problem, and the one rule code you already know from this doc. Then run `ruff check .` and compare line by line.
2. **Fix versus format, 15 minutes.** Copy the file twice. On the first copy, run only `ruff format .`, and predict whether the imports get sorted. On the second copy, run `ruff check . --fix` and then `ruff format .`. Predict which problems will still be in the report afterwards because they need a human decision. Diff both copies against the original, and write one sentence for each remaining problem saying why Ruff left it to you.
3. **Make it stick, 15 minutes.** Add a CI-style script, a Makefile target or a pre-commit hook, that runs `ruff check .` and `ruff format --check .`. Show that it fails on the messy original and passes on the fixed copy, recording the exit codes. Then add the `.vscode/settings.json` from this doc, reintroduce an unsorted import, save the file, and confirm it gets sorted on save.

**Pass:** a `ruff_lab.md` file holds your prediction for every problem next to Ruff's actual rule code, with every surprise explained in one sentence. `F841` is reported for the unused variable. The format-only copy still has unsorted imports, matching your prediction. The remaining problems after the fix are listed, each with a reason. The check script exits non-zero on the original and zero on the fixed copy, and the save-time sort works.

**Fail:** any prediction written after the run, the rule family guessed for fewer than all six problems, or a CI step that rewrites files instead of failing the build.

## Self-check (5 questions, answers at bottom)

1. What are Ruff's two jobs, and which of them should never change what your code does?
2. Does `ruff format` sort your imports? What order should you run the commands in, and why?
3. Name what the `I`, `UP`, `F` and `B` rule families do, and which older tool each one replaces.
4. Why is turning on every rule Ruff has usually a bad idea?
5. If every developer has Ruff on save in VS Code, why still run it in CI, and which two commands do you run there?

---

<details><summary>Answers</summary>

1. Linting, with `ruff check`, looks for bugs, unused names and bad practices, and its fixes can change behavior. Formatting, with `ruff format`, rewrites spacing, indentation, line breaks and quotes, and it never changes what the code does, only how it looks.
2. No. Import sorting is a lint rule, the `I` rule, so it runs as part of `ruff check --fix`. That's why you run check with fix first, then format.
3. `I` sorts imports into standard library, third-party and your own code, replacing isort. `UP` modernizes syntax for your target Python version, replacing pyupgrade. `F` comes from Pyflakes and catches logical mistakes like unused variables and imports. `B` comes from flake8-bugbear and finds likely bugs, like a mutable default argument.
4. Ruff has hundreds of rules, and some contradict each other or the formatter. Turning them all on buries the useful warnings in noise. Pick families on purpose, and add more one at a time.
5. Because not everyone uses VS Code, settings drift, and some changes come from scripts or quick edits in the browser. The editor makes the fast path pleasant, and CI is the guarantee. Run `ruff check .` and `ruff format --check .`, which fails the build on unformatted files without rewriting them.

</details>
