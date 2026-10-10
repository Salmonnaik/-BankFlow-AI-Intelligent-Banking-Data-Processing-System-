"""File parsing. Everything is read as strings so that validation, not pandas, decides what is valid."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd

ALLOWED_EXTENSIONS = {".csv": "csv", ".json": "json", ".xlsx": "excel", ".xls": "excel"}


class ParseError(Exception):
    pass


def detect_file_type(filename: str) -> str | None:
    return ALLOWED_EXTENSIONS.get(Path(filename).suffix.lower())


def parse_file(path: str, file_type: str) -> pd.DataFrame:
    try:
        if file_type == "csv":
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig", skipinitialspace=True)
        elif file_type == "excel":
            df = pd.read_excel(path, dtype=str, keep_default_na=False)
        elif file_type == "json":
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                for key in ("transactions", "records", "data", "items"):
                    if isinstance(data.get(key), list):
                        data = data[key]
                        break
            if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
                raise ParseError("JSON must be an array of objects (or an object holding one under 'transactions').")
            df = pd.DataFrame(data).astype(str) if data else pd.DataFrame()
        else:
            raise ParseError(f"Unsupported file type '{file_type}'.")
    except ParseError:
        raise
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError, OSError) as exc:
        raise ParseError(f"The file could not be read as {file_type.upper()}: {str(exc)[:200]}") from exc
    except Exception as exc:  # openpyxl/xlrd raise assorted types for corrupt workbooks
        raise ParseError(f"The file could not be read as {file_type.upper()}: {type(exc).__name__}") from exc
    if df.empty and len(df.columns) == 0:
        raise ParseError("The file is empty.")
    return df


def sniff_matches_extension(head: bytes, file_type: str) -> bool:
    """Cheap content check so a renamed binary can't pass as CSV/JSON."""
    if file_type == "excel":
        return head[:4] == b"PK\x03\x04" or head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    if b"\x00" in head:
        return False
    return True


def df_to_bytes_preview(df: pd.DataFrame) -> bytes:  # pragma: no cover - debugging helper
    buf = io.BytesIO()
    df.head().to_csv(buf, index=False)
    return buf.getvalue()
