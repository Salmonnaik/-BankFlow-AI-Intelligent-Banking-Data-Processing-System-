from __future__ import annotations

import asyncio
import json
import logging
from typing import Literal

from pydantic import BaseModel

from app.core.config import settings
from app.models import ValidationError
from app.schemas import GeminiDiagnosis
from app.services.validation import REQUIRED_COLUMNS

log = logging.getLogger("bankflow.gemini")

class GeminiAnalysisResult(BaseModel):
    status: Literal["ok", "unavailable", "error"]
    model: str | None = None
    analysis: GeminiDiagnosis | None = None
    message: str | None = None


_RULES = {
    "SCHEMA_MISMATCH": "Required file columns are missing; only a corrected file can resolve this issue.",
    "FUTURE_TIMESTAMP": "The timestamp is more than one day ahead of the validator's current UTC time.",
    "INVALID_AMOUNT": "The amount could not be parsed as a finite decimal number.",
    "AMOUNT_NOT_POSITIVE": "Amounts must be greater than zero.",
    "MISSING_AMOUNT": "A required amount was empty.",
    "INVALID_CURRENCY": "Currency must be a supported ISO 4217 code.",
    "MISSING_CURRENCY": "A required currency value was empty.",
    "INVALID_TRANSACTION_TYPE": "Transaction type must match a supported category.",
    "MISSING_TYPE": "A required transaction type was empty.",
    "MISSING_TRANSACTION_ID": "A transaction ID is required.",
    "DUPLICATE_TRANSACTION_ID": "Transaction IDs must be unique within the uploaded file.",
    "MISSING_ACCOUNT": "An account number is required.",
    "ACCOUNT_FORMAT": "Account numbers must contain 6 to 20 digits; spaces and dashes are not accepted.",
    "INVALID_ACCOUNT_NUMBER": "Account numbers must contain 6 to 20 digits.",
    "MISSING_TIMESTAMP": "A transaction timestamp is required.",
    "INVALID_TIMESTAMP": "The timestamp did not match a recognized date format.",
    "TIMESTAMP_FORMAT": "Timestamps must use ISO 8601 format.",
    "AMOUNT_FORMAT": "Amounts must be plain finite decimal values without symbols or grouping separators.",
}


def _build_prompt(error: ValidationError, file_type: str | None = None) -> tuple[str, str | None]:
    safe_candidate = error.suggested_value if error.field_name in {"currency", "transaction_type"} else None
    rule = _RULES.get(error.error_code, "The deterministic validation engine rejected this field.")
    original_timestamp = error.original_value if error.error_code == "FUTURE_TIMESTAMP" else None
    schema_error = error.error_message if error.error_code == "SCHEMA_MISMATCH" else None
    timestamp_guidance = (
        "Never propose or invent a replacement transaction time. Ask the reviewer to verify the real source timestamp. "
        if error.error_code == "FUTURE_TIMESTAMP" else ""
    )
    prompt = (
        "You are a conservative data-quality explainer. Deterministic validation is authoritative. "
        "Return only JSON matching the supplied schema. Never invent missing transaction data, infer an account, "
        "amount, transaction ID, or timestamp, and never claim a correction has been applied. Use null for "
        "suggested_correction unless the provided deterministic candidate is sufficient. A file-level schema "
        "mismatch requires uploading a corrected file, not changing a cell. "
        f"Error code: {error.error_code}. Field: {error.field_name or 'unknown'}. Scope: {error.scope}. "
        f"Row: {error.row_number if error.row_number is not None else 'file-level'}. File type: {file_type or 'unknown'}. "
        f"Required schema fields: {', '.join(REQUIRED_COLUMNS)}. "
        f"Schema validation detail: {schema_error or 'not applicable'}. "
        f"Deterministic rule: {rule}. Candidate available: {safe_candidate is not None}. "
        f"Candidate: {safe_candidate if safe_candidate is not None else 'not provided for privacy or insufficient evidence'}. "
        f"Original timestamp for this timestamp error only: {original_timestamp or 'not provided'}. "
        f"{timestamp_guidance}Explain likely cause, why the rule failed, potential impact, resolution steps, confidence, and human review."
    )
    return prompt, safe_candidate


def _generate_sync(prompt: str) -> GeminiDiagnosis:
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=settings.gemini_timeout_seconds * 1000),
    )
    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=GeminiDiagnosis,
                temperature=0.1,
            ),
        )
        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            return GeminiDiagnosis.model_validate(parsed)
        text = getattr(response, "text", None)
        if not text:
            raise ValueError("Gemini returned no structured content.")
        return GeminiDiagnosis.model_validate(json.loads(text))
    finally:
        client.close()


async def generate_gemini_error_analysis(error: ValidationError, file_type: str | None = None) -> GeminiAnalysisResult:
    api_key = settings.gemini_api_key
    if not api_key:
        return GeminiAnalysisResult(
            status="unavailable",
            model=settings.gemini_model,
            message="Gemini is not configured. Deterministic validation continues without AI suggestions.",
        )

    try:
        from google import genai  # noqa: F401
    except ImportError:  # pragma: no cover - optional dependency
        return GeminiAnalysisResult(
            status="unavailable",
            model=settings.gemini_model,
            message="Gemini SDK is not installed. Deterministic validation remains available.",
        )

    prompt, safe_candidate = _build_prompt(error, file_type)
    try:
        analysis = await asyncio.wait_for(
            asyncio.to_thread(_generate_sync, prompt),
            timeout=settings.gemini_timeout_seconds + 1,
        )
        analysis.suggested_correction = safe_candidate
        if error.scope == "file":
            analysis.suggested_correction = None
            analysis.human_review_required = True
        if error.error_code == "FUTURE_TIMESTAMP":
            analysis.suggested_correction = None
            analysis.human_review_required = True
            source_verification = "Verify the transaction time with the source system; do not infer a replacement timestamp."
            if source_verification not in analysis.recommended_resolution_steps:
                analysis.recommended_resolution_steps.append(source_verification)
                analysis.recommended_resolution_steps = analysis.recommended_resolution_steps[:6]
        return GeminiAnalysisResult(
            status="ok",
            model=settings.gemini_model,
            analysis=analysis,
        )
    except TimeoutError:
        return GeminiAnalysisResult(
            status="error", model=settings.gemini_model,
            message="Gemini analysis timed out. Deterministic validation remains available.",
        )
    except Exception as exc:  # pragma: no cover - external API failure path
        code = getattr(exc, "code", None)
        provider_status = getattr(exc, "status", None)
        log.warning("Gemini request failed (%s, code=%s)", type(exc).__name__, code)
        if code in {401, 403} or provider_status in {"UNAUTHENTICATED", "PERMISSION_DENIED"}:
            message = "Gemini credentials were rejected or lack permission. Check GEMINI_API_KEY and account access."
            status: Literal["unavailable", "error"] = "unavailable"
        elif code == 429 or provider_status == "RESOURCE_EXHAUSTED":
            message = "Gemini rate limit reached. Try the analysis again later."
            status = "unavailable"
        elif code == 404 or provider_status == "NOT_FOUND":
            message = "The configured Gemini model is unavailable or retired. Check GEMINI_MODEL against the account's model list."
            status = "unavailable"
        elif code == 400 or provider_status == "INVALID_ARGUMENT":
            message = "Gemini rejected the request format. Check the model's structured-output support."
            status = "error"
        elif isinstance(code, int) and code >= 500 or provider_status in {"INTERNAL", "UNAVAILABLE"}:
            message = "Gemini is temporarily unavailable. Try the analysis again later."
            status = "error"
        else:
            message = "Gemini analysis failed. Deterministic validation remains available."
            status = "error"
        return GeminiAnalysisResult(
            status=status,
            model=settings.gemini_model,
            message=message,
        )
