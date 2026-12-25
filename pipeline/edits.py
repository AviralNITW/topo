"""What an edit to a code file means, for changes.py: whether it is only comments, and which names it changes.

Not a script. Both answers come from reading the text, not from a parser, and both give way to the
wider answer when they can't tell: a line that may be code counts as code, and an edit that no
definition holds changes the whole file.

- comment_lines(text, ext): the lines that are only a comment or blank. A line inside a string is
  code, and so is a comment that a tool acts on (//go:embed, a PHP annotation).
- Outline(text, ext): the definitions of a file, by indentation: functions, types and constants at the
  top level and the members of a type. changed_names() says which of them an edit changes, and which
  others in the file use those.
"""
import re

FAMILY = {e: f for f, exts in {
    "js": "js jsx ts tsx mjs cjs", "py": "py", "go": "go", "java": "java", "kt": "kt kts", "cs": "cs",
    "swift": "swift", "rs": "rs", "php": "php", "rb": "rb", "c": "c h cc cpp cxx hpp hh"}.items() for e in exts.split()}

# Comments and strings, in the order they are tried at each place. An unclosed one runs to the end of its
# line or of the file, so no input is read twice.
SLASH, BLOCK = r"(?P<c>//[^\n]*)", r"(?P<b>/\*.*?(?:\*/|\Z))"
ONE_LINE = r""""(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?"""
MANY_LINES = r""""(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?"""
TRIPLE = r'""".*?(?:"""|\Z)'
TOKENS = {f: re.compile("|".join(parts), re.S) for f, parts in {
    "js": (SLASH, BLOCK, ONE_LINE, r"(?P<t>[`{}])"),
    "py": (r"(?P<c>\#[^\n]*)", TRIPLE, r"'''.*?(?:'''|\Z)", ONE_LINE),
    "go": (SLASH, BLOCK, ONE_LINE, r"`[^`]*`?"),
    "java": (SLASH, BLOCK, TRIPLE, ONE_LINE),
    "kt": (SLASH, BLOCK, TRIPLE, ONE_LINE),
    "cs": (SLASH, BLOCK, TRIPLE, r'(?:@\$?|\$@)"(?:""|[^"])*"?', ONE_LINE),
    "swift": (SLASH, BLOCK, TRIPLE, ONE_LINE),
    "rs": (SLASH, BLOCK, r'\br(?P<h>\#*)".*?(?:"(?P=h)|\Z)', r'"(?:\\.|[^"\\])*"?', r"'(?:\\.|[^'\\\n])'"),
    "php": (SLASH, r"(?P<d>\#(?!\[)[^\n]*)", BLOCK, r"<<<[ \t]*['\"]?(?P<h>\w+)['\"]?\n.*?(?:\n[ \t]*(?P=h)\b|\Z)", MANY_LINES),
    "rb": (r"(?P<c>\#[^\n]*)", r"<<[~-]?['\"`]?(?P<h>[A-Z]\w*)['\"`]?.*?(?:\n[ \t]*(?P=h)\b|\Z)", MANY_LINES),
    "c": (SLASH, BLOCK, r'\bR"(?P<h>[^()\\\s]{0,16})\(.*?(?:\)(?P=h)"|\Z)', ONE_LINE)}.items()}
# comments that something acts on: build tags, a file's encoding, JSX and type settings, cgo's exports
ACTS = re.compile(r"//go:|//\s*\+build|//export\s|///\s*<|\#!|\#.*coding[:=]|\#\s*\w+_\w+:\s*true|/[/*]+\s*@(?:jsx|ts-|flow)")
WORD = re.compile(r"[A-Za-z_$][\w$]*")
AS = re.compile(r"\b([A-Za-z_$][\w$]*)\s+as\s+([A-Za-z_$][\w$]*)")


def words_of(text):
    return {w.lstrip("$") for w in WORD.findall(text)} - {""}   # PHP's $total is also ->total


def family(path):
    return FAMILY.get(path.rsplit(".", 1)[-1].lower()) if "." in path else None


TEMPLATE = re.compile(r"(?:\\.|\$(?!\{)|[^`\\$])*(`|\$\{|\\?\Z)", re.S)
# code inside a string: ${x}, #{x}, {x}, $x and Swift's \(x)
INSIDE = re.compile(r"\{[^{}\n]{0,300}\}|\$\w+|\\\([^()\n]{0,300}(?:\([^()\n]{0,300}\)[^()\n]{0,300}){0,9}\)")


def tokens(text, lang):
    """(start, end, whether it is a comment) of each comment and string. The code in a JavaScript template
    is left out of its string, whatever templates that code holds."""
    if lang == "js":
        at, depth, open_ = 0, 0, []   # open_: how deep in braces each ${ was
        while m := TOKENS[lang].search(text, at):
            at, brace = m.end(), m.group("t")
            if brace == "{":
                depth += 1
            elif brace == "`" or brace == "}" and open_ and open_[-1] == depth:
                if brace == "}":
                    open_.pop()
                end = TEMPLATE.match(text, at)
                at = end.end()
                if end.group(1) == "${":
                    open_.append(depth)
                yield m.start(), at, False
            elif brace:
                depth -= 1
            else:
                yield m.start(), at, m.group("c") is not None or m.group("b") is not None
        return
    for m in TOKENS[lang].finditer(text):
        kinds = m.groupdict()
        yield m.start(), m.end(), any(kinds.get(k) is not None for k in "cbd")


def comment_lines(text, lang):
    """The numbers of the lines that hold only a comment, or nothing, outside every string"""
    if lang == "go" and re.search(r'^import\s+"C"', text, re.M):
        return set()   # the comment above it is C code
    lines = text.split("\n")
    at, starts = 0, []
    for line in lines:
        starts.append(at)
        at += len(line) + 1
    quiet, taken, i = set(), set(), 0
    for a, b, comment in tokens(text, lang):
        while i + 1 < len(starts) and starts[i + 1] <= a:
            i += 1
        first = last = i
        while last + 1 < len(starts) and starts[last + 1] < b:
            last += 1
        if first == last and not comment:
            continue
        span = range(first, last + 1)
        before, after = text[starts[first]:a].strip(), text[b:starts[last] + len(lines[last])].strip()
        alone = not before and not after or (lang == "js" and before == "{" and after == "}")
        body = text[a:b]
        if comment and alone and not ACTS.match(body) and not (lang == "php" and re.search(r"@[A-Z]", body)):
            quiet.update(span)
        else:
            taken.update(span)
    quiet.update(n for n, line in enumerate(lines) if not line.strip() and n not in taken)
    return {n + 1 for n in quiet - taken}


def patch_lines(patch):
    """[(removed {line: text}, added {line: text})] of each hunk in one file's -U0 patch"""
    out, old, new = [], 0, 0
    for line in patch.split("\n"):
        m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if m:
            old, new = int(m.group(1)), int(m.group(2))
            out.append(({}, {}))
        elif out and line[:1] == "-":
            out[-1][0][old] = line[1:]
            old += 1
        elif out and line[:1] == "+":
            out[-1][1][new] = line[1:]
            new += 1
    return out


def looks_quiet(line):
    s = line.strip()
    return not s or s.startswith(("//", "/*", "*", "#", "{/*"))


def only_comments(hunks, lang, before, after):
    """For each hunk, whether it changes only comments and blank lines. before() and after() read the file's
    text on each side, and are called only when a hunk looks like it."""
    look = [bool(lang) and all(map(looks_quiet, [*gone.values(), *come.values()])) for gone, come in hunks]
    if not any(look):
        return look
    old, new = before(), after()
    if old is None or new is None:
        return [False] * len(hunks)
    was, now = comment_lines(old, lang), comment_lines(new, lang)
    return [ok and was.issuperset(gone) and now.issuperset(come) for ok, (gone, come) in zip(look, hunks)]


MODS = r"(?:(?:export|default|declare|public|private|protected|internal|fileprivate|static|abstract|final|sealed|open|" \
       r"override|async|readonly|partial|data|inline|virtual|const|unsafe|extern|pub(?:\([^)\n]*\))?)\s+)*"
HOLDER = re.compile(MODS + r"(?:enum\s+)?(?:class|interface|struct|enum|trait|protocol|extension|object|record|module|namespace|"
                    r"companion\s+object|impl(?:<[^{\n]*?>)?(?:\s+[\w:<>, ]+\s+for)?)\b\s*(?P<n>[A-Za-z_$][\w$]*)?")
KEYWORD = re.compile(MODS + r"(?:function\*?|def|func|fun|fn|const|let|var|val|type|typealias|static(?=\s+(?:mut\s+)?[A-Z_]+\s*:))\s+"
                     r"(?:\([^)\n]*\)\s*)?(?:<[^>\n]*>\s*)?(?:mut\s+|self\.|&\s*)?(?P<n>[A-Za-z_$][\w$]*)")
MEMBER = re.compile(r"(?P<n>[A-Za-z_$][\w$]*)[?!]?\s*(?:<[^()]*>)?\s*$")   # what is in front of the first "("
FIELD = re.compile(r"(?:[\w<>\[\].?]+\s+)*(?P<n>[A-Za-z_$][\w$]*)[?!]?\s*(?:[:=;,{]|$)")
ASSIGNED = re.compile(r"(?P<n>[A-Za-z_]\w*)\s*(?::[^=\n]+)?=(?!=)")
IMPORT = re.compile(r"(?:import|from|use|using|require|require_once|include|\#\s*include|package)\b"
                    r"|(?:export\s+)?(?:const|let|var)\s*[\[{]|export\s*[{*]")   # and names taken out of a module, or passed on
MARKS = re.compile(r"(?:(?:@[\w.:]+(?:\([^()]*\))?|\#?\[[^\]]*\])\s*)+")   # @Get("/x") or [HttpGet]
BUILDS = {"constructor", "init", "initialize", "__construct", "new"}
NOT_NAMES = {"if", "for", "while", "switch", "catch", "return", "else", "do", "try", "with", "match", "foreach", "lock", "new", "throw"}


class Outline:
    """A file's definitions by indentation: `of[n]` is what holds line n (0 is the first), as (kind, name, first
    line). The kinds are a name (a function, constant or member), a holder (a type or a namespace, with members
    of its own), an import, and loose code that runs when the file is read."""

    def __init__(self, text, lang):
        self.raw, self.lang, self.quiet = text.split("\n"), lang, comment_lines(text, lang)
        parts, used, end = [], [], 0
        for a, b, comment in tokens(text, lang):
            parts += [text[end:a], re.sub(r"[^\n]", " ", text[a:b])]
            used += [text[end:a], " " + "\n".join("" if comment else " ".join(INSIDE.findall(line)) for line in text[a:b].split("\n")) + " "]
            end = b
        self.code = "".join([*parts, text[end:]]).split("\n")
        self.used = "".join([*used, text[end:]]).split("\n")   # the code with what its strings hold of it
        self.of, self.members = [None] * len(self.code), {}   # members: {type: the names in it}
        open_, mark = [], None   # what is around this line, outermost first, as (indent, what); the annotation above it
        for n, line in enumerate(self.code):
            s = line.strip()
            if not s:
                self.of[n] = open_[-1][1] if open_ and not ACTS.match(self.raw[n].strip()) else None
                continue
            line = line.expandtabs(4)
            indent = len(line) - len(line.lstrip())
            while open_ and open_[-1][0] > indent:
                open_.pop()
            same = open_[-1][1] if open_ and open_[-1][0] == indent else None
            if same and (s[0] in ")]}{" and not MARKS.match(s) or re.match(r"(?:end|else|elsif|except|finally|rescue|ensure|catch|where)\b|(?:public|private|protected)\s*:$", s)):
                self.of[n] = same    # it closes, opens or goes on with what started at this indentation
                continue
            if same:
                open_.pop()
            around = open_[-1][1] if open_ else None
            if around and around[0] != "holder":
                self.of[n] = around   # inside a function, an import or loose code: part of it
                open_.append((indent, around))
                continue
            marks = MARKS.match(s) if s[0] == "@" or lang in ("cs", "rs", "php") else None
            rest = s[marks.end():] if marks else s
            if marks and (not rest or rest[0] == "(" and (s.count("(") > s.count(")") or s[-1] != "{")):
                mark = n if mark is None else mark   # it belongs to the definition under it
                open_.append((indent, ("loose", None, n)))
                continue
            what = self.kind(rest[:200], n, around)
            if around and around[1] and what[1]:
                self.members.setdefault(around[1], set()).add(what[1])
            for i in range(n if mark is None else mark, n + 1):
                self.of[i] = what
            mark = None
            open_.append((indent, what))

    def kind(self, s, n, around):
        if not around and IMPORT.match(s):
            return "import", None, n
        if self.lang == "go" and re.match(r"(?:var|const|type)\s*\(", s):
            return "holder", None, n
        if self.lang == "py" and not around and s.startswith("if __name__"):
            return "name", "__main__", n
        m = HOLDER.match(s)
        if m and s[m.end():m.end() + 1] not in ("(", ":", "?", "=") or m and m.group("n"):   # not a member called `type`, say
            return "holder", m.group("n") or (around[1] if around else None), n
        if around and re.match(r"(?:public|private|protected)\b[\w\s]*:$", s):
            return "holder", around[1], n    # C++: the members under it are the type's
        m = KEYWORD.match(s) if self.lang not in ("c", "java", "cs") else None   # there a type comes before the name
        if not m and around:
            front = s.split("(")[0]
            m = WORD.match(s) if self.lang == "go" else MEMBER.search(front) if "(" in s and "=" not in front else FIELD.match(s)
        elif not m and self.lang in ("py", "rb"):
            m = ASSIGNED.match(s)
        elif not m and self.lang in ("c", "java", "cs"):
            m = re.match(r"(?:[\w:<>,*&\[\]]+\s+)+[*&]*(?P<n>\w+)\s*\(", s)
        name = (m.groupdict().get("n") or m.group(0)).lstrip("$") if m else None
        if not name or name in NOT_NAMES:
            return "loose", None, n
        if around and around[1] and (name in BUILDS or name == around[1] or name.startswith("__")):
            name = around[1]   # a constructor, or a method the language calls: whoever names the type uses it
        if not around and re.match(r"export\s+default\b", s):
            return "loose", None, n    # imported under any name
        return "name", name, n


RUN = "__main__"   # stands for what the file does when it is run or loaded


def names_in(outline, lines, new=False):
    """The names that hold these lines, or None when the whole file is changed. new: they were only added,
    so a statement that starts among them is new code, which only who runs the file can notice."""
    names = set()
    for n in lines:
        if n > len(outline.of) or n in outline.quiet or not outline.raw[n - 1].strip():
            continue
        what = outline.of[n - 1]
        if new and what and what[0] == "loose" and what[2] + 1 in lines:
            names.add(RUN)
            continue
        if not what or what[0] == "loose" or what[0] == "holder" and not what[1]:
            return None
        if what[0] != "import":
            names.add(what[1])
    return names


def imported(outline, lines):
    """The lines among these that are in an import, with the import's first line"""
    return [(n, outline.of[n - 1][2]) for n in lines if n <= len(outline.of) and outline.of[n - 1] and outline.of[n - 1][0] == "import"]


def changed_names(hunks, lang, old, new):
    """The names these hunks change in a file, with every definition in it that uses one of them; None when
    that can't be told, so everything that uses the file may depend on it."""
    was, now, names, taken = Outline(old, lang), Outline(new, lang), set(), set()
    for gone, come in hunks:
        sides = names_in(was, gone), names_in(now, come, not gone)
        if None in sides:
            return None
        names |= sides[0] | sides[1]
        rows = imported(was, gone), imported(now, come)
        if any(rows):
            text = [" ".join(o.raw[n - 1] for n, _ in r) for o, r in zip((was, now), rows)]
            if all(rows) and lang in ("c", "cs"):
                return None    # an include or a using doesn't say which names it brings
            source = {"js": r"""["'][^"'\n]*["']""", "py": r"\bfrom\s+(\S+)\s+import"}.get(lang, r"[^\n]+")
            quoted = [re.findall(source, t) for t in text]
            bare = [words_of(" ".join(o.code[n - 1] for n, _ in r)) for o, r in zip((was, now), rows)]
            words = bare if any(bare) else [words_of(t) for t in text]   # Go names only the package's path
            if all(rows) and (quoted[0] != quoted[1] or words[0] == words[1]):   # the same names from somewhere else
                for o, r in zip((was, now), rows):
                    for n, first in r:
                        taken |= words_of(" ".join((o.code if any(bare) else o.raw)[first:n]))
            else:
                taken |= words[0] ^ words[1]
    names |= taken
    names -= {"import", "from", "type", "as", "use", "using", "require", "include", "const", "let", "var", "export"}
    users = {}   # word: the definitions with it in their lines, and the names it is passed on as
    for o in (was, now):
        for name, inside in o.members.items():
            users.setdefault(name, set()).update(inside)   # a type's constructor or base changes what its members do
        for n, what in enumerate(o.of):
            if what and what[0] in ("name", "loose"):
                for w in words_of(o.used[n]):
                    users.setdefault(w, set()).add(what[1] or RUN)
    outside = set()   # names that are imported as anything
    for text in (old, new):
        for a, b in AS.findall(text):
            users.setdefault(a, set()).add(b)
        outside.update(re.findall(r"^[ \t]*(?:export\s+default|module\.exports\s*=)\s+([A-Za-z_$][\w$]*)", text, re.M))
    todo = list(names)
    while todo:
        more = users.get(todo.pop(), set()) - names
        names |= more
        todo += more
    if names & (outside | {"default"}):
        return None
    if lang == "js":   # what a JavaScript file imports stays inside it, unless it defines or exports that name too
        names -= taken - {w for o in (was, now) for n, what in enumerate(o.of) if what
                          for w in ([what[1]] if what[0] != "import" else words_of(o.code[n]) if not o.code[what[2]].startswith("import") else [])}
    return names


def runs(text, path):
    """Whether a piece of code or configuration names a file itself, to run or read it, not to import names from it"""
    name = path.rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0]
    for line in text.split("\n"):
        if re.match(r"\s*import\s*[\"']", line):   # an import that takes no name
            if re.search(rf"\b{re.escape(stem)}\b", line):
                return True
        elif name in line and not re.search(r"\bfrom\s*[\"']|\brequire\s*\(|\bimport\s*\(", line):
            return True
    return False


def mentions(text, names, whole=""):
    """Whether a piece of code uses one of the names, or what its file (`whole`) calls one of them"""
    words = words_of(text)
    return not names.isdisjoint(words) or any(a in names and b in words for a, b in AS.findall(whole))
