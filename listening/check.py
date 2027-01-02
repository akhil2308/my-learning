#!/usr/bin/env python3
"""Checks that docs will sound right through text to speech.

  python3 listening/check.py FILE...          sound rules only
  python3 listening/check.py --full FILE...   sound rules plus the 11-part structure
  python3 listening/check.py --summary        one line per doc in the whole repo

Exit code is 1 if any doc has an ERROR. WARN lines need a human look, not a fix.
Code fences are allowed: the site hides them while listening. So the prose must make
sense without them, which is what the "points at hidden content" rule looks for.
"""
import re, sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"README.md", "CURRICULUM.md", "GAP-MAP.md", "STYLE.md", "PLAN.md"}
SECTIONS = ["In one breath", "The problem it solves", "Building the picture", "The mental model",
            "The types, going deeper", "In the real world", "Questions to sit with", "Practice",
            "Related docs", "Sources"]
EYES_ONLY = re.compile(r"^(related|sources|references|further reading)", re.I)
SYMBOLS = re.compile(r"→|⇒|->|=>|←|↔|≥|≤|≈|≠|×|§|·|~(?=\d)|(?<=\s)&(?=\s)|(?<=\s)[<>]=?(?=\s)|(?<=\s)\+(?=\s)"
                     r"|[\u2600-\u27BF]|[\U0001F300-\U0001FAFF]")
UNITS = re.compile(r"\b\d[\d,.]*\s?(ms|µs|us|ns|KB|MB|GB|TB|PB|KiB|MiB|GiB|QPS|RPS|rps|qps|k|K|M|B)\b|\bp(50|95|99|999)\b|\d/s\b")
POINTS = re.compile(r"\b(diagram|code|snippet|table|figure|example)s? (below|above|shows|here)\b|\b(shown|see) (below|above)\b"
                    r"|\bthe (diagram|table) ", re.I)


def check(path, full=False):
    errs, warns, heads, prose = [], [], [], []
    raw = path.read_text(encoding="utf-8")
    fence = eyes = False
    bullet_words = total = 0
    for n, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if s.startswith("```"):
            if not fence and s[3:].strip().lower() == "mermaid":
                errs.append((n, "mermaid diagram: say it in prose instead"))
            fence = not fence
            continue
        if "{{" in line or "{%" in line:
            errs.append((n, "double braces break the site build: wrap the block in raw and endraw tags"))
        if fence:
            if re.search(r"[│┌└├─▼►]", s):
                errs.append((n, "ASCII diagram: say it in prose instead"))
            continue
        m = re.match(r"(#+)\s+(.*)", s)
        if m:
            if len(m[1]) <= 2:
                eyes = bool(EYES_ONLY.match(m[2]))
                if len(m[1]) == 2:
                    heads.append(m[2])
            if SYMBOLS.search(m[2]):
                errs.append((n, "symbol in a heading"))
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", s):
            if not re.match(r"[a-z]+:|#", target):
                if not (path.parent / unquote(target.split("#")[0])).exists():
                    errs.append((n, f"broken link: {target}"))
        if eyes or not s:
            continue
        if s.startswith("|"):
            errs.append((n, "table: turn it into sentences"))
            continue
        bullet = re.match(r"([-*+]|\d+\.)\s", s)
        words = len(s.split())
        total += words
        if bullet:
            bullet_words += words
            if line[:1] in " \t":
                errs.append((n, "nested bullet"))
        for code in re.findall(r"`([^`]+)`", s):
            if len(code) > 30 or re.search(r"[(){}\[\]=<>|;]", code):
                warns.append((n, f"inline code will sound bad: {code[:50]}"))
        plain = re.sub(r"`[^`]+`", "code", re.sub(r"\]\([^)]*\)", "]", s))
        if re.search(r"https?://", plain):
            errs.append((n, "bare link in the prose: move it to Sources"))
        for x in {m[0] for m in SYMBOLS.finditer(plain)}:
            errs.append((n, f"symbol read badly aloud: {x}"))
        for m in UNITS.finditer(plain):
            warns.append((n, f"write the unit out: {m[0]}"))
        m = POINTS.search(plain)
        if m:
            warns.append((n, f"points at hidden content: {m[0]}"))
        for sent in re.split(r"(?<=[.?!:])\s", plain):
            if len(sent.split()) > 45:
                warns.append((n, f"long sentence, {len(sent.split())} words"))
        prose.append(plain)
    if fence:
        errs.append((n, "code fence never closed"))
    share = round(100 * bullet_words / total) if total else 0
    if share > 30:
        errs.append((0, f"{share} percent of the words are in bullets, the limit is 30"))
    if not re.search(r"^# ", raw, re.M):
        errs.append((0, "no title line"))
    if full:
        pos = -1
        for want in SECTIONS:
            at = next((i for i, h in enumerate(heads) if h.lower().startswith(want.lower())), None)
            if at is None:
                errs.append((0, f'missing section "{want}"'))
            elif at < pos:
                errs.append((0, f'section "{want}" is out of order'))
            else:
                pos = at
        if total < 2000:
            errs.append((0, f"only {total} spoken words, the usual minimum is 2,500"))
        answers = len(re.findall(r"^\**Answer:", raw, re.M))
        if not 4 <= answers <= 8:
            errs.append((0, f'{answers} "Answer:" lines, expected 4 to 8'))
        if "http" not in raw.split("## Sources")[-1]:
            errs.append((0, "Sources has no links"))
    return errs, warns, total, share


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    full, summary = "--full" in sys.argv, "--summary" in sys.argv
    files = [Path(a).resolve() for a in args]
    if summary and not files:
        files = sorted(p for p in ROOT.rglob("*.md") if p.name not in SKIP
                       and not {".git", ".github", "listening", "_site"} & set(p.relative_to(ROOT).parts))
    if not files:
        sys.exit(__doc__)
    bad = 0
    for p in files:
        errs, warns, total, share = check(p, full)
        bad += bool(errs)
        name = p.relative_to(ROOT) if p.is_relative_to(ROOT) else p
        print(f"{'FAIL' if errs else 'PASS'}  {len(errs):3} errors {len(warns):3} warnings  {total:5} words  {share:3}% bullets  {name}")
        if not summary:
            for kind, items in (("ERROR", errs), ("WARN", warns)):
                for n, msg in items:
                    print(f"   {kind} line {n}: {msg}" if n else f"   {kind}: {msg}")
    print(f"{len(files) - bad} of {len(files)} pass")
    sys.exit(bool(bad) and not summary)


if __name__ == "__main__":
    main()
