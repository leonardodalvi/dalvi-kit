"""Check the [[wikilinks]] of Markdown notes: each must resolve inside the vault,
and none may point into a git-ignored (private) path.

Resolution follows Obsidian: a link with a folder ("a/b/note") is a path from
the vault root, ".md" optional; a bare name ("note") matches any file with that
name. "#heading", "^block" and "|alias" parts are ignored, and so are links
inside code and comments. Matching is case-insensitive, as on macOS and Windows.

Usage: python3 -I check_wikilinks.py --root <vault> <note.md> [<note.md> ...]
Prints one line per problem: unresolved, private (target is git-ignored) or
ambiguous (a bare name with several matches, a warning). Exit 1 when any link
is unresolved or private, 0 otherwise. Standard library only.
"""
import argparse
import os
import re
import subprocess
import sys

SKIP_DIRS = {".git", ".obsidian", ".trash", "node_modules", "__pycache__"}
LINK = re.compile(r"!?\[\[([^\]\n]+?)\]\]")
FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.M | re.S)
INLINE = re.compile(r"`[^`\n]+`")
COMMENT = re.compile(r"<!--.*?-->|%%.*?%%", re.S)  # HTML and Obsidian comments don't render


def index_vault(root):
    by_path, by_name = {}, {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), root).replace(os.sep, "/")
            keys = [rel.lower()]
            names = [fn.lower()]
            if fn.lower().endswith(".md"):
                keys.append(rel[:-3].lower())
                names.append(fn[:-3].lower())
            for k in keys:
                by_path.setdefault(k, rel)
            for n in names:
                by_name.setdefault(n, []).append(rel)
    return by_path, by_name


def targets(text):
    blank = lambda m: "\n" * m.group(0).count("\n")
    text = FENCE.sub(blank, text)
    text = COMMENT.sub(blank, text)
    text = INLINE.sub(lambda m: " " * len(m.group(0)), text)
    for lineno, line in enumerate(text.split("\n"), 1):
        for m in LINK.finditer(line):
            raw = m.group(1)
            target = re.split(r"(?<!\\)\||\\\|", raw, maxsplit=1)[0]
            target = re.split(r"[#^]", target, maxsplit=1)[0].strip().rstrip("\\").strip()
            if target:
                yield lineno, target


def resolve(target, by_path, by_name):
    t = target.replace("\\", "/").lstrip("/").lower()
    if "/" in t:
        hit = by_path.get(t)
        return [hit] if hit else []
    return sorted(set(by_name.get(t, [])))


def git_ignored(root, paths):
    if not paths:
        return set()
    try:
        res = subprocess.run(["git", "-C", root, "check-ignore", "--stdin", "-z"],
                             input="\0".join(paths).encode("utf-8"), capture_output=True)
    except FileNotFoundError:
        print("warning: git not found, private-path check skipped", file=sys.stderr)
        return set()
    if res.returncode not in (0, 1):
        print("warning: not a git repository, private-path check skipped", file=sys.stderr)
        return set()
    return {p for p in res.stdout.decode("utf-8", "replace").split("\0") if p}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", required=True)
    ap.add_argument("notes", nargs="+")
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    by_path, by_name = index_vault(root)

    found = []  # (note, line, target, matches)
    for note in args.notes:
        with open(note, encoding="utf-8", errors="replace") as f:
            for lineno, target in targets(f.read()):
                found.append((note, lineno, target, resolve(target, by_path, by_name)))

    ignored = git_ignored(root, sorted({p for *_, matches in found for p in matches}))
    errors = 0
    for note, lineno, target, matches in found:
        where = f"{note}:{lineno}"
        if not matches:
            print(f"unresolved  {where}  [[{target}]]")
            errors += 1
            continue
        private = [p for p in matches if p in ignored]
        if private:
            print(f"private     {where}  [[{target}]] -> {', '.join(private)} (git-ignored)")
            errors += 1
        elif len(matches) > 1:
            print(f"ambiguous   {where}  [[{target}]] -> {', '.join(matches)} (use the full path)")
    total = len(found)
    print(f"{total} links checked, {errors} problem(s)", file=sys.stderr)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
