from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from .contracts import SkillEdge, SkillGraph, SkillGraphVersion, SkillNode, SkillValidationIssue
from .paths import SKILL_ROOT, TASK_MANIFEST


REQUIRED_TEMPLATE_FIELDS = ["中文功能摘要", "输入", "输出", "依赖", "适用场景"]
REGISTRY_JSON = SKILL_ROOT / "skill-asset-registry" / "references" / "skill-asset-registry.json"
SKILL_GRAPH_CACHE_TTL = timedelta(hours=1)
_SKILL_GRAPH_CACHE: SkillGraph | None = None
_SKILL_GRAPH_CACHE_CREATED_AT: datetime | None = None


def _first_heading(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("description:"):
            return line.split(":", 1)[1].strip()
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _safe_read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="gbk", errors="ignore")


def _safe_modified_at(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return None


def _relative_path(path: Path) -> str:
    try:
        return path.relative_to(SKILL_ROOT).as_posix()
    except ValueError:
        try:
            return path.relative_to(SKILL_ROOT.parent).as_posix()
        except ValueError:
            return path.as_posix()


def _extract_markdown_section(text: str, title: str) -> list[str]:
    pattern = re.compile(rf"^#+\s*{re.escape(title)}\s*$", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return []
    start = match.end()
    next_heading = re.search(r"^#+\s+", text[start:], re.MULTILINE)
    end = start + next_heading.start() if next_heading else len(text)
    section = text[start:end].strip()
    lines: list[str] = []
    for line in section.splitlines():
        cleaned = line.strip().strip("-*").strip()
        if cleaned:
            lines.append(cleaned)
    return lines


def _extract_skill_metadata(text: str) -> dict[str, object]:
    description = _first_heading(text)
    summary = ""
    has_summary = False
    for title in ("中文功能摘要", "功能摘要", "摘要", "总结"):
        values = _extract_markdown_section(text, title)
        if values:
            summary = values[0]
            has_summary = True
            break
    return {
        "description": description,
        "summary": summary or description,
        "has_summary": has_summary,
        "inputs": _extract_markdown_section(text, "输入"),
        "outputs": _extract_markdown_section(text, "输出"),
        "dependencies": _extract_markdown_section(text, "依赖"),
        "scenarios": _extract_markdown_section(text, "适用场景"),
    }


def _strip_generated_governance(text: str) -> str:
    return re.split(r"^##\s*资产治理字段\s*$", text, maxsplit=1, flags=re.MULTILINE)[0]


def _make_file_node(
    *,
    node_id: str,
    label: str,
    node_type: str,
    path: Path,
    description: str,
) -> SkillNode:
    exists = path.exists()
    text = _safe_read(path) if exists and path.suffix.lower() in {".md", ".py", ".yaml", ".json", ".txt"} else ""
    return SkillNode(
        id=node_id,
        label=label,
        node_type=node_type,  # type: ignore[arg-type]
        path=str(path),
        source_path=_relative_path(path),
        description=description,
        modified_at=_safe_modified_at(path) if exists else None,
        scan_status="正常" if exists else "缺失",
        issues=[] if exists else ["文件不存在"],
        full_text=text[:8000],
    )


def _iter_graph_files() -> list[Path]:
    if not SKILL_ROOT.exists():
        return []

    files: list[Path] = []
    for skill_dir in sorted([p for p in SKILL_ROOT.iterdir() if p.is_dir() and not p.name.startswith("_")]):
        skill_md = skill_dir / "SKILL.md"
        if skill_md.exists():
            files.append(skill_md)
        for folder_name in ("scripts", "references"):
            folder = skill_dir / folder_name
            if folder.exists():
                files.extend(sorted([p for p in folder.rglob("*") if p.is_file()]))

    if TASK_MANIFEST.exists():
        files.append(TASK_MANIFEST)
    return files


def _load_skill_registry() -> dict[str, object]:
    if not REGISTRY_JSON.exists():
        return {}
    try:
        return json.loads(REGISTRY_JSON.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}


def build_skill_graph_version() -> SkillGraphVersion:
    digest = hashlib.sha256()
    warnings: list[str] = []
    skill_count = 0

    if SKILL_ROOT.exists():
        skill_dirs = [p for p in SKILL_ROOT.iterdir() if p.is_dir() and not p.name.startswith("_")]
        skill_count = len(skill_dirs)
        for skill_dir in skill_dirs:
            if not (skill_dir / "SKILL.md").exists():
                warnings.append(f"{skill_dir.name} 缺少 SKILL.md")

    for path in _iter_graph_files():
        try:
            stat = path.stat()
            relative = path.relative_to(SKILL_ROOT).as_posix() if path.is_relative_to(SKILL_ROOT) else path.name
            digest.update(f"{relative}|{stat.st_mtime_ns}|{stat.st_size}\n".encode("utf-8"))
        except OSError as exc:
            warnings.append(f"{path}: {exc}")

    return SkillGraphVersion(
        graph_version=digest.hexdigest(),
        generated_at=datetime.now(),
        skill_count=skill_count,
        warning_count=len(warnings),
    )


def build_skill_graph() -> SkillGraph:
    nodes: list[SkillNode] = []
    edges: list[SkillEdge] = []
    node_ids: set[str] = set()
    edge_ids: set[str] = set()
    warnings: list[str] = []
    validation_issues: list[SkillValidationIssue] = []

    def add_node(node: SkillNode) -> None:
        if node.id not in node_ids:
            nodes.append(node)
            node_ids.add(node.id)

    def add_edge(edge: SkillEdge) -> None:
        if edge.id in edge_ids:
            validation_issues.append(
                SkillValidationIssue(
                    id=f"duplicate-edge:{edge.id}",
                    severity="警告",
                    kind="重复引用",
                    node_id=edge.source,
                    message=f"重复连线：{edge.id}",
                )
            )
        edges.append(edge)
        edge_ids.add(edge.id)

    if not SKILL_ROOT.exists():
        warnings.append("未找到 Skill 根目录")
        version = build_skill_graph_version()
        return SkillGraph(nodes=[], edges=[], graph_version=version.graph_version, generated_at=version.generated_at, warnings=warnings)

    shared_scripts = sorted((SKILL_ROOT / "_shared" / "scripts").rglob("*.py")) if (SKILL_ROOT / "_shared" / "scripts").exists() else []
    for script in shared_scripts:
        script_id = f"script:{script.relative_to(SKILL_ROOT).as_posix()}"
        add_node(_make_file_node(node_id=script_id, label=script.name, node_type="脚本", path=script, description="共享脚本"))

    for skill_dir in sorted([p for p in SKILL_ROOT.iterdir() if p.is_dir() and not p.name.startswith("_")]):
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            warnings.append(f"{skill_dir.name} 缺少 SKILL.md")
        text = _safe_read(skill_md) if skill_md.exists() else ""
        metadata = _extract_skill_metadata(text)
        description = str(metadata["description"]) if skill_md.exists() else ""
        skill_id = f"skill:{skill_dir.name}"
        scripts = sorted((skill_dir / "scripts").rglob("*.py")) if (skill_dir / "scripts").exists() else []
        references = sorted([p for p in (skill_dir / "references").rglob("*") if p.is_file()]) if (skill_dir / "references").exists() else []
        missing_fields: list[str] = []
        if skill_md.exists():
            if not metadata["has_summary"]:
                missing_fields.append("中文功能摘要")
            for field_name, metadata_key in (("输入", "inputs"), ("输出", "outputs"), ("依赖", "dependencies"), ("适用场景", "scenarios")):
                if not metadata[metadata_key]:
                    missing_fields.append(field_name)
        else:
            missing_fields = REQUIRED_TEMPLATE_FIELDS.copy()
        for field_name in missing_fields:
            validation_issues.append(
                SkillValidationIssue(
                    id=f"missing-template:{skill_dir.name}:{field_name}",
                    severity="警告",
                    kind="缺少模板字段",
                    node_id=skill_id,
                    path=str(skill_md),
                    message=f"{skill_dir.name} 缺少模板字段：{field_name}",
                )
            )
        add_node(
            SkillNode(
                id=skill_id,
                label=skill_dir.name,
                node_type="Skill",
                path=str(skill_md if skill_md.exists() else skill_dir),
                source_path=_relative_path(skill_md if skill_md.exists() else skill_dir),
                description=description,
                modified_at=_safe_modified_at(skill_md) if skill_md.exists() else _safe_modified_at(skill_dir),
                scan_status="待补模板" if missing_fields else "正常",
                template_missing=missing_fields,
                issues=[f"缺少模板字段：{field_name}" for field_name in missing_fields],
                summary=str(metadata["summary"]),
                inputs=list(metadata["inputs"]),  # type: ignore[arg-type]
                outputs=list(metadata["outputs"]),  # type: ignore[arg-type]
                dependencies=list(metadata["dependencies"]),  # type: ignore[arg-type]
                scenarios=list(metadata["scenarios"]),  # type: ignore[arg-type]
                scripts=[_relative_path(script) for script in scripts],
                references=[_relative_path(ref) for ref in references],
                full_text=text[:8000],
            )
        )

        for script in scripts:
            script_id = f"script:{script.relative_to(SKILL_ROOT).as_posix()}"
            add_node(_make_file_node(node_id=script_id, label=script.name, node_type="脚本", path=script, description="Skill 脚本"))
            add_edge(SkillEdge(id=f"{skill_id}->{script_id}", source=skill_id, target=script_id, relation="调用"))

        for ref in references:
            ref_id = f"ref:{ref.relative_to(SKILL_ROOT).as_posix()}"
            add_node(_make_file_node(node_id=ref_id, label=ref.name, node_type="参考文档", path=ref, description="Skill 参考资料"))
            add_edge(SkillEdge(id=f"{skill_id}->{ref_id}", source=skill_id, target=ref_id, relation="读取"))

        if skill_md.exists():
            dependency_text = _strip_generated_governance(text)
            dependency_matches = re.findall(r"([A-Za-z0-9_-]+/references/[A-Za-z0-9_.\-/]+|references/[A-Za-z0-9_.\-/]+)", dependency_text)
            for match in sorted(set(dependency_matches)):
                target_path = (skill_dir / match).resolve() if match.startswith("references/") else (SKILL_ROOT / match).resolve()
                if target_path.exists():
                    target_id = f"ref:{target_path.relative_to(SKILL_ROOT).as_posix()}"
                    add_node(
                        _make_file_node(
                            node_id=target_id,
                            label=target_path.name,
                            node_type="参考文档",
                            path=target_path,
                            description="从 SKILL.md 识别的引用",
                        )
                    )
                    edge_id = f"{skill_id}->{target_id}:依赖"
                    add_edge(SkillEdge(id=edge_id, source=skill_id, target=target_id, relation="依赖"))
                else:
                    validation_issues.append(
                        SkillValidationIssue(
                            id=f"invalid-path:{skill_dir.name}:{match}",
                            severity="错误",
                            kind="无效路径",
                            node_id=skill_id,
                            path=str(target_path),
                            message=f"{skill_dir.name} 引用不存在：{match}",
                        )
                    )

    registry = _load_skill_registry()
    registry_skill_id = "skill:skill-asset-registry"
    if registry and registry_skill_id in node_ids:
        for item in registry.get("skills", []):  # type: ignore[union-attr]
            if not isinstance(item, dict):
                continue
            target_skill = item.get("id")
            if not isinstance(target_skill, str):
                continue
            target_id = f"skill:{target_skill}"
            if target_id in node_ids and target_id != registry_skill_id:
                add_edge(
                    SkillEdge(
                        id=f"{registry_skill_id}->{target_id}:治理",
                        source=registry_skill_id,
                        target=target_id,
                        relation="治理",
                    )
                )
            depends_on = item.get("dependsOn", [])
            if isinstance(depends_on, list):
                for dependency in depends_on:
                    if not isinstance(dependency, str) or dependency == "skill-asset-registry":
                        continue
                    dependency_id = dependency if dependency.startswith("skill:") else f"skill:{dependency}"
                    if dependency_id in node_ids and dependency_id != target_id:
                        add_edge(
                            SkillEdge(
                                id=f"{target_id}->{dependency_id}:依赖",
                                source=target_id,
                                target=dependency_id,
                                relation="依赖",
                            )
                        )

    if TASK_MANIFEST.exists():
        manifest = json.loads(TASK_MANIFEST.read_text(encoding="utf-8"))
        for task_name, task in manifest.get("tasks", {}).items():
            task_id = f"task:{task_name}"
            add_node(
                _make_file_node(
                    node_id=task_id,
                    label=task_name,
                    node_type="任务",
                    path=TASK_MANIFEST,
                    description=task.get("description", ""),
                )
            )
            skill_name = task.get("skill")
            if skill_name:
                skill_id = f"skill:{skill_name}"
                if skill_id in node_ids:
                    add_edge(SkillEdge(id=f"{task_id}->{skill_id}", source=task_id, target=skill_id, relation="登记"))
                else:
                    validation_issues.append(
                        SkillValidationIssue(
                            id=f"broken-task-skill:{task_name}:{skill_name}",
                            severity="错误",
                            kind="断链",
                            node_id=task_id,
                            path=str(TASK_MANIFEST),
                            message=f"任务 {task_name} 指向不存在的 Skill：{skill_name}",
                        )
                    )

            script = task.get("script")
            if script:
                script_id = f"script:{script}"
                if script_id in node_ids:
                    add_edge(SkillEdge(id=f"{task_id}->{script_id}", source=task_id, target=script_id, relation="调用"))
                else:
                    validation_issues.append(
                        SkillValidationIssue(
                            id=f"broken-task-script:{task_name}:{script}",
                            severity="错误",
                            kind="断链",
                            node_id=task_id,
                            path=str(TASK_MANIFEST),
                            message=f"任务 {task_name} 指向不存在的脚本：{script}",
                        )
                    )

    incoming_edges = {edge.target for edge in edges}
    for node in nodes:
        if node.node_type == "Skill" and node.id not in incoming_edges:
            validation_issues.append(
                SkillValidationIssue(
                    id=f"orphan-skill:{node.id}",
                    severity="提示",
                    kind="孤儿Skill",
                    node_id=node.id,
                    path=node.path,
                    message=f"{node.label} 暂无任务或上游节点登记",
                )
            )

    unique_edges: dict[str, SkillEdge] = {}
    for edge in edges:
        if edge.source not in node_ids or edge.target not in node_ids:
            validation_issues.append(
                SkillValidationIssue(
                    id=f"broken-edge:{edge.id}",
                    severity="错误",
                    kind="断链",
                    node_id=edge.source,
                    message=f"连线端点不存在：{edge.id}",
                )
            )
        unique_edges[edge.id] = edge
    version = build_skill_graph_version()
    return SkillGraph(
        nodes=nodes,
        edges=list(unique_edges.values()),
        graph_version=version.graph_version,
        generated_at=version.generated_at,
        warnings=warnings,
        validation_issues=validation_issues,
    )


def build_skill_graph_cached(force: bool = False) -> SkillGraph:
    global _SKILL_GRAPH_CACHE, _SKILL_GRAPH_CACHE_CREATED_AT

    now = datetime.now()
    cache_is_fresh = (
        _SKILL_GRAPH_CACHE is not None
        and _SKILL_GRAPH_CACHE_CREATED_AT is not None
        and now - _SKILL_GRAPH_CACHE_CREATED_AT < SKILL_GRAPH_CACHE_TTL
    )
    if cache_is_fresh and not force:
        return _SKILL_GRAPH_CACHE

    graph = build_skill_graph()
    _SKILL_GRAPH_CACHE = graph
    _SKILL_GRAPH_CACHE_CREATED_AT = now
    return graph


def build_skill_graph_cached_version(force: bool = False) -> SkillGraphVersion:
    graph = build_skill_graph_cached(force=force)
    return SkillGraphVersion(
        graph_version=graph.graph_version,
        generated_at=graph.generated_at,
        skill_count=len([node for node in graph.nodes if node.node_type == "Skill"]),
        warning_count=len(graph.warnings),
    )
