import csv
import io
import logging
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from uuid import uuid4

from langchain_text_splitters import RecursiveCharacterTextSplitter
from markitdown import MarkItDown

import openpyxl
import os
import re
from fastapi import HTTPException

from app.config import settings
from app.database.postgres import connect, execute, fetch_one
from app.services.rag_service import embed_texts, faq_retrieve, hybrid_retrieve, knowledge_retrieve, vector_literal

logger = logging.getLogger("app")

DEFAULT_SYSTEM_PROMPT = (
    "Bạn là ViMed, trợ lý hỏi đáp y khoa tiếng Việt. Thông tin chỉ để tham khảo, không thay thế bác sĩ. "
    "Không chẩn đoán hoặc kê đơn cá nhân. Khi có dấu hiệu cấp cứu, khuyên gọi 115 ngay. "
    "Nói rõ khi thiếu nguồn, không bịa dẫn chứng. Không yêu cầu dữ liệu định danh bệnh nhân."
)
UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", str(Path(__file__).resolve().parents[2] / "uploads"))).resolve()
MARKDOWN_CONVERTER = MarkItDown(enable_plugins=False)
MARKDOWN_SEPARATORS = ["\n# ", "\n## ", "\n### ", "\n\n", "\n", " ", ""]
TEXT_SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=1200,
    chunk_overlap=150,
    separators=MARKDOWN_SEPARATORS,
    keep_separator=True,
)

ALLOWED_EXTENSIONS = {".docx", ".pdf", ".xlsx", ".csv", ".txt"}
def _extract_faq_pairs_from_matrix(matrix: list[list[str]]) -> list[dict]:
    # Bỏ dòng đầu tiên (header), duyệt từ dòng 1 trở đi với 2 cột: Cột 0 = Câu hỏi, Cột 1 = Trả lời
    if not matrix or len(matrix) <= 1:
        return []

    results = []
    for row in matrix[1:]:
        if len(row) < 2:
            continue
        q = str(row[0]).strip() if row[0] is not None else ""
        a = str(row[1]).strip() if row[1] is not None else ""
        if q and a:
            results.append({"question": q, "answer": a})

    return results


def _parse_faq_csv(data: bytes) -> list[dict]:
    text = ""
    for enc in ("utf-8-sig", "utf-8", "cp1258", "latin1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        raise ValueError("Không thể giải mã nội dung file CSV")

    sample = text[:2048]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        delimiter = dialect.delimiter
    except Exception:
        if "\t" in sample and sample.count("\t") > sample.count(","):
            delimiter = "\t"
        elif ";" in sample and sample.count(";") > sample.count(","):
            delimiter = ";"

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    matrix = [row for row in reader if any(cell.strip() for cell in row)]
    return _extract_faq_pairs_from_matrix(matrix)


def _parse_faq_excel(data: bytes) -> list[dict]:
    if openpyxl is not None:
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
            sheet = wb.active
            matrix = []
            for row in sheet.iter_rows(values_only=True):
                matrix.append([str(c) if c is not None else "" for c in row])
            return _extract_faq_pairs_from_matrix(matrix)
        except Exception as exc:
            logger.warning("openpyxl parse lỗi (%s)", type(exc).__name__)

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            shared_strings = []
            if "xl/sharedStrings.xml" in z.namelist():
                tree = ET.fromstring(z.read("xl/sharedStrings.xml"))
                ns = {"w": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for si in tree.findall(".//w:si", ns) or tree.findall(".//si"):
                    t_nodes = si.findall(".//w:t", ns) or si.findall(".//t")
                    shared_strings.append("".join(t.text or "" for t in t_nodes))

            sheet_name = None
            for name in z.namelist():
                if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                    sheet_name = name
                    break
            if not sheet_name:
                raise ValueError("Không tìm thấy worksheet trong file Excel")

            sheet_tree = ET.fromstring(z.read(sheet_name))
            ns = {"w": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            rows = sheet_tree.findall(".//w:row", ns) or sheet_tree.findall(".//row")
            matrix = []
            for row in rows:
                c_nodes = row.findall("w:c", ns) or row.findall("c")
                row_vals = []
                for c in c_nodes:
                    cell_type = c.get("t")
                    v = c.find("w:v", ns) if c.find("w:v", ns) is not None else c.find("v")
                    val_str = v.text if (v is not None and v.text) else ""
                    if cell_type == "s" and val_str.isdigit():
                        idx = int(val_str)
                        val_str = shared_strings[idx] if idx < len(shared_strings) else ""
                    elif cell_type == "inlineStr":
                        t_node = c.find(".//w:t", ns) if c.find(".//w:t", ns) is not None else c.find(".//t")
                        val_str = t_node.text if (t_node is not None and t_node.text) else ""
                    row_vals.append(val_str)
                matrix.append(row_vals)
            return _extract_faq_pairs_from_matrix(matrix)
    except Exception as exc:
        raise ValueError(f"Không thể đọc file Excel: {exc}")


def parse_faq_table(filename: str, data: bytes) -> list[dict]:
    suffix = validate_upload(filename, data, {".csv", ".xlsx"})
    if suffix == ".csv":
        return _parse_faq_csv(data)
    elif suffix == ".xlsx":
        return _parse_faq_excel(data)
    raise ValueError(f"Chỉ hỗ trợ file Excel (.xlsx, .xls) hoặc .csv (file gửi: {suffix})")


def ensure_workspace(workspace_id: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", workspace_id):
        raise HTTPException(422, "workspace_id không hợp lệ")
    execute(
        "INSERT INTO workspaces (workspace_id, system_prompt) VALUES (%s, %s) ON CONFLICT (workspace_id) DO NOTHING",
        (workspace_id, DEFAULT_SYSTEM_PROMPT),
    )
    return fetch_one("SELECT * FROM workspaces WHERE workspace_id = %s", (workspace_id,))


def public(document: dict, *excluded: str) -> dict:
    return {k: v for k, v in document.items() if k not in (*excluded, "error", "file_path")}


def chunk_text(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    if size == 1200 and overlap == 150:
        return TEXT_SPLITTER.split_text(text.strip()) if text.strip() else []
    return RecursiveCharacterTextSplitter(
        chunk_size=size,
        chunk_overlap=overlap,
        separators=MARKDOWN_SEPARATORS,
        keep_separator=True,
    ).split_text(text.strip())


def reindex_knowledge(workspace_id: str, knowledge_id: str, content: str, expected_path: str | None = None) -> None:
    chunks = chunk_text(content)
    embeddings = embed_texts(workspace_id, chunks, "search_document")
    rows = [
        (workspace_id, knowledge_id, i, value, vector_literal(embeddings[i]))
        for i, value in enumerate(chunks)
    ]
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SELECT file_path FROM knowledge WHERE workspace_id = %s AND id = %s FOR UPDATE",
                       (workspace_id, knowledge_id))
        current = cursor.fetchone()
        if not current or (expected_path is not None and current["file_path"] != expected_path):
            return
        cursor.execute("DELETE FROM knowledge_chunks WHERE workspace_id = %s AND knowledge_id = %s", (workspace_id, knowledge_id))
        cursor.executemany(
            "INSERT INTO knowledge_chunks (workspace_id, knowledge_id, position, content, embedding) VALUES (%s, %s, %s, %s, %s::vector)",
            rows,
        )
        cursor.execute(
            "UPDATE knowledge SET content = %s, status = 'ready', error = NULL, updated_at = NOW() "
            "WHERE workspace_id = %s AND id = %s", (content, workspace_id, knowledge_id),
        )


def extract_document(path: Path | str) -> str:
    path = Path(path)
    if path.suffix in {".txt", ".csv"}:
        return path.read_text(encoding="utf-8-sig")
    if path.suffix == ".xlsx":
        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            return "\n".join(" | ".join(str(cell or "") for cell in row)
                             for sheet in workbook for row in sheet.iter_rows(values_only=True))
        finally:
            workbook.close()
    return (MARKDOWN_CONVERTER.convert(str(path)).text_content or "").strip()


def validate_upload(filename: str, data: bytes, allowed=ALLOWED_EXTENSIONS) -> str:
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Tệp vượt quá giới hạn kích thước")
    suffix = Path(filename).suffix.lower()
    if not data or suffix not in allowed:
        raise HTTPException(415, "Định dạng tệp không được hỗ trợ")
    valid = False
    if suffix == ".pdf":
        valid = data.startswith(b"%PDF-")
    elif suffix in {".docx", ".xlsx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                members = archive.infolist()
                names = set(archive.namelist())
                expected = "word/document.xml" if suffix == ".docx" else "xl/workbook.xml"
                valid = (expected in names and "[Content_Types].xml" in names
                         and sum(item.file_size for item in members) <= 50 * 1024 * 1024
                         and len(members) <= 2000)
        except zipfile.BadZipFile:
            pass
    else:
        try:
            valid = "\x00" not in data.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
    if not valid:
        raise HTTPException(415, "Nội dung tệp không khớp định dạng")
    return suffix


def process_document(workspace_id: str, knowledge_id: str, path: Path | str) -> None:
    path = Path(path)
    try:
        content = extract_document(path)
        if not content.strip():
            raise ValueError("Tài liệu không có nội dung văn bản sau khi trích xuất")
        reindex_knowledge(workspace_id, knowledge_id, content, expected_path=str(path))
    except Exception as exc:
        logger.error("Lỗi xử lý tài liệu (%s)", type(exc).__name__)
        execute(
            "UPDATE knowledge SET status = 'failed', error = %s, updated_at = NOW() WHERE workspace_id = %s AND id = %s AND file_path = %s",
            ("Không thể xử lý tài liệu", workspace_id, knowledge_id, str(path)),
        )


def save_upload(workspace_id: str, knowledge_id: str, filename: str, data: bytes) -> Path:
    suffix = validate_upload(filename, data)
    directory = UPLOAD_ROOT / workspace_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid4().hex}{suffix}"
    path.write_bytes(data)
    return path


def create_text_knowledge(workspace_id: str, title: str, content: str) -> dict:
    ensure_workspace(workspace_id)
    knowledge_id = str(uuid4())
    execute(
        "INSERT INTO knowledge (id, workspace_id, type, title, content, status) VALUES (%s, %s, 'text', %s, %s, 'processing')",
        (knowledge_id, workspace_id, title, content),
    )
    try:
        reindex_knowledge(workspace_id, knowledge_id, content)
    except Exception:
        execute(
            "UPDATE knowledge SET status = 'failed', error = %s, updated_at = NOW() WHERE workspace_id = %s AND id = %s",
            ("Không thể xử lý tài liệu", workspace_id, knowledge_id),
        )
    return public(fetch_one("SELECT * FROM knowledge WHERE workspace_id = %s AND id = %s", (workspace_id, knowledge_id)))


def retrieve_context(
    workspace_id: str,
    query: str,
    limit: int = 6,
    trace_id: str | None = None,
    route: str = "hybrid",
) -> str:
    retrieve = {
        "faq": faq_retrieve,
        "knowledge": knowledge_retrieve,
        "hybrid": hybrid_retrieve,
        "chat": lambda *_args, **_kwargs: [],
        "web_search": lambda *_args, **_kwargs: [],
    }.get(route, hybrid_retrieve)
    return "\n\n---\n\n".join(item["content"] for item in retrieve(workspace_id, query, trace_id=trace_id)[:limit])
