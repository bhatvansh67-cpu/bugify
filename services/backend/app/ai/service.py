"""High-level evidence-grounded explanation service backed strictly by local runtimes."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.ai.config import AIConfig, load_ai_config
from app.ai.contracts import LocalLLMProvider
from app.ai.exceptions import InferenceError, ModelNotFoundError
from app.ai.providers import create_provider
from app.ai.schemas import (
    RuntimeHealth,
    StructuredExplanationPayload,
    StructuredGenerationRequest,
)
from app.models import AnalysisRun, Commit, Explanation, Finding

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v2.0-local"


def _verify_references(
    cited: list[str],
    allowed_refs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for ref in allowed_refs:
        lookup[ref["id"].lower()] = ref
        lookup[ref["label"].lower()] = ref

    verified_list: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in cited:
        key = raw.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        matched = lookup.get(key)
        if matched is None:
            for ref in allowed_refs:
                if key in ref["label"].lower() or ref["label"].lower() in key:
                    matched = ref
                    break
        if matched is not None:
            verified_list.append({**matched, "verified": True})
        else:
            verified_list.append({"type": "unverified", "id": raw, "label": raw, "verified": False})

    if not verified_list:
        return [{**ref, "verified": True} for ref in allowed_refs[:8]]
    return verified_list


def build_deterministic_explanation(
    commit: Commit,
    findings: list[Finding],
    target_finding: Finding | None = None,
    reason: str = "Local LLM runtime is unavailable; deterministic evidence summary preserved.",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    refs: list[dict[str, Any]] = [
        {"type": "commit", "id": commit.id, "label": commit.sha[:7], "verified": True}
    ]
    observations: list[str] = [
        f"Commit {commit.sha[:7]} touched {len(commit.changed_files or [])} file(s): {commit.message.splitlines()[0][:100]}."
    ]
    hypotheses: list[str] = []
    actions: list[str] = []

    if target_finding is not None:
        refs.append(
            {
                "type": "finding",
                "id": target_finding.id,
                "label": f"{target_finding.file_path}:{target_finding.start_line}",
                "verified": True,
            }
        )
        observations.append(
            f"[{target_finding.rule_id}] {target_finding.title} at {target_finding.file_path}:{target_finding.start_line}."
        )
        if target_finding.evidence_basis == "inferred":
            hypotheses.append(f"Potential concern (inferred): {target_finding.description}")
        else:
            observations.append(f"Observed pattern: {target_finding.description}")
        if target_finding.suggested_action:
            actions.append(f"Unverified suggestion (human review required): {target_finding.suggested_action}")
        summary = f"Deterministic evidence summary for {target_finding.rule_id} in {target_finding.file_path}."
        conf = target_finding.confidence
    else:
        for f in findings[:5]:
            refs.append({"type": "finding", "id": f.id, "label": f"{f.file_path}:{f.start_line}", "verified": True})
            observations.append(f"[{f.priority}] {f.rule_id}: {f.title} ({f.file_path}:{f.start_line}).")
        if not findings:
            observations.append("No static findings were reported by the active analyzer for this revision.")
        else:
            actions.append("Review open high/critical findings first and confirm or dismiss based on runtime behavior.")
        summary = f"Deterministic summary for commit {commit.sha[:7]} with {len(findings)} recorded finding(s)."
        conf = "medium" if findings else "uncertain"

    content = {
        "summary": summary,
        "observations": observations,
        "hypotheses": hypotheses,
        "suggested_actions": actions,
        "confidence": conf,
        "uncertainty": "No local LLM synthesis was executed; only directly observed evidence is summarized.",
        "limitations": [reason],
    }
    return content, refs


def get_ai_status(db: Session | None = None, provider: LocalLLMProvider | None = None) -> dict[str, Any]:
    """Return safe diagnostic status for the configured local runtime (no secrets)."""
    try:
        cfg = load_ai_config()
    except InferenceError as exc:
        return {
            "status": "misconfigured",
            "provider": "invalid",
            "base_url": "",
            "configured_model": "",
            "model_available": False,
            "installed_models": [],
            "loaded_models": [],
            "max_concurrency": 1,
            "message": str(exc),
            "guidance": "Check LLM_PROVIDER, LLM_BASE_URL, and LLM_MODEL in your environment configuration.",
            "last_inference": None,
        }
    except ValueError as exc:
        return {
            "status": "misconfigured",
            "provider": "ollama",
            "base_url": "",
            "configured_model": "",
            "model_available": False,
            "installed_models": [],
            "loaded_models": [],
            "max_concurrency": 1,
            "message": str(exc),
            "guidance": "Fix invalid AI configuration values in .env.",
            "last_inference": None,
        }

    llm = provider or create_provider(cfg)
    health: RuntimeHealth = llm.check_health()

    last_inf = None
    if db is not None:
        latest_exp = db.scalar(select(Explanation).order_by(desc(Explanation.created_at)).limit(1))
        if latest_exp is not None:
            last_inf = {
                "id": latest_exp.id,
                "status": latest_exp.status,
                "model_id": latest_exp.model_id,
                "error_message": latest_exp.error_message,
                "created_at": latest_exp.created_at.isoformat(),
            }

    return {**health.model_dump(), "last_inference": last_inf}


def generate_explanation(
    db: Session,
    *,
    analysis: AnalysisRun,
    findings: list[Finding],
    target_finding: Finding | None = None,
    provider: LocalLLMProvider | None = None,
    config: AIConfig | None = None,
) -> Explanation:
    """Generate and persist an evidence-grounded Explanation via local inference only."""
    commit = analysis.commit
    try:
        cfg = (config or load_ai_config()).validate()
        llm = provider or create_provider(cfg)
    except (InferenceError, ValueError) as exc:
        content, refs = build_deterministic_explanation(
            commit,
            findings,
            target_finding,
            reason=f"Local AI configuration invalid ({exc}); deterministic evidence preserved.",
        )
        exp = Explanation(
            analysis_id=analysis.id,
            finding_id=target_finding.id if target_finding else None,
            model_id="deterministic-fallback",
            prompt_version=PROMPT_VERSION,
            status="failed",
            evidence_references=refs,
            content=content,
            token_usage={},
            error_message=str(exc)[:400],
        )
        db.add(exp)
        db.commit()
        db.refresh(exp)
        return exp

    allowed_refs: list[dict[str, Any]] = [
        {"type": "commit", "id": commit.id, "label": commit.sha[:7]},
        {"type": "commit", "id": commit.id, "label": commit.sha},
    ]
    context_lines = [
        f"Commit SHA: {commit.sha}",
        f"Message: {commit.message}",
        f"Changed files ({len(commit.changed_files or [])}): "
        + ", ".join(f.get("path", "") for f in (commit.changed_files or [])[:20]),
    ]
    for f in (commit.changed_files or [])[:20]:
        if f.get("path"):
            allowed_refs.append({"type": "file", "id": f["path"], "label": f["path"]})

    scoped_findings = [target_finding] if target_finding else findings[:10]
    for f in scoped_findings:
        allowed_refs.append({"type": "finding", "id": f.id, "label": f"{f.file_path}:{f.start_line}"})
        snippet = (
            f.evidence[:400]
            if cfg.include_code_context
            else "[code snippet omitted by INCLUDE_CODE_IN_LOCAL_PROMPTS=false]"
        )
        context_lines.append(
            f"- Finding {f.rule_id} [{f.category}/{f.priority}/{f.evidence_basis}] "
            f"at {f.file_path}:{f.start_line}: {f.title} | Evidence: {snippet}"
        )

    bounded_context = "\n".join(context_lines)[: cfg.max_context_chars]

    system_prompt = (
        "You are an evidence-grounded code intelligence assistant running on a local model. "
        "Return ONLY valid JSON with keys: summary (string), observations (string[]), "
        "hypotheses (string[]), evidence_references (string[]), suggested_actions (string[]), "
        "confidence ('high'|'medium'|'low'|'uncertain'), uncertainty (string), limitations (string[]). "
        "Do NOT invent file paths, commit SHAs, or test results. Clearly label hypotheses and unverified suggestions."
    )
    user_prompt = f"Analyze strictly using this evidence:\n\n{bounded_context}"

    try:
        resp = llm.generate_structured(
            StructuredGenerationRequest(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                json_schema=StructuredExplanationPayload.model_json_schema(),
                model=cfg.model,
                temperature=cfg.temperature,
            )
        )
        validated = StructuredExplanationPayload.model_validate(resp.parsed)
        verified_refs = _verify_references(validated.evidence_references, allowed_refs)

        exp = Explanation(
            analysis_id=analysis.id,
            finding_id=target_finding.id if target_finding else None,
            model_id=resp.model_id,
            prompt_version=PROMPT_VERSION,
            status="completed",
            evidence_references=verified_refs,
            content={
                "summary": validated.summary,
                "observations": validated.observations,
                "hypotheses": validated.hypotheses,
                "suggested_actions": validated.suggested_actions,
                "confidence": validated.confidence
                if validated.confidence in {"high", "medium", "low", "uncertain"}
                else "uncertain",
                "uncertainty": validated.uncertainty,
                "limitations": validated.limitations,
            },
            token_usage=resp.token_usage,
        )
        db.add(exp)
        db.commit()
        db.refresh(exp)
        return exp
    except ModelNotFoundError as exc:
        logger.warning("Configured local model missing", extra={"analysis_id": analysis.id, "ai_status": "unavailable"})
        content, refs = build_deterministic_explanation(commit, findings, target_finding, reason=str(exc))
        exp = Explanation(
            analysis_id=analysis.id,
            finding_id=target_finding.id if target_finding else None,
            model_id="deterministic-fallback",
            prompt_version=PROMPT_VERSION,
            status="unavailable",
            evidence_references=refs,
            content=content,
            token_usage={},
            error_message=str(exc)[:400],
        )
        db.add(exp)
        db.commit()
        db.refresh(exp)
        return exp
    except (InferenceError, ValidationError, Exception) as exc:
        status_val = "unavailable" if getattr(exc, "code", "") == "runtime_unavailable" else "failed"
        logger.warning(
            "Local AI explanation failed; deterministic findings preserved",
            extra={"analysis_id": analysis.id, "ai_status": status_val},
        )
        content, refs = build_deterministic_explanation(
            commit,
            findings,
            target_finding,
            reason=f"Local LLM generation {status_val} ({type(exc).__name__}); deterministic evidence preserved.",
        )
        exp = Explanation(
            analysis_id=analysis.id,
            finding_id=target_finding.id if target_finding else None,
            model_id="deterministic-fallback",
            prompt_version=PROMPT_VERSION,
            status=status_val,
            evidence_references=refs,
            content=content,
            token_usage={},
            error_message=str(exc)[:400],
        )
        db.add(exp)
        db.commit()
        db.refresh(exp)
        return exp
