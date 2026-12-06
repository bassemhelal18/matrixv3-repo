# -*- coding: utf-8 -*-
"""faselhd_player.py - قراءة صفحة مشغّل FaselHD (من غير تشغيل أي JavaScript).
Reads the FaselHD player page WITHOUT running its JavaScript.

The player page hides its quality buttons (<button data-url="...m3u8">) in
an obfuscated script of the common "string array" family:
  - one array of base64 strings,
  - a lookup function (index - OFFSET -> string),
  - small wrappers that call the lookup with shifted indexes,
  - a rotation loop that shifts the array until a checksum matches,
  - a final document.write('literal' + wrapper(..) + ...).
We find every piece by its SHAPE (not by names or numbers, which change),
rebuild the table in Python, and read the markup. If any piece is not found
the function returns '' and the caller logs it; nothing is ever executed.
Written fresh for V3 (the V2 file was only used to learn the idea).
"""
import ast
import base64
import math
import re
from html import unescape
from urllib.parse import urljoin, urlsplit

MAX_SCRIPT = 200000
STD_B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/='


class PlayerError(ValueError):
    """الصفحة مش على الشكل المعروف."""


def _js_string(raw):
    """نص JavaScript بين ' ' -> نص عادي (\\x20 و \\u و \\' ...)."""
    def esc(m):
        s = m.group(1)
        if s[0] in 'xu':
            return chr(int(s[1:], 16))
        return {'n': '\n', 't': '\t', 'r': '\r'}.get(s, s)
    return re.sub(r'\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)', esc, raw)


def _find_table(script):
    """الجدول: أكبر array من نصوص بين ' ' جوه دالة من غير معاملات."""
    best = []
    for m in re.finditer(r'\[((?:\s*\'(?:[^\'\\]|\\.)*\'\s*,?){8,})\]', script):
        items = [_js_string(x) for x in re.findall(r"'((?:[^'\\]|\\.)*)'", m.group(1))]
        if len(items) > len(best):
            best = items
    if not best:
        raise PlayerError('no string table')
    return best


def _find_alphabet(script):
    for m in re.finditer(r"'([A-Za-z0-9+/=]{65})'", script):
        if sorted(m.group(1)) == sorted(STD_B64):
            return m.group(1)
    raise PlayerError('no base64 alphabet')


def _find_lookup(script):
    """(اسم دالة البحث، الـ offset كتعبير). الدالة بتطرح offset من أول معامل."""
    m = re.search(r'(_0x\w+)=function\((_0x\w+),\s*_0x\w+\)\{\s*\2\s*=\s*\2\s*-\s*\(?([^;]+?)\)?;', script)
    if m:
        return m.group(1), m.group(3)
    m = re.search(r'function\s+(_0x\w+)\((_0x\w+),\s*_0x\w+\)\{[^}]{0,300}?\2\s*=\s*\2\s*-\s*\(?([^;]+?)\)?;', script)
    if m:
        return m.group(1), m.group(3)
    raise PlayerError('no lookup function')


class _Eval(object):
    """حاسبة صغيرة: أرقام + - * / ودوال parseInt والـ wrappers. أي حاجة تانية ترفض."""

    def __init__(self, funcs):
        self.funcs = funcs
        self.nodes = 0

    def run(self, text, names=None):
        tree = ast.parse(text.strip(), mode='eval')
        return self._v(tree.body, names or {}, 0)

    def _v(self, n, names, depth):
        self.nodes += 1
        if depth > 120 or self.nodes > 400000:
            raise PlayerError('expression too big')
        if isinstance(n, ast.Constant) and type(n.value) in (int, float, str):
            return n.value
        if isinstance(n, ast.Name) and n.id in names:
            return names[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = self._v(n.operand, names, depth + 1)
            if type(v) not in (int, float):
                raise PlayerError('bad unary')
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            a, b = self._v(n.left, names, depth + 1), self._v(n.right, names, depth + 1)
            if isinstance(n.op, ast.Add) and isinstance(a, str) and isinstance(b, str):
                return a + b
            if type(a) in (int, float) and type(b) in (int, float):
                if isinstance(n.op, ast.Add):
                    return a + b
                if isinstance(n.op, ast.Sub):
                    return a - b
                if isinstance(n.op, ast.Mult):
                    return a * b
                if isinstance(n.op, ast.Div):
                    return a / b
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in self.funcs and not n.keywords:
            return self.funcs[n.func.id](*[self._v(a, names, depth + 1) for a in n.args])
        raise PlayerError('unsupported expression')


def _parse_int(value):
    m = re.match(r'\s*([+-]?\d+)', str(value))
    return int(m.group(1)) if m else float('nan')


def _decode_script(script):
    table = _find_table(script)
    alphabet = _find_alphabet(script)
    lookup_name, offset_expr = _find_lookup(script)
    ev = _Eval({})
    offset = ev.run(offset_expr)
    trans = str.maketrans(alphabet, STD_B64)

    def lookup(index, key=None):
        i = int(index - offset)
        if not 0 <= i < len(table):
            raise PlayerError('index out of range')
        raw = table[i].translate(trans)
        return base64.b64decode(raw + '=' * (-len(raw) % 4)).decode('utf-8', 'replace')

    funcs = {lookup_name: lookup, 'parseInt': _parse_int}
    # wrappers: function NAME(a,b,c,d){return LOOKUP(EXPR_A,EXPR_B);}
    for m in re.finditer(r'function\s+(_0x\w+)\(([^)]*)\)\{return\s+(_0x\w+)\(([^;{}]*)\);\}', script):
        name, params, target, args = m.groups()
        if target not in funcs and target != lookup_name:
            continue
        plist = [x.strip() for x in params.split(',')]
        alist = _split_args(args)

        def wrapper(*given, plist=plist, alist=alist, target=target):
            names = dict(zip(plist, given))
            return funcs[target](*[_Eval(funcs).run(a, names) for a in alist])
        funcs[name] = wrapper

    # rotation: while(!![]){try{var X=EXPR;if(X===TARGET)break;else arr.push(arr.shift())}...}(TABLEFN,TARGET)
    rot = re.search(r'var\s+(_0x\w+)\s*=\s*(.+?);\s*if\s*\(\s*\1\s*===\s*(_0x\w+)\s*\)\s*break', script, re.S)
    tgt = re.search(r'\}\s*\(\s*_0x\w+\s*,\s*([^)]+?)\s*\)\s*\)\s*;', script)
    if not rot or not tgt:
        raise PlayerError('no rotation')
    expected = _Eval(funcs).run(tgt.group(1))
    for _ in range(len(table)):
        try:
            got = _Eval(funcs).run(rot.group(2))
            if math.isfinite(got) and abs(got - expected) < 1e-6:
                break
        except (PlayerError, ValueError, TypeError, IndexError, ZeroDivisionError, SyntaxError, OverflowError):
            pass
        table.append(table.pop(0))
    else:
        raise PlayerError('rotation did not settle')

    # الناتج: document[...]( chain ); أو var videoSrc = chain;  (chain = 'نص' + wrapper(..) + ...)
    script = script.strip()
    out = re.search(r'document\[[^\]]+\]\((.*?)\)\s*;\s*$', script, re.S)
    src = re.search(r'var\s+videoSrc\s*=\s*(.*?)\s*;\s*if\s*\(', script, re.S)
    if not out and not src:
        raise PlayerError('no generated markup')
    chain = (out or src).group(1)
    pieces = []
    for m in re.finditer(r"'((?:[^'\\]|\\.)*)'|(_0x\w+)\(([^()]*)\)", chain):
        if m.group(2):
            if m.group(2) not in funcs:
                raise PlayerError('unknown call')
            pieces.append(funcs[m.group(2)](*[_Eval(funcs).run(a) for a in _split_args(m.group(3))]))
        else:
            pieces.append(_js_string(m.group(1)))
    text = ''.join(pieces)
    return text if out else 'videoSrc="%s"' % text


def _split_args(text):
    """أرقام مفصولة بفواصل على المستوى الأول (من غير ما نقطع جوه أقواس)."""
    out, depth, cur = [], 0, ''
    for ch in text:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def markup(html):
    """الـ HTML المخفي (أزرار الجودة) من صفحة المشغّل، أو '' لو الشكل اتغير."""
    if not isinstance(html, str) or len(html) > 3000000:
        return ''
    for script in re.findall(r'<script\b[^>]*>(.*?)</script\s*>', html, re.I | re.S):
        if '_0x' not in script or ('document[' not in script and 'videoSrc' not in script) or len(script) > MAX_SCRIPT:
            continue
        try:
            return _decode_script(script)
        except (PlayerError, ValueError, TypeError, IndexError, KeyError, RecursionError,
                ZeroDivisionError, UnicodeError, OverflowError, SyntaxError):
            continue
    return ''


def streams(html, player_url):
    """[(رابط، جودة)] من صفحة المشغّل: الأزرار المخفية، وبعدها أي رابط مباشر ظاهر في النص.
    الترتيب: auto أول، وبعدها الأعلى جودة."""
    found = []
    hidden = markup(html)
    text = html + hidden
    for url in re.findall(r'videoSrc\s*=\s*["\']([^"\']+)["\']', hidden):
        found.append((url, 'auto'))
    for url, label in re.findall(r'data-url\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</button>', text, re.I | re.S):
        found.append((url, re.sub(r'<[^>]+>', '', label).strip() or 'auto'))
    for url in re.findall(r'''["']((?:https?:)?//[^"'\s\\]+\.(?:m3u8|mp4)[^"'\s\\]*)["']''', html):
        found.append((url.replace('\\/', '/'), 'auto'))
    out, seen = [], set()
    for url, label in found:
        url = urljoin(player_url, unescape(url.strip()))
        if urlsplit(url).scheme in ('http', 'https') and url not in seen:
            seen.add(url)
            out.append((url, label))

    def rank(item):
        q = re.search(r'(\d{3,4})', item[1])
        return (0, 0) if item[1].lower() == 'auto' else (1, -int(q.group(1))) if q else (2, 0)
    return sorted(out, key=rank)
