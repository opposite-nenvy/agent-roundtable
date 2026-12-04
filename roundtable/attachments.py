"""Attachment persistence and multimodal/document text extraction (stdlib + optional pypdf)."""

from __future__ import annotations

import base64
import mimetypes
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from . import UPLOADS_DIR

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml",
    ".xml", ".html", ".htm", ".css", ".js", ".ts", ".tsx", ".jsx", ".py", ".java",
    ".c", ".cpp", ".h", ".hpp", ".go", ".rs", ".sql", ".sh", ".bat", ".ps1",
    ".ini", ".toml", ".cfg", ".conf", ".env", ".log", ".tex", ".r", ".vue", ".svelte",
}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_DOC_CHARS = 18_000


def _decode_text_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    lines = ["".join(t.text for t in p.findall(".//w:t", ns) if t.text) for p in root.findall(".//w:p", ns)]
    return "\n".join(line for line in lines if line)


def _extract_xlsx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot.iter():
                if si.tag.endswith("}si"):
                    shared.append("".join(el.text for el in si.iter() if el.tag.endswith("}t") and el.text))
        sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        out: list[str] = []
        for idx, sname in enumerate(sheets[:6], 1):
            root = ET.fromstring(zf.read(sname))
            rows: list[str] = []
            for row in root.iter():
                if not row.tag.endswith("}row"):
                    continue
                vals: list[str] = []
                for c in row:
                    if not c.tag.endswith("}c"):
                        continue
                    ctype = c.attrib.get("t", "")
                    if ctype == "inlineStr":
                        val = "".join(el.text for el in c.iter() if el.tag.endswith("}t") and el.text)
                    else:
                        v_el = next((el for el in c if el.tag.endswith("}v")), None)
                        val = ""
                        if v_el is not None and v_el.text is not None:
                            if ctype == "s":
                                try:
                                    val = shared[int(v_el.text)]
                                except (ValueError, IndexError):
                                    val = v_el.text
                            else:
                                val = v_el.text
                    vals.append(val.replace("\n", " ").strip())
                if any(vals):
                    rows.append(" | ".join(vals))
                if len(rows) >= 200:
                    rows.append("…（表格行数较多，已节选前 200 行）")
                    break
            if rows:
                out.append(f"[工作表 {idx}]\n" + "\n".join(rows))
        return "\n\n".join(out)


def _extract_pptx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        slides = sorted(
            (n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.search(r"(\d+)", Path(n).stem).group(1)),
        )
        out: list[str] = []
        for idx, sname in enumerate(slides[:60], 1):
            root = ET.fromstring(zf.read(sname))
            texts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
            if texts:
                out.append(f"[第 {idx} 页]\n" + "\n".join(texts))
        return "\n\n".join(out)


def _extract_pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return "（未能加载 PDF 解析库 pypdf，无法提取文字）"
    reader = PdfReader(str(path))
    pages = [
        f"[第 {idx} 页]\n{(page.extract_text() or '').strip()}"
        for idx, page in enumerate(reader.pages[:80], 1)
        if (page.extract_text() or "").strip()
    ]
    return "\n\n".join(pages) if pages else "（该 PDF 可能是纯扫描图片，未提取到可选中文字）"


def extract_attachment_text(path: Path, filename: str) -> tuple[str, bool]:
    ext = Path(filename).suffix.lower()
    text = ""
    try:
        if ext == ".pdf":
            text = _extract_pdf_text(path)
        elif ext == ".docx":
            text = _extract_docx_text(path)
        elif ext == ".xlsx":
            text = _extract_xlsx_text(path)
        elif ext == ".pptx":
            text = _extract_pptx_text(path)
        elif ext in TEXT_EXTS:
            text = _decode_text_bytes(path.read_bytes())
        else:
            raw = path.read_bytes()
            text = _decode_text_bytes(raw) if b"\x00" not in raw[:4096] else f"（不支持直接解析的二进制文件格式 {ext or '未知'}）"
    except Exception as exc:
        text = f"（附件解析失败：{exc}）"
    text = text.strip()
    truncated = len(text) > MAX_DOC_CHARS
    if truncated:
        text = text[:MAX_DOC_CHARS].rstrip() + "\n…（文档较长，已截断至前 18,000 字）"
    return text, truncated


def save_uploaded_attachment(filename: str, mime_type: str, data_base64: str) -> dict[str, Any]:
    """Decode, store, and extract content from an uploaded attachment."""
    raw_name = Path(filename or "file").name.strip() or "file"
    ext = Path(raw_name).suffix.lower()
    if "," in data_base64 and data_base64.startswith("data:"):
        data_base64 = data_base64.split(",", 1)[1]
    try:
        raw = base64.b64decode(data_base64, validate=False)
    except Exception as exc:
        raise ValueError(f"附件编码无效：{exc}") from exc
    if not raw:
        raise ValueError("附件内容为空")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("单个附件不能超过 20 MB")

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    att_id = uuid.uuid4().hex[:10]
    safe_ext = re.sub(r"[^a-z0-9.]", "", ext)[:10]
    stored_name = f"{att_id}{safe_ext}"
    dest = UPLOADS_DIR / stored_name
    dest.write_bytes(raw)

    guessed_mime = (mime_type or "").strip() or (mimetypes.guess_type(raw_name)[0] or "application/octet-stream")
    is_image = guessed_mime.startswith("image/") or ext in IMAGE_EXTS
    extracted_text, truncated = ("", False) if is_image else extract_attachment_text(dest, raw_name)
    return {
        "id": att_id,
        "name": raw_name,
        "stored_name": stored_name,
        "path": str(dest),
        "url": f"/api/uploads/{stored_name}",
        "mime_type": guessed_mime,
        "size": len(raw),
        "kind": "image" if is_image else "document",
        "extracted_text": extracted_text,
        "truncated": truncated,
    }


def collect_message_image_paths(messages: list[dict[str, Any]], max_images: int = 6) -> list[str]:
    """Collect existing local image paths from discussion messages (newest first)."""
    paths: list[str] = []
    seen: set[str] = set()
    for msg in reversed(messages):
        for att in reversed(msg.get("attachments") or []):
            if not isinstance(att, dict) or att.get("kind") != "image":
                continue
            raw_path = att.get("path") or (str(UPLOADS_DIR / att["stored_name"]) if att.get("stored_name") else "")
            if not raw_path or raw_path in seen:
                continue
            p = Path(raw_path)
            if p.is_file():
                seen.add(raw_path)
                paths.append(str(p))
                if len(paths) >= max_images:
                    return list(reversed(paths))
    return list(reversed(paths))
