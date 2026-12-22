"""Hide credentials before anything read from a 3D file is shown or saved.

Scripts, notes and custom properties are quoted in reports and written to the
facts JSON, so a key typed into one of them would travel with the report.
scrub() replaces such values with a marker that keeps only their length.

This is pattern matching and cannot be complete. It knows:
  * well-known key formats (sk-…, ghp_…, tsk_…, msy_…, AKIA…, JWT, PEM, …)
  * values given to a credential-like name (API_KEY = "…", "token": "…",
    --api-key …, ?token=…), Bearer/Basic headers, passwords inside URLs
  * long random-looking quoted strings
It misses, for example, a short key with an innocent name or one that is put
together from several pieces. When unsure it hides: a hidden harmless string
costs less than a leaked key.

Standard library only: blend_probe.py also imports it inside Blender.
"""

import re

MARK = "<가림: %d자>"
_MARKED = re.compile(r"<가림: \d+자>")

_FORMATS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|(?<![A-Za-z0-9])(?:"
    r"sk-[A-Za-z0-9_\-]{12,}|[srp]k_(?:live|test)_[A-Za-z0-9]{10,}"
    r"|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|glpat-[A-Za-z0-9_\-]{16,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{12,}|AIza[A-Za-z0-9_\-]{20,}|ya29\.[A-Za-z0-9_\-]{16,}"
    r"|(?:hf|r8|npm|tsk|msy|tcli)_[A-Za-z0-9_\-]{16,}|xox[a-z]-[A-Za-z0-9\-]{10,}"
    r"|SG\.[A-Za-z0-9_\-]{16,}(?:\.[A-Za-z0-9_\-]+)?"
    r"|eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}(?:\.[A-Za-z0-9_\-]*)?"
    r")")
_HEADER = re.compile(r"(?i)\b(?:bearer|basic)\s+([A-Za-z0-9_\-+/=.~:]{8,})")
_USERINFO = re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s/:@\"']*:([^\s/@\"']+)@")
_QUERY = re.compile(r"(?i)[?&][\w\-]*(?:key|token|secret|signature|sig|credential|password|auth)=([^&\s\"'\\#]+)")

# Names that hold a credential. The name must END with the word, so that
# SECRET_DOOR = "Secret_Door" or author = "…" stays readable.
_STRONG = (r"(?:api[ _\-]?key|access[ _\-]?key|secret[ _\-]?key|private[ _\-]?key|auth[ _\-]?key|"
           r"client[ _\-]?secret|secret|token|credentials?)")
_PASSWORD = r"(?:password|passwd|passphrase|pwd|비밀번호|암호)"
_NAME = r"(?P<name>[\w.\-]*?(?:(?P<pw>%s)|(?P<strong>%s)|(?P<weak>key|키)))(?:_?\d{1,2})?" % (_PASSWORD, _STRONG)
_AFTER_NAME = (r"(?:\\*[\"']\s*\]?\s*[:=,]"              # "api_key": …   ["API_KEY"] = …   get("API_KEY", …
               r"|[ \t]*:[ \t]*[A-Za-z_][\w.\[\]| ]{0,40}="    # API_KEY: str = …
               r"|\s*(?:=|:))\s*\(?\s*")
_QUOTED = re.compile(
    r"(?i)(?<![\w.\-])" + _NAME + _AFTER_NAME +
    r"[rbfu]{0,2}(?P<q>\\*(?:\"\"\"|'''|\"|'))(?P<value>(?:(?!(?P=q)).)*)", re.S)
_BARE = re.compile(
    r"(?i)(?<![\w.\-])(?:" + _NAME + r"\s*[=:]\s*|--?(?P<flag>[\w\-]*(?:key|token|secret|password))[ =]\s*)"
    r"(?P<value>[A-Za-z0-9_\-+/=.~!@#$%^&*]{8,})(?![\w(\[])")
_RANDOM = re.compile(r"(?<=[\"'])[A-Za-z0-9_\-+/=:]{32,}(?=\\*[\"'])")

_PLACEHOLDER = re.compile(
    r"(?i)^(?:your[\W_].*|<.*>|\{.*\}?|\$\{?\w+\}?|%\w*%?|[x*.\-_]+|(?:insert|enter|paste|replace)[\W_].*|none|null|true|false)$", re.S)
_VARIABLE = re.compile(r"^(?:[A-Z][A-Z0-9]*_[A-Z0-9_]*|[a-z_][a-z0-9_]*(?:\.[A-Za-z_]\w*)*)$")


_PLAIN_NAME = re.compile(r"^[a-z]+\d?(?:[_\-.][a-z]+\d?)+$")  # scene_key = "my_addon2_settings"


def _random_looking(value, length):
    return (len(value) >= length and not re.search(r"\s", value)
            and re.search(r"\d", value) and re.search(r"[A-Za-z]", value))


def _names_a_credential(value):
    """API_KEY or scene.my_api_key: a variable's name, not its content."""
    return bool(_VARIABLE.match(value) and re.search(r"(?i)(key|token|secret|password|credentials?)$", value))


def _spans(text):
    for m in _FORMATS.finditer(text):
        yield m.span()
    for m in _HEADER.finditer(text):  # "a basic rectangle" is prose, not a header
        if _random_looking(m.group(1), 8) and not _names_a_credential(m.group(1)):
            yield m.span(1)
    for rx in (_USERINFO, _QUERY):
        for m in rx.finditer(text):
            if not _PLACEHOLDER.match(m.group(1)) and not _names_a_credential(m.group(1)):
                yield m.span(1)
    for m in _QUOTED.finditer(text):
        value = m.group("value")
        if not value or _PLACEHOLDER.match(value) or _names_a_credential(value):
            continue
        if m.group("pw"):
            hide = len(value) <= 200
        elif m.group("strong"):
            hide = len(value) >= 6 and not re.search(r"\s", value.strip())
        else:
            hide = _random_looking(value, 16) and not _PLAIN_NAME.match(value)
        if hide:
            yield m.span("value")
    for m in _BARE.finditer(text):
        value = m.group("value")
        if _random_looking(value, 16 if m.group("weak") else 8) and not _PLACEHOLDER.match(value) \
                and not _names_a_credential(value):
            yield m.span("value")
    for m in _RANDOM.finditer(text):
        value = m.group(0)
        if re.search(r"[a-z]", value) and re.search(r"[A-Z]", value) and len(re.findall(r"\d", value)) >= 3:
            yield m.span()


def scrub(text):
    """(text with credentials replaced by a marker, how many were replaced)"""
    if len(text) < 6:
        return text, 0
    merged = []
    kept = [m.span() for m in _MARKED.finditer(text)]
    for start, end in sorted(_spans(text)):
        if any(start < b and a < end for a, b in kept):
            continue  # hidden in an earlier pass
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    for start, end in reversed(merged):
        text = text[:start] + MARK % (end - start) + text[end:]
    return text, len(merged)


def scrub_facts(facts):
    """Scrub every string in a facts dict, in place. Returns the same dict.

    facts["hidden_secrets"] lists where something was hidden: [{"where", "count"}].
    Running it again on a scrubbed dict changes nothing and keeps the list.
    """
    found = {}

    def walk(value, where):
        if isinstance(value, str):
            clean, count = scrub(value)
            if count:
                found[where] = found.get(where, 0) + count
            return clean
        if isinstance(value, dict):
            label = value.get("name")
            if where and isinstance(label, str) and label:
                where = "%s '%s'" % (where.split(" '")[0], scrub(label)[0][:60])
            for key in list(value):
                value[key] = walk(value[key], where or str(key))
            return value
        if isinstance(value, list):
            for index, item in enumerate(value):
                value[index] = walk(item, where)
            return value
        return value

    earlier = facts.pop("hidden_secrets", None) or []
    walk(facts, "")
    entries = earlier + [{"where": w, "count": n} for w, n in found.items()]
    if entries:
        facts["hidden_secrets"] = entries
    return facts
