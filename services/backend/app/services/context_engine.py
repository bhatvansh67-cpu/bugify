from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import FileRevision, Relationship, Symbol

SUPPORTED_LANGUAGES = {"python", "javascript", "typescript"}


@dataclass
class ExtractedSymbol:
    name: str
    kind: str  # function | method | class | import
    start_line: int
    end_line: int
    start_col: int = 0
    end_col: int = 0
    signature: str | None = None
    calls: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    language: str
    parse_status: str  # parsed | partial | unsupported | error
    parser_engine: str
    symbols: list[ExtractedSymbol] = field(default_factory=list)
    error_message: str | None = None


def _try_tree_sitter_language(language: str, path: str):
    try:
        from tree_sitter import Language, Parser  # type: ignore

        if language == "python":
            import tree_sitter_python as tspython  # type: ignore
            lang = Language(tspython.language())
        elif language == "javascript":
            import tree_sitter_javascript as tsjs  # type: ignore
            lang = Language(tsjs.language())
        elif language == "typescript":
            import tree_sitter_typescript as tsts  # type: ignore
            if path.lower().endswith(".tsx"):
                lang = Language(tsts.language_tsx())
            else:
                lang = Language(tsts.language_typescript())
        else:
            return None
        return Parser(lang)
    except Exception:
        return None


def _node_text(source_bytes: bytes, node) -> str:
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _extract_calls_ts(source_bytes: bytes, node) -> list[str]:
    calls: list[str] = []
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.type == "call" or cur.type == "call_expression":
            fn_node = cur.child_by_field_name("function")
            if fn_node is not None:
                text = _node_text(source_bytes, fn_node).strip()
                if text and len(text) <= 128:
                    calls.append(text.split("(")[0].strip())
        stack.extend(cur.children)
    # Deduplicate preserving order
    return list(dict.fromkeys(calls))[:50]


def _parse_with_tree_sitter(code: str, language: str, path: str) -> ParseResult | None:
    parser = _try_tree_sitter_language(language, path)
    if parser is None:
        return None
    source_bytes = code.encode("utf-8")
    tree = parser.parse(source_bytes)
    root = tree.root_node
    symbols: list[ExtractedSymbol] = []
    has_errors = root.has_error

    def walk(node, in_class: bool = False):
        ntype = node.type
        if language == "python":
            if ntype == "class_definition":
                name_node = node.child_by_field_name("name")
                name = _node_text(source_bytes, name_node) if name_node else "<anonymous>"
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="class",
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        start_col=node.start_point[1],
                        end_col=node.end_point[1],
                        signature=f"class {name}",
                    )
                )
                for c in node.children:
                    walk(c, in_class=True)
                return
            if ntype == "function_definition":
                name_node = node.child_by_field_name("name")
                params_node = node.child_by_field_name("parameters")
                name = _node_text(source_bytes, name_node) if name_node else "<anonymous>"
                sig = f"def {name}{_node_text(source_bytes, params_node) if params_node else '()'}"
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="method" if in_class else "function",
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        start_col=node.start_point[1],
                        end_col=node.end_point[1],
                        signature=sig[:200],
                        calls=_extract_calls_ts(source_bytes, node),
                    )
                )
                return
            if ntype in {"import_statement", "import_from_statement"}:
                text = _node_text(source_bytes, node).strip()
                symbols.append(
                    ExtractedSymbol(
                        name=text[:200],
                        kind="import",
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        start_col=node.start_point[1],
                        end_col=node.end_point[1],
                        signature=text[:200],
                    )
                )
                return
        else:
            # JavaScript / TypeScript
            if ntype in {"class_declaration", "interface_declaration"}:
                name_node = node.child_by_field_name("name")
                name = _node_text(source_bytes, name_node) if name_node else "<anonymous>"
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="class" if ntype == "class_declaration" else "interface",
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        start_col=node.start_point[1],
                        end_col=node.end_point[1],
                        signature=f"{ntype.split('_')[0]} {name}",
                    )
                )
                for c in node.children:
                    walk(c, in_class=True)
                return
            if ntype in {"function_declaration", "method_definition"}:
                name_node = node.child_by_field_name("name")
                name = _node_text(source_bytes, name_node) if name_node else "<anonymous>"
                symbols.append(
                    ExtractedSymbol(
                        name=name,
                        kind="method" if ntype == "method_definition" or in_class else "function",
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        start_col=node.start_point[1],
                        end_col=node.end_point[1],
                        signature=f"{name}(...)",
                        calls=_extract_calls_ts(source_bytes, node),
                    )
                )
                return
            if ntype == "lexical_declaration":
                for decl in node.children:
                    if decl.type == "variable_declarator":
                        name_node = decl.child_by_field_name("name")
                        value_node = decl.child_by_field_name("value")
                        if name_node and value_node and value_node.type in {"arrow_function", "function_expression"}:
                            name = _node_text(source_bytes, name_node)
                            symbols.append(
                                ExtractedSymbol(
                                    name=name,
                                    kind="function",
                                    start_line=decl.start_point[0] + 1,
                                    end_line=decl.end_point[0] + 1,
                                    start_col=decl.start_point[1],
                                    end_col=decl.end_point[1],
                                    signature=f"const {name} = (...) =>",
                                    calls=_extract_calls_ts(source_bytes, value_node),
                                )
                            )
                return
            if ntype == "import_statement":
                text = _node_text(source_bytes, node).strip()
                symbols.append(
                    ExtractedSymbol(
                        name=text[:200],
                        kind="import",
                        start_line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        start_col=node.start_point[1],
                        end_col=node.end_point[1],
                        signature=text[:200],
                    )
                )
                return

        for child in node.children:
            walk(child, in_class=in_class)

    walk(root)
    return ParseResult(
        language=language,
        parse_status="partial" if has_errors else "parsed",
        parser_engine=f"tree-sitter-{language}",
        symbols=symbols,
        error_message="Syntax error nodes detected during parse." if has_errors else None,
    )


def _parse_python_ast_fallback(code: str) -> ParseResult:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return ParseResult(
            language="python",
            parse_status="error",
            parser_engine="python-ast",
            error_message=f"SyntaxError at line {exc.lineno}: {exc.msg}",
        )

    symbols: list[ExtractedSymbol] = []

    def _calls_in(node: ast.AST) -> list[str]:
        calls = []
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                if isinstance(sub.func, ast.Name):
                    calls.append(sub.func.id)
                elif isinstance(sub.func, ast.Attribute):
                    calls.append(sub.func.attr)
        return list(dict.fromkeys(calls))[:50]

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            text = ast.unparse(node) if hasattr(ast, "unparse") else "import"
            symbols.append(
                ExtractedSymbol(
                    name=text[:200],
                    kind="import",
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    start_col=node.col_offset,
                    end_col=getattr(node, "end_col_offset", 0) or 0,
                    signature=text[:200],
                )
            )
        elif isinstance(node, ast.ClassDef):
            symbols.append(
                ExtractedSymbol(
                    name=node.name,
                    kind="class",
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    start_col=node.col_offset,
                    end_col=getattr(node, "end_col_offset", 0) or 0,
                    signature=f"class {node.name}",
                )
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = [a.arg for a in item.args.args]
                    symbols.append(
                        ExtractedSymbol(
                            name=item.name,
                            kind="method",
                            start_line=item.lineno,
                            end_line=getattr(item, "end_lineno", item.lineno) or item.lineno,
                            start_col=item.col_offset,
                            end_col=getattr(item, "end_col_offset", 0) or 0,
                            signature=f"def {item.name}({', '.join(args)})",
                            calls=_calls_in(item),
                        )
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [a.arg for a in node.args.args]
            symbols.append(
                ExtractedSymbol(
                    name=node.name,
                    kind="function",
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    start_col=node.col_offset,
                    end_col=getattr(node, "end_col_offset", 0) or 0,
                    signature=f"def {node.name}({', '.join(args)})",
                    calls=_calls_in(node),
                )
            )

    return ParseResult(
        language="python",
        parse_status="parsed",
        parser_engine="python-ast",
        symbols=symbols,
    )


_JS_FUNC_RE = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)")
_JS_ARROW_RE = re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*=>")
_JS_CLASS_RE = re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)")
_JS_IMPORT_RE = re.compile(r"^\s*import\s+.+$")


def _parse_js_ts_fallback(code: str, language: str) -> ParseResult:
    symbols: list[ExtractedSymbol] = []
    lines = code.splitlines()
    for idx, line in enumerate(lines, start=1):
        if m := _JS_IMPORT_RE.match(line):
            symbols.append(ExtractedSymbol(name=line.strip()[:200], kind="import", start_line=idx, end_line=idx, signature=line.strip()[:200]))
        elif m := _JS_CLASS_RE.match(line):
            symbols.append(ExtractedSymbol(name=m.group(1), kind="class", start_line=idx, end_line=idx, signature=f"class {m.group(1)}"))
        elif m := _JS_FUNC_RE.match(line):
            symbols.append(ExtractedSymbol(name=m.group(1), kind="function", start_line=idx, end_line=min(idx + 1, len(lines)), signature=f"function {m.group(1)}({m.group(2)})"))
        elif m := _JS_ARROW_RE.match(line):
            symbols.append(ExtractedSymbol(name=m.group(1), kind="function", start_line=idx, end_line=min(idx + 1, len(lines)), signature=f"const {m.group(1)} = ({m.group(2)}) =>"))
    return ParseResult(
        language=language,
        parse_status="partial",
        parser_engine="regex-fallback",
        symbols=symbols,
        error_message="tree-sitter grammar unavailable; used line-level fallback extractor.",
    )


def parse_source(code: str, language: str, path: str) -> ParseResult:
    if language not in SUPPORTED_LANGUAGES:
        return ParseResult(
            language=language,
            parse_status="unsupported",
            parser_engine="none",
            error_message=f"Language '{language}' is not supported (supported: python, javascript, typescript).",
        )
    ts_result = _parse_with_tree_sitter(code, language, path)
    if ts_result is not None:
        return ts_result
    if language == "python":
        return _parse_python_ast_fallback(code)
    return _parse_js_ts_fallback(code, language)


def index_commit_files(db: Session, commit_id: str) -> dict[str, int]:
    """Parse FileRevision rows for a commit, reusing unchanged hashes when possible."""
    revisions = list(
        db.scalars(select(FileRevision).where(FileRevision.commit_id == commit_id))
    )
    stats = {"parsed": 0, "reused": 0, "unsupported": 0, "errors": 0, "symbols": 0, "relationships": 0}
    symbol_index_by_name: dict[str, Symbol] = {}
    pending_calls: list[tuple[Symbol, list[str]]] = []

    for rev in revisions:
        if rev.change_status == "deleted":
            rev.parse_status = "unsupported"
            rev.parser_engine = "none"
            stats["unsupported"] += 1
            continue

        if rev.language not in SUPPORTED_LANGUAGES:
            rev.parse_status = "unsupported"
            rev.parser_engine = "none"
            rev.error_message = f"Language '{rev.language}' is outside initial supported languages (python, javascript, typescript)."
            stats["unsupported"] += 1
            continue

        # Clear prior symbols if re-indexing
        db.execute(delete(Symbol).where(Symbol.file_revision_id == rev.id))

        # Check cache: previous revision with identical content hash and parsed symbols
        cached = None
        if rev.content is not None:
            cached = db.scalar(
                select(FileRevision).where(
                    FileRevision.id != rev.id,
                    FileRevision.content_hash == rev.content_hash,
                    FileRevision.language == rev.language,
                    FileRevision.parse_status == "parsed",
                )
            )

        if cached is not None and cached.symbols:
            rev.parse_status = cached.parse_status
            rev.parser_engine = f"{cached.parser_engine}:cached"
            rev.error_message = None
            for old_sym in cached.symbols:
                sym = Symbol(
                    file_revision_id=rev.id,
                    name=old_sym.name,
                    kind=old_sym.kind,
                    start_line=old_sym.start_line,
                    end_line=old_sym.end_line,
                    start_col=old_sym.start_col,
                    end_col=old_sym.end_col,
                    signature=old_sym.signature,
                )
                db.add(sym)
                db.flush()
                symbol_index_by_name[sym.name] = sym
                stats["symbols"] += 1
            stats["reused"] += 1
            continue

        source = rev.content
        if source is None:
            rev.parse_status = "unsupported"
            rev.parser_engine = "none"
            rev.error_message = "File content unavailable for this revision; diff patch stored only."
            stats["unsupported"] += 1
            continue

        result = parse_source(source, rev.language, rev.path)
        rev.parse_status = result.parse_status
        rev.parser_engine = result.parser_engine
        rev.error_message = result.error_message
        if result.parse_status == "error":
            stats["errors"] += 1
        else:
            stats["parsed"] += 1

        for es in result.symbols:
            sym = Symbol(
                file_revision_id=rev.id,
                name=es.name,
                kind=es.kind,
                start_line=es.start_line,
                end_line=es.end_line,
                start_col=es.start_col,
                end_col=es.end_col,
                signature=es.signature,
            )
            db.add(sym)
            db.flush()
            symbol_index_by_name[sym.name] = sym
            stats["symbols"] += 1
            if es.calls:
                pending_calls.append((sym, es.calls))

    # Map call relationships within this commit revision
    for src_sym, call_names in pending_calls:
        for call_name in call_names:
            simple = call_name.split(".")[-1]
            target = symbol_index_by_name.get(call_name) or symbol_index_by_name.get(simple)
            db.add(
                Relationship(
                    source_symbol_id=src_sym.id,
                    target_symbol_id=target.id if target else None,
                    target_name=call_name,
                    relationship_type="calls",
                    resolution_status="resolved" if target else "unresolved",
                )
            )
            stats["relationships"] += 1

    db.flush()
    return stats


def get_surrounding_context(code: str, start_line: int, end_line: int, window: int = 5) -> str:
    """Return bounded source lines around a finding or changed symbol."""
    lines = code.splitlines()
    if not lines:
        return ""
    lo = max(1, start_line - window)
    hi = min(len(lines), end_line + window)
    return "\n".join(f"{i:4d}: {lines[i - 1]}" for i in range(lo, hi + 1))


def find_enclosing_symbol(db: Session, file_revision_id: str, line: int) -> Symbol | None:
    symbols = list(
        db.scalars(
            select(Symbol).where(
                Symbol.file_revision_id == file_revision_id,
                Symbol.kind.in_(["function", "method", "class"]),
                Symbol.start_line <= line,
                Symbol.end_line >= line,
            )
        )
    )
    if not symbols:
        return None
    # Prefer the tightest enclosing symbol
    return min(symbols, key=lambda s: (s.end_line - s.start_line))
