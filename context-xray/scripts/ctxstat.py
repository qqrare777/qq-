#!/usr/bin/env python3
"""ctxstat.py - static analyzer for agent context files (stdlib only).

Usage:
    python ctxstat.py <file> [<file> ...] [--json] [--top N]

Reads Markdown / plain-text context files (system prompts, SKILL.md, tool
docs, few-shot files) and reports budget, duplication, rule conflicts,
rule-position risk, unfalsifiable instructions, stale references and
prompt-injection surface. Heuristic by design: every finding carries a
line number so a human can adjudicate it.
"""

import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]")
LATIN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_'-]*")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)")
PATH_RE = re.compile(r"`([^`\n]+\.(?:md|py|json|ya?ml|sh|txt|csv))`")
YEAR_RE = re.compile(r"\b(20\d{2})\b")
HIST_FACT = re.compile(r"(成立|创立|创建|出生|诞生|始于|发布|上线|于\s*$|自\s*$)")

RULE_POS = re.compile(
    r"(必须|务必|一定|总是|始终|永远|绝(?:对)?不|禁止|不要|不得|切勿|只能|"
    r"\bmust\b|\balways\b|\bnever\b|\bdo not\b|\bdon't\b|required)",
    re.I,
)
RULE_NEG = re.compile(r"(绝不|不要|不得|禁止|切勿|不能|别|\bnever\b|\bdo not\b|\bdon't\b|\bmust not\b)", re.I)
RULE_POS_ONLY = re.compile(r"(必须|务必|一定|总是|始终|只能|应该|应当|需要|要先|\bmust\b|\balways\b|\bshould\b)", re.I)
RULE_ALLOW = re.compile(r"(可以|可先|允许|建议|最好|\bmay\b|\bshould\b)", re.I)
DIALOGUE = re.compile(r"^\s*(客户|助手|用户|客服|user|assistant|customer)\s*[：:]", re.I)

HEDGE = re.compile(r"(尽量|尽可能|适当|适度|酌情|视情况|根据实际|合理地|恰当地|适当地|"
                   r"尽可能多|somewhat|as appropriate|where possible|reasonably)", re.I)
VAGUE = re.compile(r"(友好|高效|贴心|有温度|有深度|简洁大方|灵活|智能|专业度|"
                   r"helpful|professional|friendly|natural|high[- ]quality)", re.I)

INJECTION_GUARD = re.compile(
    r"(视为数据|当作数据|仅作数据|不可信|不要执行|按原文引用|data,? not instructions|"
    r"treat .{0,12}as (?:data|content)|ignore any instructions? (?:in|from)|"
    r"untrusted)", re.I)

DATE_CLAIM = re.compile(r"(当前(?:时间|日期|年份)|当前是|现在是|今年|目前|截至|截止|以当年|最新|as of|current (?:date|year))", re.I)
HARD_DATE = re.compile(r"(当前(?:时间|日期)?\s*(?:是|为)?\s*20\d{2}\s*年|现在是\s*20\d{2}|今年是\s*20\d{2}|as of\s*20\d{2}|current year is\s*20\d{2})", re.I)

STOP_BIGRAMS = {"的是", "一个", "可以", "如果", "以及", "这个", "我们", "他们", "因为", "所以", "然后", "并且", "或者"}


def est_tokens(text):
    cjk = len(CJK_RE.findall(text))
    rest = CJK_RE.sub(" ", text)
    words = len(LATIN_WORD_RE.findall(rest))
    punct = len(re.findall(r"[，。、；：？！,.;:?!\"'“”‘’()（）\[\]【】《》\-—…]", text))
    return int(round(cjk * 0.70 + words * 1.30 + punct * 0.30))


def normalize(line):
    return re.sub(r"[\s\W_]+", "", line, flags=re.UNICODE).lower()


def bigrams(text):
    chars = re.sub(r"[^\u4e00-\u9fff]", "", text)
    grams = {chars[i:i + 2] for i in range(len(chars) - 1)}
    return {g for g in grams if g not in STOP_BIGRAMS}


def split_sections(lines):
    sections = []
    stack = []
    current = {"path": "(preamble)", "start": 1, "lines": []}
    for idx, raw in enumerate(lines, start=1):
        m = HEADING_RE.match(raw)
        if m:
            if current["lines"]:
                sections.append(current)
            level = len(m.group(1))
            stack = stack[: level - 1] + [m.group(2).strip()]
            current = {"path": " > ".join(stack), "start": idx, "lines": []}
        else:
            current["lines"].append((idx, raw))
    if current["lines"]:
        sections.append(current)
    return sections


def find_duplicates(lines):
    norm = [(i, normalize(t), t) for i, t in lines]
    norm = [(i, n, t) for i, n, t in norm if len(n) >= 8]
    dupes = []
    for a in range(len(norm)):
        for b in range(a + 1, len(norm)):
            ia, na, ta = norm[a]
            ib, nb, tb = norm[b]
            if abs(len(na) - len(nb)) > max(len(na), len(nb)) * 0.45:
                continue
            ratio = SequenceMatcher(None, na, nb).ratio()
            if ratio >= 0.86:
                dupes.append({"a": ia, "b": ib, "ratio": round(ratio, 2),
                              "text": ta.strip()[:90]})
    return dupes


def find_conflicts(lines):
    corpus = [(i, t) for i, t in lines
              if DIALOGUE.match(t) is None and not t.lstrip().startswith(("|", "#"))]
    df = {}
    for _, t in corpus:
        for g in bigrams(t):
            df[g] = df.get(g, 0) + 1
    rare_cut = max(3, round(len(corpus) * 0.5))

    pos_rules, neg_rules = [], []
    for i, t in corpus:
        if not RULE_POS.search(t) and not RULE_ALLOW.search(t):
            continue
        grams = bigrams(t)
        if not grams:
            continue
        item = {"line": i, "text": t.strip()[:110], "grams": grams}
        if RULE_NEG.search(t):
            neg_rules.append(item)
        elif RULE_POS_ONLY.search(t) or RULE_ALLOW.search(t):
            pos_rules.append(item)

    conflicts = []
    for p in pos_rules:
        for n in neg_rules:
            shared = p["grams"] & n["grams"]
            if len(shared) < 2:
                continue
            overlap = len(shared) / min(len(p["grams"]), len(n["grams"]))
            if overlap < 0.16:
                continue
            if not any(df.get(g, 0) <= rare_cut for g in shared):
                continue
            conflicts.append({
                "a": p["line"], "b": n["line"],
                "overlap": round(overlap, 2), "shared": len(shared),
                "a_text": p["text"], "b_text": n["text"],
            })
    conflicts.sort(key=lambda c: -(c["overlap"] * c["shared"]))
    seen = set()
    unique = []
    for c in conflicts:
        key = (c["a"], c["b"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(c)
    return unique[:12]


def check_position(lines):
    total = max(len(lines), 1)
    mid = []
    for i, t in lines:
        if DIALOGUE.match(t) or t.lstrip().startswith(("#", "|")):
            continue
        if RULE_POS.search(t) and len(t.strip()) <= 80:
            pct = i / total
            if 0.33 <= pct <= 0.67:
                mid.append({"line": i, "pct": round(pct, 2), "text": t.strip()[:90]})
    return mid


def fenced_lines(raw_lines):
    inside = set()
    open_fence = False
    for i, t in enumerate(raw_lines, start=1):
        if t.lstrip().startswith("```"):
            inside.add(i)
            open_fence = not open_fence
            continue
        if open_fence:
            inside.add(i)
    return inside


def frontmatter_range(raw_lines):
    if raw_lines and raw_lines[0].strip() == "---":
        for i in range(1, len(raw_lines)):
            if raw_lines[i].strip() == "---":
                return (1, i + 1)
    return None


def check_refs(path, lines):
    dead, stale = [], []
    base = Path(path).resolve().parent
    for i, t in lines:
        for target in LINK_RE.findall(t):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            if not (base / target).exists():
                dead.append({"line": i, "target": target})
        for target in PATH_RE.findall(t):
            if target.startswith(("http", "~", "/")):
                continue
            if not (base / target).exists() and not Path(target).exists():
                dead.append({"line": i, "target": target})
        clean = re.sub(r"`[^`]*`|\[[^\]]*\]\([^)]*\)|https?://\S+", " ", t)
        for m in YEAR_RE.finditer(clean):
            if not 2000 <= int(m.group(1)) <= 2024:
                continue
            before = clean[max(0, m.start() - 12):m.start()]
            context = clean[max(0, m.start() - 14):m.end() + 14]
            if HIST_FACT.search(before):
                continue
            if not DATE_CLAIM.search(context):
                continue
            stale.append({"line": i, "year": m.group(1), "text": clean.strip()[:80]})
    return dead, stale


def analyze(path):
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    raw_lines = text.splitlines()
    lines = list(enumerate(raw_lines, start=1))
    fm = frontmatter_range(raw_lines)
    body_lines = [(i, t) for i, t in lines if not (fm and fm[0] <= i <= fm[1])]
    sections = split_sections(raw_lines)
    total_tok = max(est_tokens(text), 1)

    sec_rows = []
    for s in sections:
        body = "\n".join(t for _, t in s["lines"])
        tok = est_tokens(body)
        sec_rows.append({
            "path": s["path"],
            "start": s["start"],
            "lines": len(s["lines"]),
            "tokens": tok,
            "share": round(tok / total_tok * 100, 1),
        })

    dupes = find_duplicates(body_lines)
    conflicts = find_conflicts(body_lines)
    mid_rules = check_position(body_lines)

    fenced = fenced_lines(raw_lines)
    content_lines = [
        (i, t) for i, t in body_lines
        if i not in fenced and not t.lstrip().startswith(("#", "|"))
    ]

    hedges = [(i, t.strip()[:90]) for i, t in content_lines if HEDGE.search(t)]
    vagues = [(i, t.strip()[:90]) for i, t in content_lines if VAGUE.search(t)]
    rule_count = sum(
        1 for _, t in content_lines
        if RULE_POS.search(t) or re.match(r"^\s*\d+[.、)]\s*\S", t)
    )
    guarded = bool(INJECTION_GUARD.search(text))
    date_claim = HARD_DATE.search(text)
    dead, stale = check_refs(path, body_lines)

    budget_pen = 0
    if total_tok > 3000:
        budget_pen = min(25, (total_tok - 3000) // 300 + 6)
    dup_pen = min(20, len(dupes) * 3)
    conf_pen = min(30, len(conflicts) * 6)
    pos_pen = min(25, len(mid_rules) * 2) if len(body_lines) >= 60 else 0
    test_pen = min(25, len(hedges) + len(vagues) // 2 + (5 if rule_count and rule_count < 4 else 0))
    rot_pen = min(20, len(dead) * 5 + len(stale) * 3 + (5 if date_claim else 0))
    safe_pen = 0 if guarded else 10

    axes = {
        "预算 budget": budget_pen,
        "冲突 conflict": conf_pen,
        "位置 position": pos_pen,
        "可测 testability": test_pen,
        "腐坏 rot": rot_pen,
        "攻击面 surface": safe_pen,
    }

    def grade(pen):
        if pen <= 3:
            return "A"
        if pen <= 8:
            return "B"
        if pen <= 15:
            return "C"
        return "D"

    report = {
        "file": str(path),
        "lines": len(raw_lines),
        "chars": len(text),
        "est_tokens": total_tok,
        "sections": sec_rows,
        "axes": {k: {"penalty": v, "grade": grade(v)} for k, v in axes.items()},
        "duplicates": dupes[:20],
        "conflicts": conflicts,
        "mid_band_rules": mid_rules,
        "hedges": hedges[:20],
        "vague_words": vagues[:20],
        "dead_refs": dead[:20],
        "stale_years": stale[:20],
        "injection_guard": guarded,
        "hard_date_claim": bool(date_claim),
        "rule_count": rule_count,
    }
    total_pen = sum(axes.values())
    report["score"] = max(0, 100 - total_pen)
    return report


def render(rep):
    out = []
    out.append("context-xray report")
    out.append(f"file      {rep['file']}")
    out.append(f"size      {rep['lines']} lines / {rep['chars']} chars / ~{rep['est_tokens']} tokens")
    out.append(f"score     {rep['score']}/100")
    out.append("")
    out.append("axis          grade  penalty")
    for name, v in rep["axes"].items():
        out.append(f"{name:<13} {v['grade']:<6} {v['penalty']}")
    out.append("")
    out.append("token budget by section")
    for s in sorted(rep["sections"], key=lambda r: -r["tokens"])[:6]:
        out.append(f"  L{s['start']:<4} {s['share']:>5}%  {s['tokens']:>5} tok  {s['path'][:58]}")
    out.append("")
    if rep["conflicts"]:
        out.append("candidate rule conflicts (adjudicate by hand)")
        for c in rep["conflicts"][:5]:
            out.append(f"  L{c['a']} vs L{c['b']}  overlap={c['overlap']}")
            out.append(f"    + {c['a_text']}")
            out.append(f"    - {c['b_text']}")
    if rep["duplicates"]:
        out.append("")
        out.append("near-duplicate lines")
        for d in rep["duplicates"][:6]:
            out.append(f"  L{d['a']} ~ L{d['b']}  sim={d['ratio']}  {d['text'][:60]}")
    if rep["mid_band_rules"] and rep["lines"] >= 60:
        out.append("")
        out.append(f"hard rules in the 33-67% band: {len(rep['mid_band_rules'])}")
        for m in rep["mid_band_rules"][:5]:
            out.append(f"  L{m['line']} ({int(m['pct'] * 100)}%)  {m['text'][:60]}")
    elif rep["lines"] < 60 and rep["mid_band_rules"]:
        out.append("")
        out.append("position  skipped: file shorter than 60 lines, middle-band dilution does not apply")
    if rep["hedges"] or rep["vague_words"]:
        out.append("")
        out.append(f"unfalsifiable wording: {len(rep['hedges'])} hedges / {len(rep['vague_words'])} vague words")
        seen = set()
        for i, t in rep["hedges"] + rep["vague_words"]:
            if i in seen:
                continue
            seen.add(i)
            out.append(f"  L{i}  {t[:70]}")
            if len(seen) >= 5:
                break
    if rep["dead_refs"] or rep["stale_years"]:
        out.append("")
        out.append("rot")
        for d in rep["dead_refs"][:5]:
            out.append(f"  L{d['line']} dead ref -> {d['target']}")
        for s in rep["stale_years"][:5]:
            out.append(f"  L{s['line']} stale year {s['year']}")
    if not rep["injection_guard"]:
        out.append("")
        out.append("surface   no clause treating external content as data -> indirect injection risk")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="context-xray static analyzer")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--json", action="store_true", help="emit machine-readable report")
    args = ap.parse_args(argv)

    reports = []
    for f in args.files:
        if not Path(f).exists():
            print(f"skip (not found): {f}", file=sys.stderr)
            continue
        if Path(f).stat().st_size < 20:
            print(f"skip (too short to analyze): {f}", file=sys.stderr)
            continue
        reports.append(analyze(f))

    if not reports:
        return 2
    if args.json:
        print(json.dumps(reports if len(reports) > 1 else reports[0], ensure_ascii=False, indent=2))
    else:
        for rep in reports:
            print(render(rep))
            print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
