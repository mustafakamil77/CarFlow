"""Translation workflow without GNU gettext.

    python tools/i18n.py extract   # templates + Python -> locale/ar/LC_MESSAGES/django.po
    python tools/i18n.py compile   # .po -> .mo (commit both)
    python tools/i18n.py check     # list untranslated / fuzzy entries, exit 1 if any

Templates are converted with Django's own ``templatize`` (what makemessages
uses), so msgids match Django's runtime lookups exactly, including
``blocktranslate trimmed``, ``%%`` escaping and ``%(var)s`` placeholders.
Requires ``polib`` (requirements-dev.txt).
"""

import ast
import io
import os
import sys
import tokenize
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")

import django

django.setup()

import polib
from django.template import TemplateSyntaxError
from django.utils.translation.template import templatize

LANGUAGE = "ar"
PO_PATH = BASE_DIR / "locale" / LANGUAGE / "LC_MESSAGES" / "django.po"
SKIP_DIRS = {".venv", "venv", "node_modules", "staticfiles", "media", "locale", ".git", "__pycache__", "migrations", "tools"}
ARABIC_PLURALS = (
    "nplurals=6; plural=n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : "
    "n%100>=3 && n%100<=10 ? 3 : n%100>=11 && n%100<=99 ? 4 : 5;"
)

# keyword -> (index of msgctxt, index of msgid, index of msgid_plural)
KEYWORDS = {
    "_": (None, 0, None),
    "gettext": (None, 0, None),
    "gettext_lazy": (None, 0, None),
    "gettext_noop": (None, 0, None),
    "pgettext": (0, 1, None),
    "pgettext_lazy": (0, 1, None),
    "ngettext": (None, 0, 1),
    "ngettext_lazy": (None, 0, 1),
    "npgettext": (0, 1, 2),
    "npgettext_lazy": (0, 1, 2),
}


def iter_source_files():
    for root, dirs, files in os.walk(BASE_DIR):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            path = Path(root) / name
            if name.endswith(".html"):
                yield path, "html"
            elif name.endswith(".py") and not name.startswith("test") and name != "tests.py":
                yield path, "py"


def _literal(args, index):
    """The string value of argument ``index`` if it is only string literals."""
    if index is None or index >= len(args) or not args[index] or None in args[index]:
        return None
    return "".join(ast.literal_eval(s) for s in args[index])


def find_calls(code, source="?"):
    """Yield (msgctxt, msgid, msgid_plural, line) for gettext-style calls in
    Python-like code, reading only string-literal arguments."""
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError) as exc:
        print(f"warning: cannot scan {source}: {exc}", file=sys.stderr)
        return
    i = 0
    while i < len(tokens) - 1:
        tok = tokens[i]
        if tok.type == tokenize.NAME and tok.string in KEYWORDS and tokens[i + 1].string == "(":
            args, current, depth, j, ok = [], [], 1, i + 2, True
            while j < len(tokens) and depth:
                t = tokens[j]
                if t.string in "([{":
                    depth += 1
                    ok = False if depth > 1 else ok
                elif t.string in ")]}":
                    depth -= 1
                    if depth == 0:
                        break
                elif t.string == "," and depth == 1:
                    args.append(current)
                    current = []
                elif t.type == tokenize.STRING and depth == 1:
                    current.append(t.string)
                elif t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT):
                    current.append(None)  # not a pure literal
                j += 1
            args.append(current)
            ctx_i, id_i, pl_i = KEYWORDS[tok.string]
            msgid = _literal(args, id_i)
            if msgid:
                yield _literal(args, ctx_i), msgid, _literal(args, pl_i), tok.start[0]
            i = j
        i += 1


def extract():
    found = {}
    for path, kind in iter_source_files():
        text = path.read_text(encoding="utf-8")
        if kind == "html":
            if "trans" not in text and "_(" not in text:
                continue
            try:
                code = templatize(text, origin=str(path))
                # templatize keeps the template's indentation, which is not
                # valid Python; drop it (line numbers stay the same).
                code = "\n".join(line.lstrip() for line in code.splitlines())
            except TemplateSyntaxError as exc:
                print(f"skip {path}: {exc}", file=sys.stderr)
                continue
        else:
            code = text
        rel = path.relative_to(BASE_DIR).as_posix()
        for ctx, msgid, plural, line in find_calls(code, rel):
            key = (ctx, msgid)
            entry = found.setdefault(key, {"plural": plural, "refs": []})
            entry["plural"] = entry["plural"] or plural
            entry["refs"].append((rel, str(line)))

    po = polib.pofile(str(PO_PATH)) if PO_PATH.exists() else polib.POFile()
    po.metadata = {
        "Project-Id-Version": "CarFlow",
        "Language": LANGUAGE,
        "MIME-Version": "1.0",
        "Content-Type": "text/plain; charset=UTF-8",
        "Content-Transfer-Encoding": "8bit",
        "Plural-Forms": ARABIC_PLURALS,
    }
    existing = {(e.msgctxt, e.msgid): e for e in po if not e.obsolete}
    new_po = polib.POFile(wrapwidth=0)
    new_po.metadata = po.metadata
    added = 0
    for (ctx, msgid), info in sorted(found.items(), key=lambda kv: (kv[0][1].lower(), kv[0][0] or "")):
        old = existing.get((ctx, msgid))
        entry = polib.POEntry(msgctxt=ctx, msgid=msgid, occurrences=info["refs"])
        if info["plural"]:
            entry.msgid_plural = info["plural"]
            entry.msgstr_plural = (old.msgstr_plural if old and old.msgstr_plural else {n: "" for n in range(6)})
        else:
            entry.msgstr = old.msgstr if old else ""
        if old is None:
            added += 1
        if "%(" in msgid or "%s" in msgid:
            entry.flags.append("python-format")
        new_po.append(entry)
    PO_PATH.parent.mkdir(parents=True, exist_ok=True)
    # LF endings on every OS, so CI can diff against the committed catalog.
    PO_PATH.write_bytes((str(new_po).rstrip("\n") + "\n").encode("utf-8"))
    removed = len(set(existing) - set(found))
    print(f"{len(found)} messages ({added} new, {removed} removed) -> {PO_PATH.relative_to(BASE_DIR)}")


def compile_():
    po = polib.pofile(str(PO_PATH))
    mo_path = PO_PATH.with_suffix(".mo")
    po.save_as_mofile(str(mo_path))
    print(f"compiled {len(po.translated_entries())} translations -> {mo_path.relative_to(BASE_DIR)}")


def untranslated():
    po = polib.pofile(str(PO_PATH))
    missing = []
    for e in po:
        if e.obsolete:
            continue
        if e.msgid_plural:
            if not all(e.msgstr_plural.get(n) for n in range(6)):
                missing.append(e)
        elif not e.msgstr or "fuzzy" in e.flags:
            missing.append(e)
    return missing


def check():
    missing = untranslated()
    for e in missing:
        print(f"untranslated: {e.msgid!r} ({e.occurrences[0][0] if e.occurrences else '?'})")
    print(f"{len(missing)} untranslated")
    return 1 if missing else 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "extract":
        extract()
    elif command == "compile":
        compile_()
    elif command == "check":
        sys.exit(check())
    else:
        print(__doc__)
        sys.exit(2)
