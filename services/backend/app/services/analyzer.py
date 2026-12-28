from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.models import FileRevision, Finding
from app.services.context_engine import find_enclosing_symbol


@dataclass
class NormalizedFinding:
    category: str  # functional_correctness | complexity | duplication | maintainability | performance
    priority: str  # critical | high | medium | low
    rule_id: str
    title: str
    file_path: str
    start_line: int
    end_line: int
    description: str
    evidence: str
    evidence_basis: str  # observed | inferred
    confidence: str  # high | medium | low | uncertain
    suggested_action: str
    analyzer_name: str
    analyzer_version: str
    symbol_name: str | None = None

    @property
    def fingerprint(self) -> str:
        raw = f"{self.rule_id}:{self.file_path}:{self.symbol_name or ''}:{self.start_line}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class AnalyzerAdapter(ABC):
    name: str
    version: str

    @abstractmethod
    def analyze_files(self, files: list[FileRevision]) -> list[NormalizedFinding]: ...

    @abstractmethod
    def is_available(self) -> bool: ...


class SemgrepAdapter(AnalyzerAdapter):
    """Semgrep CLI adapter emitting normalized findings when Semgrep is installed."""

    name = "semgrep"
    version = "unknown"

    def __init__(self, timeout_seconds: int = 60) -> None:
        self.timeout_seconds = timeout_seconds
        self._binary = shutil.which("semgrep")
        if self._binary:
            try:
                proc = subprocess.run(
                    [self._binary, "--version"], capture_output=True, text=True, timeout=5, check=False
                )
                self.version = proc.stdout.strip() or "installed"
            except Exception:
                self.version = "installed"

    def is_available(self) -> bool:
        return self._binary is not None

    def analyze_files(self, files: list[FileRevision]) -> list[NormalizedFinding]:
        if not self._binary:
            return []
        analyzable = [f for f in files if f.content and f.language in {"python", "javascript", "typescript"}]
        if not analyzable:
            return []

        findings: list[NormalizedFinding] = []
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            path_map: dict[str, str] = {}
            root_resolved = root.resolve()
            for rev in analyzable:
                target = (root / rev.path).resolve()
                if not target.is_relative_to(root_resolved):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(rev.content or "", encoding="utf-8")
                path_map[str(target)] = rev.path

            cmd = [self._binary, "--config", "auto", "--json", "--quiet", str(root)]
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=self.timeout_seconds, check=False
            )
            if proc.returncode not in (0, 1):
                raise RuntimeError(f"Semgrep exited with code {proc.returncode}: {proc.stderr[:300]}")
            data = json.loads(proc.stdout or "{}")
            for result in data.get("results", []):
                abs_path = str(Path(result["path"]).resolve())
                rel_path = path_map.get(abs_path, result["path"])
                extra = result.get("extra", {})
                severity = (extra.get("severity") or "WARNING").upper()
                priority = "high" if severity == "ERROR" else "medium" if severity == "WARNING" else "low"
                start = result.get("start", {}).get("line", 1)
                end = result.get("end", {}).get("line", start)
                meta = extra.get("metadata") or {}
                cat_raw = str(meta.get("category", "")).lower()
                category = "functional_correctness" if cat_raw in {"correctness", "bug", "security"} else "maintainability"
                findings.append(
                    NormalizedFinding(
                        category=category,
                        priority=priority,
                        rule_id=f"semgrep.{result.get('check_id', 'unknown')}",
                        title=extra.get("message", "Semgrep finding")[:160],
                        file_path=rel_path,
                        start_line=start,
                        end_line=end,
                        description=extra.get("message", "Reported by Semgrep."),
                        evidence=(extra.get("lines") or "").strip()[:400] or f"Line {start}",
                        evidence_basis="observed",
                        confidence=str(meta.get("confidence", "medium")).lower()
                        if str(meta.get("confidence", "")).lower() in {"high", "medium", "low"}
                        else "medium",
                        suggested_action=extra.get("fix") or "Review flagged code against rule guidance.",
                        analyzer_name=self.name,
                        analyzer_version=self.version,
                    )
                )
        return findings


class BuiltInStaticAnalyzer(AnalyzerAdapter):
    """Deterministic Python AST and JS/TS static rules requiring zero external daemons."""

    name = "builtin-static"
    version = "1.0.0"

    def is_available(self) -> bool:
        return True

    def analyze_files(self, files: list[FileRevision]) -> list[NormalizedFinding]:
        findings: list[NormalizedFinding] = []
        for rev in files:
            if rev.change_status == "deleted" or not rev.content:
                continue
            if rev.language == "python":
                findings.extend(self._analyze_python(rev))
            elif rev.language in {"javascript", "typescript"}:
                findings.extend(self._analyze_js_ts(rev))
            findings.extend(self._analyze_duplication(rev))
        return findings

    def _snippet(self, lines: list[str], start: int, end: int) -> str:
        lo = max(0, start - 1)
        hi = min(len(lines), max(end, start))
        return "\n".join(f"{i + 1}: {lines[i]}" for i in range(lo, hi))[:500]

    def _analyze_python(self, rev: FileRevision) -> list[NormalizedFinding]:
        code = rev.content or ""
        lines = code.splitlines()
        out: list[NormalizedFinding] = []
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return out

        for node in ast.walk(tree):
            # 1. Bare except swallows KeyboardInterrupt / bugs silently
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                out.append(
                    NormalizedFinding(
                        category="functional_correctness",
                        priority="high",
                        rule_id="PY-ERR-001",
                        title="Bare except clause catches all exceptions silently",
                        file_path=rev.path,
                        start_line=node.lineno,
                        end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                        description="A bare `except:` intercepts BaseException subclasses including SystemExit and masks underlying defects.",
                        evidence=self._snippet(lines, node.lineno, node.lineno + 2),
                        evidence_basis="observed",
                        confidence="high",
                        suggested_action="Catch specific exception types and log or propagate unexpected errors.",
                        analyzer_name=self.name,
                        analyzer_version=self.version,
                    )
                )

            # 2. Mutable default arguments
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defaults = list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]
                for default in defaults:
                    if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                        out.append(
                            NormalizedFinding(
                                category="functional_correctness",
                                priority="high",
                                rule_id="PY-BUG-002",
                                title=f"Mutable default argument in '{node.name}'",
                                file_path=rev.path,
                                start_line=node.lineno,
                                end_line=node.lineno,
                                symbol_name=node.name,
                                description="Mutable defaults are shared across invocations and can introduce state-leakage bugs.",
                                evidence=self._snippet(lines, node.lineno, node.lineno),
                                evidence_basis="observed",
                                confidence="high",
                                suggested_action="Default to `None` and initialize the container inside the function body.",
                                analyzer_name=self.name,
                                analyzer_version=self.version,
                            )
                        )
                        break

                # 3. Function cyclomatic complexity proxy
                branch_count = 1 + sum(
                    1
                    for sub in ast.walk(node)
                    if isinstance(sub, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp))
                )
                if branch_count >= 10:
                    end_ln = getattr(node, "end_lineno", node.lineno) or node.lineno
                    out.append(
                        NormalizedFinding(
                            category="complexity",
                            priority="medium" if branch_count < 16 else "high",
                            rule_id="PY-CMP-001",
                            title=f"High branching complexity in '{node.name}' ({branch_count})",
                            file_path=rev.path,
                            start_line=node.lineno,
                            end_line=end_ln,
                            symbol_name=node.name,
                            description=f"Measured branch complexity is {branch_count}, which increases defect risk and test burden.",
                            evidence=f"def {node.name} (lines {node.lineno}-{end_ln}): complexity={branch_count}",
                            evidence_basis="observed",
                            confidence="high",
                            suggested_action="Decompose independent branches into focused helper functions with targeted tests.",
                            analyzer_name=self.name,
                            analyzer_version=self.version,
                        )
                    )

                # 4. Comparison to None using == / !=
                # Handled below in Compare walk.

                # 5. Potential N+1 / nested loop observation
                for sub in ast.walk(node):
                    if isinstance(sub, (ast.For, ast.AsyncFor)):
                        inner_loops = [
                            inner for inner in ast.walk(sub) if inner is not sub and isinstance(inner, (ast.For, ast.AsyncFor))
                        ]
                        if inner_loops:
                            out.append(
                                NormalizedFinding(
                                    category="performance",
                                    priority="low",
                                    rule_id="PY-PERF-001",
                                    title=f"Nested loop inside '{node.name}' may scale quadratically",
                                    file_path=rev.path,
                                    start_line=sub.lineno,
                                    end_line=getattr(sub, "end_lineno", sub.lineno) or sub.lineno,
                                    symbol_name=node.name,
                                    description="Potential O(n*m) iteration detected; impact depends on runtime collection sizes.",
                                    evidence=self._snippet(lines, sub.lineno, sub.lineno + 3),
                                    evidence_basis="inferred",
                                    confidence="low",
                                    suggested_action="Consider indexing the inner collection with a dict/set if sizes can grow large.",
                                    analyzer_name=self.name,
                                    analyzer_version=self.version,
                                )
                            )
                            break

            # 6. Dynamic eval / exec risk
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
                out.append(
                    NormalizedFinding(
                        category="functional_correctness",
                        priority="critical",
                        rule_id="PY-SEC-001",
                        title=f"Unsafe use of dynamic '{node.func.id}()'",
                        file_path=rev.path,
                        start_line=node.lineno,
                        end_line=node.lineno,
                        description=f"Calling `{node.func.id}()` executes arbitrary Python expressions and obscures static correctness checks.",
                        evidence=self._snippet(lines, node.lineno, node.lineno),
                        evidence_basis="observed",
                        confidence="high",
                        suggested_action="Replace with explicit parsing (e.g., `ast.literal_eval` or structured dispatch).",
                        analyzer_name=self.name,
                        analyzer_version=self.version,
                    )
                )

            # 7. Hardcoded equality to None
            if isinstance(node, ast.Compare):
                for op, comp in zip(node.ops, node.comparators):
                    if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(comp, ast.Constant) and comp.value is None:
                        out.append(
                            NormalizedFinding(
                                category="maintainability",
                                priority="low",
                                rule_id="PY-MNT-001",
                                title="Equality comparison to None instead of identity check",
                                file_path=rev.path,
                                start_line=node.lineno,
                                end_line=node.lineno,
                                description="Comparing to `None` with `==`/`!=` can behave unexpectedly with custom `__eq__` methods.",
                                evidence=self._snippet(lines, node.lineno, node.lineno),
                                evidence_basis="observed",
                                confidence="high",
                                suggested_action="Use `is None` or `is not None`.",
                                analyzer_name=self.name,
                                analyzer_version=self.version,
                            )
                        )

            # 8. Assert statement in non-test production code / suspicious division? Keep focused: check TODO/FIXME separately.

        # 9. Off-by-one / hardcoded boolean check pattern in diff comments or empty pass handler
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is not None:
                if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    out.append(
                        NormalizedFinding(
                            category="functional_correctness",
                            priority="medium",
                            rule_id="PY-ERR-002",
                            title="Exception handler silently ignores error with pass",
                            file_path=rev.path,
                            start_line=node.lineno,
                            end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                            description="Swallowing caught exceptions without logging or fallback obscures functional failures.",
                            evidence=self._snippet(lines, node.lineno, node.lineno + 2),
                            evidence_basis="observed",
                            confidence="medium",
                            suggested_action="Log context or re-raise unless suppression is intentionally documented.",
                            analyzer_name=self.name,
                            analyzer_version=self.version,
                        )
                    )

        return out

    _JS_PATTERNS: list[tuple[re.Pattern[str], str, str, str, str, str, str, str]] = [
        (
            re.compile(r"(?<![=!])==(?!=)|(?<!=)!=(?!=)"),
            "functional_correctness",
            "medium",
            "JS-BUG-001",
            "Loose equality comparison may coerce types unexpectedly",
            "Use strict equality (`===` / `!==`) to avoid implicit type coercion bugs.",
            "observed",
            "medium",
        ),
        (
            re.compile(r"\beval\s*\("),
            "functional_correctness",
            "critical",
            "JS-SEC-001",
            "Dynamic eval() call detected",
            "Remove eval() and replace with safe structured parsing or lookup.",
            "observed",
            "high",
        ),
        (
            re.compile(r"catch\s*\([^)]*\)\s*\{\s*\}"),
            "functional_correctness",
            "high",
            "JS-ERR-001",
            "Empty catch block silently swallows errors",
            "Log or handle the caught error explicitly.",
            "observed",
            "high",
        ),
        (
            re.compile(r"\bconsole\.log\s*\("),
            "maintainability",
            "low",
            "JS-MNT-001",
            "Debug console.log statement left in source",
            "Replace with structured logging or remove debug output.",
            "observed",
            "high",
        ),
        (
            re.compile(r":\s*any\b"),
            "maintainability",
            "low",
            "TS-MNT-001",
            "Explicit `any` type weakens compile-time safety",
            "Use a concrete type or `unknown` with type narrowing.",
            "observed",
            "medium",
        ),
    ]

    def _analyze_js_ts(self, rev: FileRevision) -> list[NormalizedFinding]:
        lines = (rev.content or "").splitlines()
        out: list[NormalizedFinding] = []
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue
            for pattern, cat, prio, rule_id, title, action, basis, conf in self._JS_PATTERNS:
                if rule_id.startswith("TS-") and rev.language != "typescript":
                    continue
                if pattern.search(line):
                    out.append(
                        NormalizedFinding(
                            category=cat,
                            priority=prio,
                            rule_id=rule_id,
                            title=title,
                            file_path=rev.path,
                            start_line=idx,
                            end_line=idx,
                            description=title,
                            evidence=f"{idx}: {stripped[:200]}",
                            evidence_basis=basis,
                            confidence=conf,
                            suggested_action=action,
                            analyzer_name=self.name,
                            analyzer_version=self.version,
                        )
                    )
        # Long file maintainability observation
        if len(lines) > 400:
            out.append(
                NormalizedFinding(
                    category="complexity",
                    priority="low",
                    rule_id="JS-CMP-001",
                    title=f"Large module ({len(lines)} lines)",
                    file_path=rev.path,
                    start_line=1,
                    end_line=len(lines),
                    description="Files exceeding 400 lines are harder to review and correlate during regression investigations.",
                    evidence=f"{rev.path}: {len(lines)} lines",
                    evidence_basis="observed",
                    confidence="medium",
                    suggested_action="Consider splitting cohesive responsibilities into smaller modules.",
                    analyzer_name=self.name,
                    analyzer_version=self.version,
                )
            )
        return out

    def _analyze_duplication(self, rev: FileRevision) -> list[NormalizedFinding]:
        """Detect repeated 4-line normalized blocks inside a single file."""
        lines = [ln.strip() for ln in (rev.content or "").splitlines()]
        if len(lines) < 12:
            return []
        blocks: Counter[str] = Counter()
        first_seen: dict[str, int] = {}
        for i in range(len(lines) - 3):
            window = lines[i : i + 4]
            if any(len(w) < 6 for w in window) or all(w.startswith(("#", "//", "import ", "from ")) for w in window):
                continue
            key = "\n".join(window)
            blocks[key] += 1
            first_seen.setdefault(key, i + 1)

        out: list[NormalizedFinding] = []
        for block, count in blocks.most_common(1):
            if count >= 2:
                start = first_seen[block]
                out.append(
                    NormalizedFinding(
                        category="duplication",
                        priority="low",
                        rule_id="GEN-DUP-001",
                        title=f"Repeated 4-line code block ({count} occurrences)",
                        file_path=rev.path,
                        start_line=start,
                        end_line=start + 3,
                        description="Identical multi-line block repeated within the same file.",
                        evidence=block[:300],
                        evidence_basis="observed",
                        confidence="medium",
                        suggested_action="Extract the repeated logic into a shared helper function.",
                        analyzer_name=self.name,
                        analyzer_version=self.version,
                    )
                )
        return out


def get_analyzers() -> list[AnalyzerAdapter]:
    settings = get_settings()
    mode = settings.analyzer_mode
    semgrep = SemgrepAdapter(timeout_seconds=settings.semgrep_timeout_seconds)
    builtin = BuiltInStaticAnalyzer()
    if mode == "semgrep":
        return [semgrep]
    if mode == "builtin":
        return [builtin]
    # auto
    return [semgrep, builtin] if semgrep.is_available() else [builtin]


def run_analysis_for_commit(db, analysis_id: str, files: list[FileRevision]) -> tuple[list[Finding], str, list[str]]:
    """Run configured analyzers and persist Finding rows. Returns (findings, version_label, notes)."""
    analyzers = get_analyzers()
    notes: list[str] = []
    versions: list[str] = []
    collected: list[NormalizedFinding] = []
    rev_by_path = {f.path: f for f in files}

    if not analyzers:
        notes.append("No analyzer adapter is available in this environment.")
        return [], "unavailable", notes

    for adapter in analyzers:
        if not adapter.is_available():
            notes.append(f"Analyzer '{adapter.name}' is not installed; skipped.")
            continue
        try:
            versions.append(f"{adapter.name}@{adapter.version}")
            collected.extend(adapter.analyze_files(files))
        except Exception as exc:
            notes.append(f"Analyzer '{adapter.name}' failed: {exc}")

    # Deduplicate by fingerprint
    dedup: dict[str, NormalizedFinding] = {}
    for nf in collected:
        dedup.setdefault(nf.fingerprint, nf)

    persisted: list[Finding] = []
    for nf in dedup.values():
        symbol_name = nf.symbol_name
        rev = rev_by_path.get(nf.file_path)
        if not symbol_name and rev is not None:
            sym = find_enclosing_symbol(db, rev.id, nf.start_line)
            if sym:
                symbol_name = sym.name

        finding = Finding(
            analysis_id=analysis_id,
            category=nf.category,
            priority=nf.priority,
            rule_id=nf.rule_id,
            title=nf.title,
            file_path=nf.file_path,
            start_line=nf.start_line,
            end_line=nf.end_line,
            symbol_name=symbol_name,
            description=nf.description,
            evidence=nf.evidence,
            evidence_basis=nf.evidence_basis,
            confidence=nf.confidence,
            review_status="open",
            suggested_action=nf.suggested_action,
            analyzer_name=nf.analyzer_name,
            analyzer_version=nf.analyzer_version,
            fingerprint=nf.fingerprint,
        )
        db.add(finding)
        persisted.append(finding)

    db.flush()
    return persisted, ", ".join(versions) or "none", notes
