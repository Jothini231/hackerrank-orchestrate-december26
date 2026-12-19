"""Optional LLM client with temperature=0, Pydantic JSON validation, retries, and on-disk caching.

Hard Rules 4.3, 4.4, 4.16, Section 9.4, Section 10:
- Secrets are read exclusively from environment variables (never hardcoded or logged).
- Temperature 0, JSON-only outputs validated strictly with Pydantic.
- On-disk cache keyed by `(cache_scope_id, prompt_hash)`.
- Invalid JSON / schema mismatch retried up to `max_retries=2`, then gracefully returns `None`
  so the deterministic planner uses templated wording without failing the case.
- Uses Python standard-library `urllib.request` so no extra heavyweight SDK dependency is needed
  and calls can be cleanly mocked or disabled (`--no-llm`).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional, Type, TypeVar

from pydantic import BaseModel, Field, ValidationError

from agent.trace import LLMCallRecord

T = TypeVar("T", bound=BaseModel)

_CODE_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _CODE_DIR.parent

_PROVIDER_DEFAULT_MODELS: dict[str, tuple[str, str, str]] = {
    # provider -> (narrative_model, vision_model, judge_model)
    "anthropic": ("claude-haiku-4-5", "claude-sonnet-4-5", "claude-haiku-4-5"),
    "gemini": ("gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"),
    "openai": ("gpt-4o-mini", "gpt-4o", "gpt-4o-mini"),
}


def load_dotenv_files() -> None:
    """Load key=value pairs from repo-root `.env` and `code/.env` without overwriting existing env vars."""
    for env_path in (_REPO_ROOT / ".env", _CODE_DIR / ".env"):
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[len("export ") :].strip()
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                if key:
                    os.environ.setdefault(key, val)
        except OSError:
            continue


def _detect_provider_from_env() -> str:
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return "anthropic"
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return "gemini"
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return "openai"
    return "none"


# ---------------------------------------------------------------------------
# Appendix A & B Pydantic Output Schemas
# ---------------------------------------------------------------------------


class ProposedComparisonText(BaseModel):
    arms: list[str] | str = ""
    changes: list[str] | str = ""
    fixed: list[str] | str = ""
    decision_rule: str = ""


class NarrativeLLMOutput(BaseModel):
    rationale: str = Field(min_length=10)
    proposed_comparison_text: Optional[ProposedComparisonText] = None


class CreativeObservation(BaseModel):
    element: str
    locator: str
    why_it_matters: str


class CreativeRecLLM(BaseModel):
    action: str  # keep | edit | make | none
    element: str
    proposal: str
    evidence_ids: list[str] = Field(default_factory=list)
    attribution: str = "none"  # isolated | whole_ad | none


class ClearanceCheckLLM(BaseModel):
    evaluated: bool = False
    passed: Optional[bool] = None
    reason: str = ""


class CreativeInspectLLMOutput(BaseModel):
    observations: list[CreativeObservation] = Field(default_factory=list)
    recommendation: CreativeRecLLM
    clearance_check: Optional[ClearanceCheckLLM] = None
    confidence: str = "low"
    insufficient_evidence_reason: Optional[str] = None


# ---------------------------------------------------------------------------
# Prompt loader & JSON extraction helper
# ---------------------------------------------------------------------------


def load_system_prompt(prompt_path: Path) -> str:
    """Extract the ## SYSTEM and ## OUTPUT SCHEMA sections from a versioned prompt Markdown file."""
    text = prompt_path.read_text(encoding="utf-8")
    sys_m = re.search(r"## SYSTEM\s*\n+(.*?)(?:\n## |\Z)", text, re.S)
    out_m = re.search(r"## OUTPUT SCHEMA[^\n]*\n+(.*?)(?:\n## |\Z)", text, re.S)
    parts: list[str] = []
    if sys_m:
        parts.append(sys_m.group(1).strip())
    if out_m:
        parts.append("Return ONLY a valid JSON object matching this exact schema:\n" + out_m.group(1).strip())
    return "\n\n".join(parts) if parts else text.strip()


def extract_json_object(raw_text: str) -> str:
    """Strip markdown code fences if present and extract the outermost JSON object."""
    s = (raw_text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
        s = s.strip()
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        return s[start : end + 1]
    return s


# ---------------------------------------------------------------------------
# On-disk cache + multi-provider JSON client
# ---------------------------------------------------------------------------


class LLMClient:
    """Temperature-0 JSON-validated LLM client with on-disk caching and retry fallback."""

    def __init__(
        self,
        enabled: bool = True,
        provider: Optional[str] = None,
        narrative_model: Optional[str] = None,
        vision_model: Optional[str] = None,
        judge_model: Optional[str] = None,
        cache_dir: Optional[Path] = None,
        timeout_seconds: int = 90,
        max_retries: int = 2,
        transport: Optional[Callable[[str, str, str, str, list[dict[str, Any]]], tuple[str, int, int]]] = None,
    ):
        if enabled and transport is None:
            load_dotenv_files()

        raw_prov = (provider if provider is not None else os.environ.get("LLM_PROVIDER", "")).strip().lower()
        if not raw_prov or raw_prov == "auto":
            self.provider = _detect_provider_from_env() if (enabled and transport is None) else (raw_prov or "none")
        else:
            self.provider = raw_prov

        def_nar, def_vis, def_jdg = _PROVIDER_DEFAULT_MODELS.get(
            self.provider, ("claude-haiku-4-5", "claude-sonnet-4-5", "claude-haiku-4-5")
        )
        self.narrative_model = narrative_model or os.environ.get("LLM_NARRATIVE_MODEL", "").strip() or def_nar
        self.vision_model = vision_model or os.environ.get("LLM_VISION_MODEL", "").strip() or def_vis
        self.judge_model = judge_model or os.environ.get("LLM_JUDGE_MODEL", "").strip() or def_jdg
        self.timeout_seconds = int(os.environ.get("LLM_TIMEOUT_SECONDS", str(timeout_seconds)))
        self.max_retries = max_retries
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._transport = transport

        # Auto-disable cleanly if no credentials/transport are configured
        if not enabled or self.provider in ("", "none"):
            self.enabled = False
        elif self._transport is not None:
            self.enabled = True
        else:
            self.enabled = bool(self._api_key())

    def _api_key(self) -> str:
        if self.provider == "anthropic":
            return os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if self.provider == "openai":
            return os.environ.get("OPENAI_API_KEY", "").strip()
        if self.provider == "gemini":
            return os.environ.get("GEMINI_API_KEY", "").strip()
        return ""

    def _cache_key(self, scope_key: str, model: str, system_prompt: str, user_payload: str) -> str:
        h = hashlib.sha256(f"{self.provider}|{model}|{system_prompt}|{user_payload}".encode("utf-8")).hexdigest()[:24]
        safe_scope = re.sub(r"[^A-Za-z0-9_.-]+", "_", scope_key)[:64]
        return f"{safe_scope}__{h}.json"

    def call_json(
        self,
        *,
        case_id: str,
        cache_scope_id: str,
        purpose: str,
        model: str,
        system_prompt: str,
        user_payload: dict[str, Any],
        response_model: Type[T],
        image_paths: Optional[list[Path]] = None,
    ) -> tuple[Optional[T], list[LLMCallRecord]]:
        """Invoke the LLM expecting strict JSON validated by `response_model`.

        Returns `(parsed_model_or_None, call_records)`. Never raises on invalid JSON
        or network unavailability — retries up to `self.max_retries` then returns `None`.
        """
        calls: list[LLMCallRecord] = []
        if not self.enabled:
            return None, calls

        payload_str = json.dumps(user_payload, ensure_ascii=False, sort_keys=True)
        cache_file = (
            self.cache_dir / self._cache_key(cache_scope_id, model, system_prompt, payload_str)
            if self.cache_dir is not None
            else None
        )

        # 1. Check on-disk cache first
        if cache_file is not None and cache_file.is_file():
            try:
                cached_obj = json.loads(cache_file.read_text(encoding="utf-8"))
                parsed = response_model.model_validate(cached_obj["parsed"])
                calls.append(
                    LLMCallRecord(
                        timestamp=datetime.now().isoformat(timespec="seconds"),
                        case_id=case_id,
                        purpose=purpose,
                        provider=self.provider,
                        model=model,
                        input_tokens=0,
                        output_tokens=0,
                        cached=True,
                        success=True,
                    )
                )
                return parsed, calls
            except Exception:
                # Corrupt cache entry -> fall through and recompute
                pass

        # Encode any attached media files (only existing files; never invent missing assets)
        images_b64: list[dict[str, Any]] = []
        for p in image_paths or []:
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf in (".jpg", ".jpeg", ".png"):
                mime = "image/png" if suf == ".png" else "image/jpeg"
                images_b64.append(
                    {
                        "filename": p.name,
                        "media_type": mime,
                        "data": base64.b64encode(p.read_bytes()).decode("ascii"),
                    }
                )
            elif suf == ".mp4" and self.provider == "gemini" and p.stat().st_size <= 18_000_000:
                images_b64.append(
                    {
                        "filename": p.name,
                        "media_type": "video/mp4",
                        "data": base64.b64encode(p.read_bytes()).decode("ascii"),
                    }
                )

        # 2. Call provider with up to `max_retries` retries on invalid JSON/schema
        last_error = ""
        for attempt in range(self.max_retries + 1):
            prompt_body = payload_str
            if attempt > 0 and last_error:
                prompt_body = (
                    f"{payload_str}\n\nPREVIOUS OUTPUT WAS INVALID JSON/SCHEMA ({last_error}). "
                    "Return ONLY a single valid JSON object matching the exact schema."
                )
            try:
                raw_text, in_tok, out_tok = self._dispatch(
                    model=model,
                    system_prompt=system_prompt,
                    user_text=prompt_body,
                    images=images_b64,
                )
            except Exception as exc:
                calls.append(
                    LLMCallRecord(
                        timestamp=datetime.now().isoformat(timespec="seconds"),
                        case_id=case_id,
                        purpose=purpose,
                        provider=self.provider,
                        model=model,
                        input_tokens=0,
                        output_tokens=0,
                        cached=False,
                        success=False,
                        error=f"transport_error: {type(exc).__name__}: {exc}",
                    )
                )
                return None, calls

            try:
                extracted = extract_json_object(raw_text)
                data = json.loads(extracted)
                parsed = response_model.model_validate(data)
                calls.append(
                    LLMCallRecord(
                        timestamp=datetime.now().isoformat(timespec="seconds"),
                        case_id=case_id,
                        purpose=purpose,
                        provider=self.provider,
                        model=model,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        cached=False,
                        success=True,
                    )
                )
                if cache_file is not None:
                    cache_file.write_text(
                        json.dumps(
                            {
                                "provider": self.provider,
                                "model": model,
                                "parsed": parsed.model_dump(mode="json"),
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                return parsed, calls
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                calls.append(
                    LLMCallRecord(
                        timestamp=datetime.now().isoformat(timespec="seconds"),
                        case_id=case_id,
                        purpose=purpose,
                        provider=self.provider,
                        model=model,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        cached=False,
                        success=False,
                        error=f"invalid_json_attempt_{attempt + 1}: {last_error}",
                    )
                )

        return None, calls

    def _dispatch(
        self,
        *,
        model: str,
        system_prompt: str,
        user_text: str,
        images: list[dict[str, Any]],
    ) -> tuple[str, int, int]:
        if self._transport is not None:
            return self._transport(self.provider, model, system_prompt, user_text, images)
        if self.provider == "anthropic":
            return self._call_anthropic(model, system_prompt, user_text, images)
        if self.provider == "openai":
            return self._call_openai(model, system_prompt, user_text, images)
        if self.provider == "gemini":
            return self._call_gemini(model, system_prompt, user_text, images)
        raise RuntimeError(f"Unsupported LLM_PROVIDER: {self.provider}")

    def _call_anthropic(
        self, model: str, system_prompt: str, user_text: str, images: list[dict[str, Any]]
    ) -> tuple[str, int, int]:
        content: list[dict[str, Any]] = []
        for img in images:
            content.append(
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": img["media_type"], "data": img["data"]},
                }
            )
        content.append({"type": "text", "text": user_text})
        body = {
            "model": model,
            "max_tokens": 1024,
            "temperature": 0,
            "system": system_prompt,
            "messages": [{"role": "user", "content": content}],
        }
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": self._api_key(),
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        usage = data.get("usage", {})
        return text, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))

    def _call_openai(
        self, model: str, system_prompt: str, user_text: str, images: list[dict[str, Any]]
    ) -> tuple[str, int, int]:
        user_content: list[dict[str, Any]] = [{"type": "text", "text": user_text}]
        for img in images:
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{img['media_type']};base64,{img['data']}"},
                }
            )
        body = {
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key()}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        return text, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))

    def _call_gemini(
        self, model: str, system_prompt: str, user_text: str, images: list[dict[str, Any]]
    ) -> tuple[str, int, int]:
        parts: list[dict[str, Any]] = [{"text": user_text}]
        for img in images:
            parts.append({"inline_data": {"mime_type": img["media_type"], "data": img["data"]}})
        gen_cfg: dict[str, Any] = {"temperature": 0, "responseMimeType": "application/json"}
        if "flash-preview" in model:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 512}
        body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": gen_cfg,
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        backoffs = (5.0, 15.0, 35.0)
        for attempt in range(len(backoffs) + 1):
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": self._api_key(),
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 500, 502, 503, 504) and attempt < len(backoffs):
                    time.sleep(backoffs[attempt])
                    continue
                raise
            except urllib.error.URLError:
                if attempt < len(backoffs):
                    time.sleep(backoffs[attempt])
                    continue
                raise
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        usage = data.get("usageMetadata", {})
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0)) + int(usage.get("thoughtsTokenCount", 0))
        return text, in_tok, out_tok
