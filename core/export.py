"""把阅读文章导出成可分享的文档（Markdown / Word）。

导出的东西要能直接发给别人看，所以排版按「一篇文章」来做：
标题、作者与出处、正文、中文对照、重点词、注释。
"""

from __future__ import annotations

import io
from datetime import date

CJK_FONT = "Microsoft YaHei"
LATIN_FONT = "Calibri"


# --------------------------------------------------------------------------- #
# Markdown
# --------------------------------------------------------------------------- #
def to_markdown(item: dict, *, with_cn: bool = True, with_notes: bool = True) -> str:
    lines: list[str] = []
    lines.append(f"# {item.get('title', '')}")
    if item.get("title_cn"):
        lines.append("")
        lines.append(f"*{item['title_cn']}*")
    lines.append("")
    meta = " · ".join(
        str(x)
        for x in (
            item.get("author", ""),
            item.get("source", ""),
            item.get("level", ""),
            item.get("tag", ""),
        )
        if x
    )
    lines.append(f"> {meta}")
    if item.get("summary_cn"):
        lines.append("")
        lines.append(item["summary_cn"])
    lines.append("")
    lines.append("---")
    lines.append("")

    for index, paragraph in enumerate(item.get("paragraphs") or []):
        lines.append(paragraph)
        lines.append("")
        if with_cn:
            translations = item.get("paragraphs_cn") or []
            if index < len(translations):
                lines.append(f"> {translations[index]}")
                lines.append("")

    if item.get("key_words"):
        lines.append("## 重点词")
        lines.append("")
        lines.append("| 词 | 音标 | 意思 |")
        lines.append("| --- | --- | --- |")
        for word in item["key_words"]:
            lines.append(
                f"| {word.get('word', '')} | {word.get('phonetic', '')} | {word.get('meaning', '')} |"
            )
        lines.append("")

    if with_notes and item.get("notes"):
        lines.append("## 讲解")
        lines.append("")
        for note in item["notes"]:
            lines.append(f"**{note.get('title', '')}**")
            lines.append("")
            lines.append(note.get("body", ""))
            lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(f"*由「说英语 · 本地英语陪练」整理 · {date.today().isoformat()}*")
    lines.append("")
    return "\n".join(lines)


def library_to_markdown(items: list[dict], *, with_cn: bool = True) -> str:
    head = [
        "# 说英语 · 精读文库",
        "",
        f"共 {len(items)} 篇 · 导出日期 {date.today().isoformat()}",
        "",
    ]
    body = [to_markdown(item, with_cn=with_cn) for item in items]
    return "\n".join(head) + "\n\n---\n\n".join(body)


# --------------------------------------------------------------------------- #
# Word
# --------------------------------------------------------------------------- #
def _set_font(run, *, size: int | None = None, bold: bool = False, italic: bool = False) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run.font.name = LATIN_FONT
    run.font.bold = bold
    run.font.italic = italic
    if size:
        run.font.size = Pt(size)
    try:
        run._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    except Exception:  # noqa: BLE001
        pass


def to_docx(items: list[dict], *, with_cn: bool = True, with_notes: bool = True) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    document = Document()
    style = document.styles["Normal"]
    style.font.name = LATIN_FONT
    style.font.size = Pt(11)

    for position, item in enumerate(items):
        if position:
            document.add_page_break()

        heading = document.add_heading(level=1)
        _set_font(heading.add_run(item.get("title", "")), size=20, bold=True)

        if item.get("title_cn"):
            subtitle = document.add_paragraph()
            _set_font(subtitle.add_run(item["title_cn"]), size=12, bold=True, italic=True)

        meta_bits = [
            str(x)
            for x in (
                item.get("author", ""),
                item.get("source", ""),
                item.get("level", ""),
                item.get("tag", ""),
            )
            if x
        ]
        if meta_bits:
            meta = document.add_paragraph()
            run = meta.add_run(" · ".join(meta_bits))
            _set_font(run, size=9)
            run.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

        if item.get("summary_cn"):
            summary = document.add_paragraph()
            _set_font(summary.add_run(item["summary_cn"]), size=10, italic=True)

        document.add_paragraph()

        for index, paragraph in enumerate(item.get("paragraphs") or []):
            body = document.add_paragraph()
            body.paragraph_format.space_after = Pt(6)
            _set_font(body.add_run(paragraph), size=11)

            if with_cn:
                translations = item.get("paragraphs_cn") or []
                if index < len(translations):
                    note = document.add_paragraph()
                    note.paragraph_format.left_indent = Pt(12)
                    run = note.add_run(translations[index])
                    _set_font(run, size=10)
                    run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

        if item.get("key_words"):
            document.add_heading("重点词", level=2)
            table = document.add_table(rows=1, cols=3)
            table.style = "Light Grid Accent 1"
            header = table.rows[0].cells
            for cell, text in zip(header, ("词", "音标", "意思")):
                cell.text = ""
                _set_font(cell.paragraphs[0].add_run(text), size=10, bold=True)
            for word in item["key_words"]:
                row = table.add_row().cells
                for cell, text in zip(
                    row,
                    (word.get("word", ""), word.get("phonetic", ""), word.get("meaning", "")),
                ):
                    cell.text = ""
                    _set_font(cell.paragraphs[0].add_run(str(text)), size=10)

        if with_notes and item.get("notes"):
            document.add_heading("讲解", level=2)
            for note in item["notes"]:
                title_para = document.add_paragraph()
                _set_font(title_para.add_run(note.get("title", "")), size=10, bold=True)
                body_para = document.add_paragraph()
                body_para.paragraph_format.left_indent = Pt(12)
                _set_font(body_para.add_run(note.get("body", "")), size=10)

    tail = document.add_paragraph()
    tail.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = tail.add_run(f"由「说英语 · 本地英语陪练」整理 · {date.today().isoformat()}")
    _set_font(run, size=8)
    run.font.color.rgb = RGBColor(0x9C, 0xA3, 0xAF)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()