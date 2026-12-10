from __future__ import annotations

import csv
from pathlib import Path


def read_document(path: str) -> tuple[str, str]:
    """读取本地文本文档；解析器缺失或格式不支持时返回明确错误。"""
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix in {".txt", ".md", ".rst", ".log"}:
        return source.stem, source.read_text(encoding="utf-8-sig")
    if suffix == ".csv":
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            return source.stem, "\n".join(" | ".join(row) for row in csv.reader(stream))
    if suffix == ".pdf":
        try:
            import pymupdf
        except ImportError as exc:
            raise RuntimeError("读取 PDF 需要安装 PyMuPDF。") from exc
        document = pymupdf.open(source)
        return source.stem, "\n".join(page.get_text() for page in document)
    if suffix == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise RuntimeError("读取 DOCX 需要安装 python-docx。") from exc
        document = Document(source)
        return source.stem, "\n".join(paragraph.text for paragraph in document.paragraphs)
    raise ValueError("支持导入 TXT、Markdown、CSV；PDF 和 DOCX 需额外安装解析依赖。")
