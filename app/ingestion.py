from pathlib import Path
from typing import Any
import io
import zipfile
import csv
import fitz
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError

SUPPORTED_EXTENSIONS = {'.pdf', '.docx', '.txt', '.md', '.csv'}
MAX_TEXT_CHARS = 2_000_000
MAX_UNITS = 10_000
MAX_PDF_PAGES = 500
MAX_DOCX_EXPANDED_BYTES = 64 * 1024 * 1024
MAX_DOCX_MEMBERS = 2000

def extract_file(filename: str, content: bytes) -> list[dict[str, Any]]:
    """Return bounded text units; malformed inputs are client errors."""
    try:
        return _extract_file(filename, content)
    except (fitz.FileDataError, fitz.EmptyFileError, zipfile.BadZipFile,
            PackageNotFoundError, XMLSyntaxError, csv.Error, UnicodeError, KeyError) as exc:
        raise ValueError("Malformed or unreadable document.") from exc


def _extract_file(filename: str, content: bytes) -> list[dict[str, Any]]:
    """Extract text units while preserving page, table, or CSV-row provenance."""
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{suffix}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
    units: list[dict[str, Any]] = []
    extracted_chars = 0

    def append_unit(text, metadata):
        nonlocal extracted_chars
        extracted_chars += len(text)
        if extracted_chars > MAX_TEXT_CHARS or len(units) >= MAX_UNITS:
            raise ValueError("Extracted document exceeds text/unit limits.")
        units.append({"text": text, "metadata": metadata})
    if suffix == '.pdf':
        with fitz.open(stream=content, filetype='pdf') as pdf:
            if pdf.needs_pass or len(pdf) > MAX_PDF_PAGES:
                raise ValueError("Encrypted PDF or page limit exceeded.")
            for page_number, page in enumerate(pdf, start=1):
                # Flatten visual line wraps inside text blocks while preserving block boundaries.
                blocks = page.get_text('blocks', sort=True)
                text = '\n\n'.join(' '.join(block[4].split()) for block in blocks
                                   if block[6] == 0 and block[4].strip()).strip()
                if text:
                    append_unit(text, {'page': page_number})
    elif suffix == '.docx':
        # DOCX is a ZIP package; reject oversized expanded packages before
        # passing them to the XML parser. This is a resource bound, not malware scanning.
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
            if len(members) > MAX_DOCX_MEMBERS or sum(m.file_size for m in members) > MAX_DOCX_EXPANDED_BYTES:
                raise ValueError("DOCX expanded package exceeds limit.")
        doc = Document(io.BytesIO(content))
        text = '\n'.join(p.text for p in doc.paragraphs if p.text.strip())
        if text:
            append_unit(text, {})
        for table_number, table in enumerate(doc.tables, start=1):
            rows = [' | '.join(cell.text.strip() for cell in row.cells) for row in table.rows]
            table_text = '\n'.join(rows).strip()
            if table_text:
                append_unit(table_text, {'table': table_number})
    elif suffix in {'.txt', '.md'}:
        text = content.decode('utf-8', errors='replace').strip()
        if text:
            append_unit(text, {})
    elif suffix == '.csv':
        # Stream logical records and retain their physical starting line.
        # A missing cell is different from an explicitly empty quoted cell.
        reader=csv.reader(io.StringIO(content.decode("utf-8-sig"),newline=""),strict=True)
        header=next(reader,None)
        if not header or any(not x.strip() for x in header) or len({x.strip() for x in header})!=len(header):
            raise ValueError("CSV requires unique non-empty headers.")
        while True:
            start_line=reader.line_num+1
            row=next(reader,None)
            if row is None:break
            if not row:continue
            if len(row)!=len(header):
                raise ValueError("CSV record width differs from header.")
            if len(units)>=MAX_UNITS:
                raise ValueError("CSV row limit exceeded.")
            text=" | ".join(f"{column}: {value}" for column,value in zip(header,row))
            append_unit(text,{"row":start_line})
    return units

def chunk_units(filename: str, units: list[dict[str, Any]], chunk_size: int, overlap: int):
    if chunk_size < 100:
        raise ValueError('chunk_size must be at least 100 characters')
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError('chunk overlap must be >= 0 and smaller than chunk size')
    chunks = []
    for unit_index, unit in enumerate(units):
        text = unit['text']
        base_metadata = {'source': filename, 'unit_index': unit_index, **unit.get('metadata', {})}
        start = 0
        while start < len(text):
            end = min(len(text), start + chunk_size)
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append({'text': chunk_text, 'metadata': {**base_metadata, 'chunk_start': start}})
            if end >= len(text):
                break
            start = end - overlap
    return chunks
