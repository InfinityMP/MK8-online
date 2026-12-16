"""Static variables a translation unit's functions reach from given roots (for making translation multi-threaded).

    clang -E <flags> runtime/nvn/vulkan/exec.c -o exec.i
    python3 tools/static_reach.py exec.i --own exec.c --own .inc --root exec_list [--tsv out.tsv]

Reads the preprocessed unit, keeps the code that came from the files named by --own (suffix match on the line
markers' paths), and finds function definitions, file-scope variables (static or not, extern excluded) and
function-scope statics. A function reaches the functions and variables its body names; reachability follows names
only (no function pointers, no shadowing analysis: a local that shares a global's name counts as a use). Prints one
row per reached variable: name, scope, declaring file:line, declaration, and the reached functions using it.
"""
import argparse
import re
import sys

TOKEN = re.compile(r'''\s+|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[A-Za-z_]\w*|0[xX][0-9a-fA-F.pP+-]+\w*|\d[\w.]*(?:[eE][+-]\d+)?\w*|->|\+\+|--|<<=|>>=|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^]=|\.\.\.|.''', re.S)
MARKER = re.compile(r'^# (\d+) "([^"]*)"')
KEYWORDS = set('''auto break case char const continue default do double else enum extern float for goto if inline int long
register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while _Bool bool
_Thread_local __thread _Atomic __attribute__ __extension__ __restrict __inline __inline__ __asm__ asm typeof __typeof__
_Alignas _Static_assert _Noreturn __volatile__ __builtin_va_list'''.split())


def tokens(path, own):
    """(text, file, line) for every token of the code from the --own files."""
    out = []
    file, line, keep = '', 0, False
    with open(path, encoding='utf-8', errors='replace') as f:
        for raw in f:
            m = MARKER.match(raw)
            if m:
                line, file = int(m.group(1)), m.group(2)
                keep = any(file.endswith(o) for o in own)
                continue
            if raw.startswith('#'):
                line += 1
                continue
            if keep:
                for t in TOKEN.findall(raw):
                    if not t.isspace(): out.append((t, file.rsplit('/', 1)[-1], line))
            line += 1
    return out


def skip_group(toks, i):
    """index after the bracket group opening at i"""
    pairs = {'(': ')', '[': ']', '{': '}'}
    stack = [pairs[toks[i][0]]]
    i += 1
    while stack and i < len(toks):
        t = toks[i][0]
        if t in pairs: stack.append(pairs[t])
        elif t == stack[-1]: stack.pop()
        i += 1
    return i


def declared_names(stmt):
    """names declared by one declaration statement (tokens up to ';', brace groups already dropped)"""
    names, part, depth = [], [], 0
    for t in stmt + [(',', '', 0)]:
        s = t[0]
        if s in '([': depth += 1
        elif s in ')]': depth -= 1
        if s == ',' and depth == 0:
            # the declarator's name: the last identifier before '=' / '[' at depth 0 (or inside '(*name)')
            head, d, func = [], 0, False
            for n, u in enumerate(part):
                if u[0] == '=' and d == 0: break
                if u[0] == '(' and d == 0 and not (n + 1 < len(part) and part[n + 1][0] == '*'):
                    func = n > 0 and re.match(r'[A-Za-z_]\w*$', part[n - 1][0]) is not None
                    if func: break
                if u[0] in '([': d += 1
                elif u[0] in ')]': d -= 1
                if u[0] == '[' and d == 1: break
                head.append(u)
            idents = [u for u in head if re.match(r'[A-Za-z_]\w*$', u[0]) and u[0] not in KEYWORDS]
            # skip attribute arguments: identifiers inside __attribute__((...)) were dropped by the caller
            if idents and not func: names.append(idents[-1])
            part = []
        else:
            part.append(t)
    return names


def parse(toks):
    funcs, file_vars, local_statics = {}, {}, {}
    i, stmt = 0, []
    while i < len(toks):
        t = toks[i][0]
        if t in ('__attribute__', '__asm__', 'asm') and i + 1 < len(toks) and toks[i + 1][0] == '(':
            i = skip_group(toks, i + 1); continue
        if t == '{':
            texts = [s[0] for s in stmt]
            is_func = (texts and texts[-1] == ')' and 'typedef' not in texts and '=' not in texts and
                       texts[0] not in ('struct', 'union', 'enum') or (texts and texts[-1] == ')' and texts[0] == 'static' and '=' not in texts))
            if is_func and 'typedef' not in texts:
                # name: the identifier before the parameter list's '('
                d, k = 0, len(stmt) - 1
                while k >= 0:
                    if stmt[k][0] == ')': d += 1
                    elif stmt[k][0] == '(':
                        d -= 1
                        if d == 0: break
                    k -= 1
                name = stmt[k - 1] if k > 0 else None
                end = skip_group(toks, i)
                if name and re.match(r'[A-Za-z_]\w*$', name[0]):
                    funcs[name[0]] = (name[1], name[2], toks[i:end])
                stmt, i = [], end
                continue
            i = skip_group(toks, i)  # (struct body / initializer: not part of the names)
            stmt.append(('{}', '', 0))
            continue
        if t == ';':
            texts = [s[0] for s in stmt]
            if texts and 'typedef' not in texts and 'extern' not in texts and texts[0] != '_Static_assert':
                # a prototype declares a function: NAME ( ... ) with no '=' before it
                for n in declared_names(stmt):
                    idx = stmt.index(n)
                    if idx + 1 < len(stmt) and stmt[idx + 1][0] == '(' and '=' not in texts[:idx]:
                        continue
                    file_vars[n[0]] = (n[1], n[2], ' '.join(texts)[:140])
            stmt, i = [], i + 1
            continue
        stmt.append(toks[i])
        i += 1
    for fname, (_, _, body) in funcs.items():
        j = 0
        while j < len(body):
            if body[j][0] == 'static' and (j == 0 or body[j - 1][0] in ('{', '}', ';', ')', '__extension__')):
                k, st = j, []
                while k < len(body) and body[k][0] != ';':
                    if body[k][0] in ('{', '(') and (body[k][0] == '{' or (body[k - 1][0] in ('__attribute__',))):
                        e = skip_group(body, k); st.append(('{}', '', 0)); k = e; continue
                    st.append(body[k]); k += 1
                texts = [s[0] for s in st]
                for n in declared_names(st):
                    local_statics[f'{fname}::{n[0]}'] = (n[1], n[2], ' '.join(texts)[:140], fname, n[0])
                j = k
            j += 1
    return funcs, file_vars, local_statics


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('preprocessed')
    ap.add_argument('--own', action='append', required=True)
    ap.add_argument('--root', action='append', required=True)
    ap.add_argument('--tsv')
    args = ap.parse_args(argv)
    funcs, file_vars, local_statics = parse(tokens(args.preprocessed, args.own))
    names = {f: {t[0] for t in body if re.match(r'[A-Za-z_]\w*$', t[0])} for f, (_, _, body) in funcs.items()}
    reached, todo = set(), [r for r in args.root if r in funcs]
    while todo:
        f = todo.pop()
        if f in reached: continue
        reached.add(f)
        todo.extend(n for n in names[f] if n in funcs and n not in reached)
    rows = []
    for v, (file, line, decl) in file_vars.items():
        users = sorted(f for f in reached if v in names[f])
        if users: rows.append((v, 'file', f'{file}:{line}', decl, users))
    for key, (file, line, decl, fname, v) in local_statics.items():
        if fname in reached: rows.append((key, 'function', f'{file}:{line}', decl, [fname]))
    rows.sort(key=lambda r: (r[1], r[2]))
    out = open(args.tsv, 'w', encoding='utf-8') if args.tsv else sys.stdout
    print(f'# {len(reached)} reached functions of {len(funcs)}; {len(rows)} variables', file=out)
    for v, scope, where, decl, users in rows:
        print('\t'.join([v, scope, where, decl, ' '.join(users)]), file=out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
