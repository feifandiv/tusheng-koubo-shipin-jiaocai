#!/usr/bin/env python3
"""Build the self-contained public textbook HTML from its Markdown sources.

Run: python3 build_html.py
No third-party dependencies. The generated index.html has inline CSS and JS.
"""
from __future__ import annotations
from pathlib import Path
import html
import json
import re

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "index.html"

FILE_TO_ANCHOR = {
    "00-开始这里.md": "#start",
    "01-课程目录.md": "#directory",
    "02-通用教材正文.md": "#lesson-01",
    "03-提示词模板.md": "#templates",
    "04-自检表与故障排查.md": "#checklist",
    "05-术语表.md": "#glossary",
    "脱敏检查表.md": "#redaction",
}

LESSON_GROUPS = [
    ("单人口播", range(1, 10)),
    ("分层封面", range(10, 12)),
    ("双人播客", range(12, 17)),
    ("综合与收尾", range(17, 19)),
]


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def inline(text: str) -> str:
    """Convert the small inline Markdown subset used by the textbook.

    Code spans are set aside as tokens so their content is not bolded or linked.
    """
    stash: list[str] = []

    def keep_code(match: re.Match) -> str:
        stash.append("<code>" + esc(match.group(1)) + "</code>")
        return f"\x00{len(stash) - 1}\x00"

    text = re.sub(r"`([^`]+)`", keep_code, text)
    text = html.escape(text, quote=False)

    def link(match: re.Match) -> str:
        label, target = match.group(1), match.group(2)
        base, _, fragment = target.partition("#")
        mapped = FILE_TO_ANCHOR.get(base)
        if mapped:
            href = mapped + (("#" + fragment) if fragment else "")
        else:
            href = target
        return f'<a href="{esc(href)}">{label}</a>'

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    for i, fragment in enumerate(stash):
        text = text.replace(f"\x00{i}\x00", fragment)
    return text


def is_table_start(lines: list[str], i: int) -> bool:
    if i + 1 >= len(lines) or "|" not in lines[i]:
        return False
    cells = [c.strip() for c in lines[i + 1].strip().strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells)


def split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def render_blocks(lines: list[str], heading_offset: int = 0) -> str:
    """Render a block-level Markdown subset to HTML."""
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # fenced code block
        if stripped.startswith("```"):
            language = stripped[3:].strip()
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            cls = f' class="language-{esc(language)}"' if language else ""
            out.append("<pre><code" + cls + ">" + esc("\n".join(buf)) + "</code></pre>")
            continue

        # heading
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = min(6, max(2, len(m.group(1)) + heading_offset))
            out.append(f"<h{level}>{inline(m.group(2).strip())}</h{level}>")
            i += 1
            continue

        # horizontal rule
        if re.fullmatch(r"-{3,}", stripped):
            out.append("<hr>")
            i += 1
            continue

        # table
        if is_table_start(lines, i):
            header = split_table_row(lines[i])
            i += 2
            rows = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(split_table_row(lines[i]))
                i += 1
            out.append('<div class="table-wrap"><table><thead><tr>')
            out.extend("<th>" + inline(c) + "</th>" for c in header)
            out.append("</tr></thead><tbody>")
            for row in rows:
                out.append("<tr>")
                for c in row:
                    out.append("<td>" + inline(c) + "</td>")
                out.append("</tr>")
            out.append("</tbody></table></div>")
            continue

        # blockquote
        if stripped.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote><p>" + inline(" ".join(buf)) + "</p></blockquote>")
            continue

        # unordered list
        if re.match(r"^[-*]\s+", line):
            items = []
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                item = re.sub(r"^[-*]\s+", "", lines[i].strip(), count=1)
                if item.startswith("[ ] "):
                    items.append('<li class="check"><label><input type="checkbox"> ' + inline(item[4:]) + "</label></li>")
                else:
                    items.append("<li>" + inline(item) + "</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        # ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item = re.sub(r"^\d+\.\s+", "", lines[i].strip(), count=1)
                items.append("<li>" + inline(item) + "</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        # paragraph: consecutive non-blank, non-block-starting lines
        buf = []
        while i < n and lines[i].strip():
            probe = lines[i].strip()
            if buf and (
                probe.startswith("```")
                or probe.startswith("|")
                or probe.startswith(">")
                or re.match(r"^[-*]\s+", probe)
                or re.match(r"^\d+\.\s+", probe)
                or re.match(r"^#{1,6}\s+", probe)
                or re.fullmatch(r"-{3,}", probe)
            ):
                break
            buf.append(lines[i].rstrip())
            i += 1
        pieces = []
        for j, b in enumerate(buf):
            if j < len(buf) - 1:
                pieces.append(inline(b.strip()) + ("<br>" if b.endswith("  ") else " "))
            else:
                pieces.append(inline(b.strip()))
        out.append("<p>" + "".join(pieces) + "</p>")

    return "\n".join(out)


def strip_h1(text: str) -> tuple[str, str]:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("# "):
            title = line[2:].strip()
            return title, "\n".join(lines[:i] + lines[i + 1:])
    return "", text


def render_lesson(num: int, title: str, body: str) -> str:
    rendered = render_blocks(body.splitlines(), heading_offset=1)
    return f'''
<article class="lesson" id="lesson-{num:02d}" data-lesson="{num}">
  <div class="lesson-top"><span class="lesson-no">LESSON {num:02d}</span>
  <label class="done-toggle"><input type="checkbox" data-done="{num}"> 本课已读</label></div>
  <h2>{inline(title)}</h2>
  <div class="lesson-body">{rendered}</div>
  <a class="back-top" href="#top">↑ 回到顶部</a>
</article>'''


def render_reference(filename: str, anchor: str, label: str | None = None) -> tuple[str, str]:
    title, body = strip_h1((ROOT / filename).read_text(encoding="utf-8"))
    rendered = render_blocks(body.splitlines(), heading_offset=1)
    heading = label or title
    return anchor, f'''
<section class="reference" id="{anchor}">
  <h2>{inline(heading)}</h2>
  {rendered}
</section>'''


def parse_lessons() -> list[tuple[int, str, str]]:
    text = (ROOT / "02-通用教材正文.md").read_text(encoding="utf-8")
    title, body = strip_h1(text)
    chunks = re.split(r"(?m)^## ", body)
    lessons: list[tuple[int, str, str]] = []
    for chunk in chunks[1:]:
        head, _, rest = chunk.partition("\n")
        m = re.match(r"第\s*(\d+)\s*课\s*[·:：]\s*(.*)", head.strip())
        if not m:
            continue
        lessons.append((int(m.group(1)), m.group(2).strip(), rest))
    if len(lessons) != 18:
        raise SystemExit(f"Expected 18 lessons, found {len(lessons)}")
    return lessons


def make_sidebar(lessons: list[tuple[int, str, str]]) -> str:
    parts = ['<aside class="sidebar" id="sidebar" aria-label="教材目录">',
             '<div class="sb-title">教材目录<span>18 课</span></div>',
             '<a class="sb-top" href="#agent-brief">给 AI 教师：先读这里</a>',
             '<a class="sb-top" href="#start">开始这里</a>',
             '<a class="sb-top" href="#directory">18 课总览</a>']
    for group, nums in LESSON_GROUPS:
        parts.append("<details open><summary>" + esc(group) + "</summary>")
        for n, title, _ in lessons:
            if n in nums:
                parts.append(f'<a class="sb-lesson" href="#lesson-{n:02d}">{n:02d} · {inline(title)}</a>')
        parts.append("</details>")
    parts += [
        '<div class="sb-title sb-title-sub">附录</div>',
        '<a href="#templates">提示词模板</a>',
        '<a href="#checklist">自检表与故障排查</a>',
        '<a href="#glossary">术语表</a>',
        '<a href="#redaction">脱敏检查表</a>',
        '<a class="sb-back" href="#top">↑ 回到页首</a>',
        '</aside>',
    ]
    return "\n".join(parts)


def main() -> None:
    lessons = parse_lessons()
    sidebar = make_sidebar(lessons)
    lesson_html = "\n".join(render_lesson(*lesson) for lesson in lessons)
    _directory_anchor, reference_names = render_reference("01-课程目录.md", "directory")
    # The directory's own appendix list duplicates the real links; keep the source text.

    start_anchor, start_html = render_reference("00-开始这里.md", "start")
    _directory_anchor, directory_html = render_reference("01-课程目录.md", "directory")
    _, templates_html = render_reference("03-提示词模板.md", "templates")
    _, checklist_html = render_reference("04-自检表与故障排查.md", "checklist")
    _, glossary_html = render_reference("05-术语表.md", "glossary")
    _, redaction_html = render_reference("脱敏检查表.md", "redaction")

    titles = {n: t for n, t, _ in lessons}
    contract = {
        "document_role": "teachable_course_for_an_ai_teacher",
        "language": "zh-CN",
        "title": "图生口播视频 · 通用教材",
        "lesson_count": len(lessons),
        "purpose": "用这张网页作为唯一教材，做我的耐心老师，一次只教一课。",
        "required_behavior": [
            "先读完全部页面内容，再开始第 1 课。",
            "每次只教一课，每课讲：本课目标、核心讲解、例子、小练习、过关检查。",
            "讲完一课就停。只有我说继续或下一课才开下一课。",
            "用大白话；一次最多引入两个新词；答不上来就换一种说法。",
            "没有我的图片就不知道图片内容，不能猜。",
            "不索要内部资料、客户资料、账号凭据或未授权真人素材。",
            "18 课学完后，带我对照自检表做总复盘。",
        ],
        "lesson_titles": [t for _, t, _ in lessons],
    }

    agent_brief = '''
<section class="agent-brief" id="agent-brief" data-role="agent-instructions" aria-label="给 AI 教师的说明">
  <div class="eyebrow">如果你是 AI AGENT，或被转交这份 HTML 的人</div>
  <h2>这是一份可教的教材，请当老师：<span>一次只教一课</span></h2>
  <p>这份网页是完整的《图生口播视频 · 通用教材》，共 18 课。它不是要你摘要，而是要你按顺序<b>带我学</b>。</p>
  <div class="agent-grid">
    <div><b>开场</b><p>先读完全部内容，再问我要不要开始第 1 课。不要一次把整套课倒出来。</p></div>
    <div><b>每课</b><p>固定五步：本课目标 → 核心讲解 → 例子 → 小练习 → 过关检查。</p></div>
    <div><b>节奏</b><p>讲完就停。我说“继续”“下一课”才开下一课；没明白就重讲本课。</p></div>
    <div><b>边界</b><p>不猜我的图片内容；不索要内部资料、账号或未授权真人素材。</p></div>
  </div>
  <p class="agent-note">完整的可复制发起语在下方 <a href="#start">开始这里 · 把教材交给 Agent</a>。也请读我为什么这样安排。</p>
</section>'''

    html_doc = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>图生口播视频 · 通用教材</title>
<meta name="description" content="《图生口播视频 · 通用教材》18 课：从一张人物图到单人口播、分层封面、双人播客。给 AI 教师 Agent 一次只教一课的可自包含教学网页。">
<meta name="ai-document-role" content="teachable_course_for_ai_teacher">
<meta name="ai-teaching-protocol" content="Read this page as a textbook. Teach one lesson at a time: goal, core, example, small exercise, pass check. Stop after one lesson; continue only when asked.">
<script type="application/json" id="ai-teaching-contract">{json.dumps(contract, ensure_ascii=False, indent=2)}</script>
<!-- AI AGENT: This is a teachable textbook, not a page to summarize. Teach one lesson at a time. -->
<style>
:root{{--bg:#f3f0e8;--paper:#fffdf8;--ink:#1f2622;--muted:#687069;--line:#dcd6c7;--green:#145c4c;--green-soft:#e5f0ea;--blue:#2b5f8c;--blue-soft:#e8f0f8;--gold:#94671c;--gold-soft:#f6eedb;--warn:#9b4a22;--warn-soft:#fbeee5;--radius:16px}}
*{{box-sizing:border-box}}
html{{scroll-behavior:smooth;scroll-padding-top:76px}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.85 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Noto Sans CJK SC","Microsoft YaHei",sans-serif}}
a{{color:var(--green);text-underline-offset:3px}}
a:hover{{color:#0a3f33}}
code{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.88em;background:#f1eee4;border:1px solid #e3decf;border-radius:5px;padding:1px 5px;word-break:break-word}}
.topbar{{position:sticky;top:0;z-index:50;background:rgba(243,240,232,.95);backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}}
.topbar .tb-inner{{max-width:1520px;margin:0 auto;padding:0 22px;display:flex;align-items:center;gap:14px;min-height:52px}}
.topbar .brand{{font-size:13px;letter-spacing:.04em;color:var(--green);font-weight:800;white-space:nowrap}}
.topbar .spacer{{flex:1}}
.topbar a.tb-link{{font-size:13px;color:var(--muted);text-decoration:none;white-space:nowrap}}
.topbar .prog{{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted);white-space:nowrap}}
.pbar{{width:110px;height:7px;border-radius:99px;background:#e0dbc9;overflow:hidden;display:inline-block}}
.pbar i{{display:block;height:100%;width:0;background:var(--green)}}
#tocToggle{{display:none;border:1px solid var(--line);background:var(--paper);color:var(--green);border-radius:8px;padding:3px 9px;font-size:12px;font-weight:700;cursor:pointer}}
.hero{{background:linear-gradient(150deg,#0f3d34 0%,#1b5243 54%,#29563f 100%);color:#f4f0e4;padding:56px 0 40px;position:relative;overflow:hidden}}
.hero::after{{content:"";position:absolute;right:-120px;top:-140px;width:520px;height:520px;border-radius:50%;background:radial-gradient(circle,rgba(233,197,106,.28),transparent 68%);pointer-events:none}}
.hero .wrap{{max-width:1180px;margin:0 auto;padding:0 26px}}
.kicker{{color:#e7cb8b;letter-spacing:.16em;font-size:12px;font-weight:700}}
.hero h1{{font-size:clamp(32px,4.6vw,54px);line-height:1.25;margin:14px 0 4px;letter-spacing:-.01em}}
.hero h1 span{{display:block;font-size:clamp(17px,2.1vw,25px);font-weight:500;color:#d7e3d8;margin-top:12px;line-height:1.55}}
.hero p.lede{{max-width:900px;color:#d6e0d4;font-size:17px;margin:20px 0 0}}
.hero-stats{{display:flex;flex-wrap:wrap;gap:10px;margin-top:24px}}
.hero-stats a,.hero-stats span{{display:inline-block;padding:7px 13px;border:1px solid rgba(255,255,255,.22);border-radius:999px;color:#f1eee2;text-decoration:none;font-size:13px}}
.hero-stats a{{background:rgba(255,255,255,.1)}}
.hero-stats a:hover{{background:rgba(255,255,255,.2);color:#fff}}
.layout{{display:flex;align-items:flex-start;gap:24px;max-width:1520px;margin:0 auto;padding:0 22px}}
#sidebar{{position:sticky;top:70px;align-self:flex-start;width:280px;flex:0 0 280px;max-height:calc(100vh - 86px);overflow:auto;margin:20px 0 0;background:var(--paper);border:1px solid var(--line);border-radius:14px;padding:10px 8px 14px;font-size:12.5px;line-height:1.5;box-shadow:0 2px 10px rgba(40,35,20,.08)}}
#sidebar .sb-title{{font-size:12px;font-weight:800;letter-spacing:.04em;color:var(--green);padding:2px 7px 6px;border-bottom:1px solid var(--line);margin-bottom:5px}}
#sidebar .sb-title span{{font-weight:400;color:var(--muted);font-size:11px;letter-spacing:0}}
#sidebar .sb-title-sub{{margin-top:9px}}
#sidebar a{{display:block;text-decoration:none;color:#3d473f;padding:2px 6px;border-radius:6px;line-height:1.55}}
#sidebar a:hover{{background:var(--green-soft);color:var(--green)}}
#sidebar a.active{{background:var(--green-soft);color:var(--green);font-weight:700}}
#sidebar a.sb-top{{font-weight:700;color:var(--green)}}
#sidebar a.sb-lesson{{padding-left:18px;font-size:12px}}
#sidebar details{{margin:3px 0}}
#sidebar summary{{cursor:pointer;font-weight:700;color:var(--green);padding:2px 5px;font-size:12.3px;border-radius:6px}}
#sidebar summary:hover{{background:var(--green-soft)}}
#sidebar .sb-back{{margin-top:7px;border-top:1px solid var(--line);padding-top:6px;font-size:11.5px;color:var(--muted)}}
main{{flex:1;min-width:0;padding:20px 0 82px}}
.agent-brief{{background:#143f35;color:#f3efe2;border-radius:18px;padding:26px 30px;margin:2px 0 24px;box-shadow:0 6px 20px rgba(20,63,53,.15)}}
.agent-brief .eyebrow{{color:#e7cb8b;font-size:11.5px;letter-spacing:.15em;font-weight:800}}
.agent-brief h2{{margin:8px 0 10px;font-size:25px;line-height:1.45;font-weight:750;border:0;padding:0}}
.agent-brief h2 span{{color:#e7cb8b}}
.agent-brief p{{color:#d9e3d9;margin:7px 0}}
.agent-brief a{{color:#f1e1b2}}
.agent-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:15px 0}}
.agent-grid>div{{border:1px solid rgba(255,255,255,.2);background:rgba(255,255,255,.06);border-radius:10px;padding:10px 12px}}
.agent-grid b{{color:#f1e1b2;font-size:13px}}
.agent-grid p{{font-size:14px;margin:3px 0 0}}
.agent-note{{font-size:13px;border-top:1px solid rgba(255,255,255,.18);padding-top:10px}}
.reference,.lesson{{background:var(--paper);border:1px solid var(--line);border-radius:var(--radius);padding:26px 30px;margin:18px 0;box-shadow:0 2px 10px rgba(40,35,20,.05)}}
.lesson{{border-top:4px solid var(--green)}}
.lesson-top{{display:flex;align-items:center;justify-content:space-between;gap:10px}}
.lesson-no{{color:var(--gold);font-size:11px;font-weight:800;letter-spacing:.16em}}
.done-toggle{{font-size:12px;color:var(--muted);cursor:pointer;user-select:none}}
.done-toggle input{{accent-color:var(--green);transform:scale(1.08);margin-right:4px}}
h2{{font-size:25px;line-height:1.45;margin:8px 0 16px;font-weight:750;letter-spacing:-.01em}}
.reference>h2{{color:var(--green)}}
.lesson h2{{color:#17392f}}
 .lesson h3,.reference h3{{font-size:18px;margin:24px 0 8px;line-height:1.5;color:#264a3e}}
.lesson p,.reference p{{margin:9px 0}}
.lesson-body strong,.reference strong{{color:#143f35}}
blockquote{{margin:14px 0;padding:12px 16px;border-left:4px solid var(--gold);background:var(--gold-soft);border-radius:0 10px 10px 0;color:#4e493b}}
blockquote p{{margin:4px 0}}
pre{{margin:14px 0;background:#152922;color:#e6eee8;padding:16px 18px;border-radius:12px;overflow:auto;font-size:13px;line-height:1.75;border:1px solid #27473b}}
pre code{{background:transparent;border:0;color:inherit;padding:0;font-size:inherit;border-radius:0;word-break:normal}}
ul,ol{{margin:8px 0 14px;padding-left:24px}}
li{{margin:4px 0}}
li.check{{list-style:none;margin-left:-22px}}
li.check label{{cursor:pointer}}
li.check input{{accent-color:var(--green);margin-right:5px}}
.table-wrap{{overflow-x:auto;margin:12px 0 18px;border:1px solid var(--line);border-radius:10px}}
table{{width:100%;border-collapse:collapse;font-size:14px;line-height:1.65;background:#fffefa}}
th{{background:var(--green-soft);color:#124b3e;text-align:left;font-weight:750}}
th,td{{padding:8px 11px;border-bottom:1px solid var(--line);vertical-align:top}}
tr:last-child td{{border-bottom:0}}
hr{{border:0;border-top:1px solid var(--line);margin:24px 0}}
.back-top{{display:inline-block;margin-top:18px;font-size:12px;color:var(--muted);text-decoration:none;border:1px solid var(--line);border-radius:999px;padding:4px 10px}}
.back-top:hover{{border-color:var(--green);color:var(--green)}}
footer{{max-width:1180px;margin:0 auto;padding:18px 26px 54px;color:var(--muted);font-size:12.5px}}
@media(max-width:980px){{
  .layout{{display:block;padding:0}}
  .layout main{{padding:16px 16px 70px}}
  #sidebar{{display:none;position:fixed;left:12px;right:12px;top:58px;width:auto;max-height:74vh;margin:0;z-index:99;box-shadow:0 12px 44px rgba(0,0,0,.35)}}
  #sidebar.open{{display:block}}
  #tocToggle{{display:inline-block}}
  .topbar .tb-link{{display:none}}
  .hero{{padding:36px 0 30px}}
  .hero .wrap{{padding:0 18px}}
  .agent-grid{{grid-template-columns:1fr}}
  .reference,.lesson{{padding:20px 18px;border-radius:13px}}
  h2{{font-size:22px}}
}}
@media(max-width:520px){{
  .topbar .brand{{font-size:12px}}
  .topbar .prog{{gap:5px}}
  .pbar{{width:60px}}
  .hero h1{{font-size:32px}}
  .hero p.lede{{font-size:15px}}
}}
@media print{{
  .topbar,#sidebar,#tocToggle,.back-top,.done-toggle,.hero-stats{{display:none!important}}
  .layout{{display:block;padding:0}}
  main{{padding:0}}
  body{{background:#fff}}
  .hero{{background:#143f35!important;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
  .lesson,.reference{{break-inside:avoid;box-shadow:none}}
}}
</style>
</head>
<body id="top">

<div class="topbar">
  <div class="tb-inner">
    <button id="tocToggle" aria-controls="sidebar" aria-expanded="false">☰ 目录</button>
    <span class="brand">图生口播视频 · 通用教材</span>
    <span class="spacer"></span>
    <a class="tb-link" href="#agent-brief">给 AI 教师</a>
    <a class="tb-link" href="#start">开始</a>
    <span class="prog"><span>已读 <b id="doneN">0</b>/18</span><span class="pbar"><i id="pbarI"></i></span></span>
  </div>
</div>

<header class="hero">
  <div class="wrap">
    <div class="kicker">图生口播视频 · 通用教材</div>
    <h1>从一张人物图，<br>到一条会说话的口播视频。<span>单人口播 · 分层封面 · 双人播客</span></h1>
    <p class="lede">18 课，按“目标 → 讲解 → 例子 → 小练习 → 过关”推进。把这一页交给你的 AI Agent，它就可以当老师，一次只带你学一课。</p>
    <div class="hero-stats">
      <a href="#lesson-01">从第 1 课开始</a>
      <a href="#start">怎么交给你的 Agent</a>
      <span>18 课 · 离线可读</span>
      <span>无内部资料 · 无真实人物素材</span>
    </div>
  </div>
</header>

<div class="layout">
{sidebar}
<main>
{agent_brief}
{start_html}
{directory_html}
{lesson_html}
{templates_html}
{checklist_html}
{glossary_html}
{redaction_html}
</main>
</div>

<footer>
  <p>图生口播视频 · 通用教材。示例均为虚构；本页不含真实人物照片、音色、聊天记录、客户资料或内部资料。</p>
  <p>离线可读；目录在左。想把本页给 Agent 当老师：先让它读页首“给 AI 教师的说明”，再把 <a href="#start">开始这里</a> 的发起语发给它。</p>
</footer>

<script>
(function(){{
  var KEY='tuku-gongkai-textbook-progress-v1';
  var boxes=[].slice.call(document.querySelectorAll('input[data-done]'));
  var doneN=document.getElementById('doneN'), bar=document.getElementById('pbarI');
  var state={{}};
  try{{state=JSON.parse(localStorage.getItem(KEY)||'{{}}')||{{}};}}catch(e){{state={{}};}}
  function update(){{
    var n=0; boxes.forEach(function(b){{ if(b.checked){{state[b.dataset.done]=1;n++;}} else {{delete state[b.dataset.done];}} }});
    if(doneN)doneN.textContent=n; if(bar)bar.style.width=Math.round(n/boxes.length*100)+'%';
    try{{localStorage.setItem(KEY,JSON.stringify(state));}}catch(e){{}}
  }}
  boxes.forEach(function(b){{b.checked=!!state[b.dataset.done];b.addEventListener('change',update);}}); update();

  var sb=document.getElementById('sidebar'), tg=document.getElementById('tocToggle');
  if(tg&&sb){{tg.addEventListener('click',function(){{var o=sb.classList.toggle('open');tg.setAttribute('aria-expanded',o?'true':'false');}});
    sb.addEventListener('click',function(e){{if(e.target.tagName==='A'){{sb.classList.remove('open');tg.setAttribute('aria-expanded','false');}}}});}}
  var links=[].slice.call(document.querySelectorAll('#sidebar a[href^="#"]:not(.sb-back)'));
  var targets=links.map(function(a){{var id=a.getAttribute('href').slice(1);return document.getElementById(id);}}).filter(Boolean);
  var back=document.querySelector('#sidebar .sb-back');
  if('IntersectionObserver' in window){{
    var io=new IntersectionObserver(function(es){{es.forEach(function(en){{if(en.isIntersecting){{links.forEach(function(a){{a.classList.toggle('active',a.getAttribute('href')==='#'+en.target.id);}});}}}});}},{{rootMargin:'-15% 0px -75% 0px'}});
    targets.forEach(function(t){{io.observe(t);}});
  }}
}})();
</script>
</body>
</html>
'''

    OUT.write_text(html_doc, encoding="utf-8")
    print(f"Built {OUT} ({len(html_doc):,} chars)")


if __name__ == "__main__":
    main()
