from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_PATH = Path(__file__).resolve()
SKILL_ROOT = SCRIPT_PATH.parents[2]
WORKSPACE_ROOT = SCRIPT_PATH.parents[5]
REGISTRY_DIR = SKILL_ROOT / "skill-asset-registry"
REGISTRY_REFERENCES = REGISTRY_DIR / "references"
REGISTRY_JSON = REGISTRY_REFERENCES / "skill-asset-registry.json"
REGISTRY_MD = REGISTRY_REFERENCES / "skill-asset-registry.md"
SCRIPTS_INDEX_MD = REGISTRY_REFERENCES / "scripts-index.md"
DOCS_INDEX_MD = REGISTRY_REFERENCES / "docs-index.md"
AUDIT_REPORT_MD = REGISTRY_REFERENCES / "asset-audit-report.md"
TASK_MANIFEST = SKILL_ROOT / "_shared" / "references" / "task_manifest.json"

REQUIRED_TEMPLATE_FIELDS = ["中文功能摘要", "输入", "输出", "依赖", "适用场景"]
SUMMARY_ALIASES = ["中文功能摘要", "功能摘要", "摘要", "总结"]


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def safe_read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="gbk", errors="ignore")


def safe_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def json_write(path: Path, payload: dict[str, Any]) -> None:
    safe_write(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def rel(path: Path) -> str:
    try:
        return path.relative_to(SKILL_ROOT).as_posix()
    except ValueError:
        try:
            return path.relative_to(WORKSPACE_ROOT).as_posix()
        except ValueError:
            return path.as_posix()


def slug(value: str) -> str:
    value = value.replace("\\", "/")
    value = re.sub(r"[^A-Za-z0-9_.\-/\u4e00-\u9fff]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    return value or "unknown"


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    match = re.match(r"^---\s*\n(.*?)\n---\s*", text, flags=re.DOTALL)
    if not match:
        return {}
    result: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def extract_skill_dependencies(skill_dir: Path, text: str) -> list[str]:
    dependencies: set[str] = set()
    for match in re.finditer(r"\.\./([a-z0-9][a-z0-9-]*)/SKILL\.md", text):
        dependency = match.group(1)
        if dependency != skill_dir.name and (SKILL_ROOT / dependency / "SKILL.md").exists():
            dependencies.add(dependency)
    return sorted(dependencies)


def first_heading(text: str) -> str:
    metadata = parse_frontmatter(text)
    if metadata.get("description"):
        return metadata["description"]
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def section_exists(text: str, title: str) -> bool:
    return bool(re.search(rf"^#+\s*{re.escape(title)}\s*$", text, flags=re.MULTILINE))


def extract_section_lines(text: str, title: str) -> list[str]:
    pattern = re.compile(rf"^#+\s*{re.escape(title)}\s*$", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return []
    start = match.end()
    next_heading = re.search(r"^#+\s+", text[start:], flags=re.MULTILINE)
    end = start + next_heading.start() if next_heading else len(text)
    section = text[start:end].strip()
    result: list[str] = []
    for line in section.splitlines():
        cleaned = line.strip().strip("-*").strip()
        if cleaned:
            result.append(cleaned)
    return result


def strip_generated_governance(text: str) -> str:
    return re.split(r"^##\s*资产治理字段\s*$", text, maxsplit=1, flags=re.MULTILINE)[0]


def infer_category(skill_id: str) -> str:
    rules = [
        ("基础能力", ["llm"]),
        ("数据情报", ["news"]),
        ("市场事件", ["market-event", "event-calendar"]),
        ("registry", ["registry", "govern", "index"]),
        ("盘前策略", ["premarket"]),
        ("盘后复盘", ["postmarket"]),
        ("复盘生成", ["review", "daily"]),
        ("盘中监控", ["intraday"]),
        ("主升/交易模型", ["main-uptrend", "tail-close", "trading-model"]),
        ("数据与行情", ["data", "zhitu", "heatmap", "stock-pool", "crowding", "pass-line", "average-return"]),
        ("项目维护", ["maintenance"]),
        ("部署与工作流", ["deployment", "git", "open-source", "pipeline"]),
        ("策略移植", ["joinquant"]),
    ]
    for category, keywords in rules:
        if any(keyword in skill_id for keyword in keywords):
            return category
    return "未分类"


def infer_skill_tags(skill_id: str, category: str) -> str:
    if skill_id == "llm-integration":
        return "llm, openai-compatible, config, json, fallback, governance"
    if skill_id == "news-intelligence":
        return "news, intelligence, radar, sqlite, llm, fallback, cailianshe, eastmoney"
    if skill_id == "market-event-calendar":
        return "market-event, calendar, verification, confirmed, rumor, linked-claim, high-attention, web-module"
    if skill_id == "market-crowding-monitor":
        return "crowding, percentile, daily-k, duckdb, market, sector, stock, monitoring"
    if skill_id == "market-pass-line":
        return "market-breadth, pass-line, average-return, median, realtime, coverage"
    return f"{category}, needs-review"


def infer_skill_maintainer_notes(skill_id: str) -> str:
    if skill_id == "llm-integration":
        return "不得记录或输出真实 API Key；业务接入必须有规则兜底、JSON 校验和可审计状态。"
    if skill_id == "news-intelligence":
        return "不接入自动交易，不输出无条件买卖建议；LLM 可增强解读但不得覆盖来源事实。"
    if skill_id == "market-event-calendar":
        return "已确认事实与未确认流言必须隔离；高关注流言可关联已确认主体，但不得进入正式报告或被改写为确定事实。"
    if skill_id == "market-crowding-monitor":
        return "公式只存在于统一后端；盘中估算不得覆盖正式日K；覆盖不足时score必须为null。"
    if skill_id == "market-pass-line":
        return "算法只存在于统一后端；覆盖不足时必须保留数据不足或过期状态；不得用默认收益率冒充实时值。"
    return "needs-review"


def infer_purpose(path: Path, used_by: list[str], node_kind: str) -> str:
    name = path.name
    if name == "SKILL.md":
        return "Skill 主说明文件"
    if path.name == "base-tags.md":
        return "全局中文输出与基础标签规范"
    if path.name == "task_manifest.json":
        return "3.0 任务入口和校验清单"
    if node_kind == "script":
        if name.startswith("generate"):
            return "生成类脚本"
        if name.startswith("refresh") or name.startswith("update"):
            return "数据刷新/更新脚本"
        if name.startswith("verify") or "test" in name:
            return "校验/测试脚本"
        if "api" in name or "client" in name:
            return "数据接口/客户端脚本"
        return "Skill 运行脚本"
    if node_kind == "document":
        if path.suffix.lower() == ".md":
            return "Skill 参考文档"
        return "Skill 参考资源"
    if used_by:
        return "被 Skill 引用的资产"
    return "needs-review"


def iter_skill_dirs(include_registry: bool = True) -> list[Path]:
    dirs = [p for p in SKILL_ROOT.iterdir() if p.is_dir() and not p.name.startswith("_")]
    if not include_registry:
        dirs = [p for p in dirs if p.name != "skill-asset-registry"]
    return sorted(dirs, key=lambda p: p.name)


def collect_reference_mentions(skill_dir: Path, text: str) -> list[str]:
    text = strip_generated_governance(text)
    matches = re.findall(r"([A-Za-z0-9_-]+/references/[A-Za-z0-9_.\-/]+|references/[A-Za-z0-9_.\-/]+)", text)
    resolved: list[str] = []
    for match in matches:
        target = (skill_dir / match).resolve() if match.startswith("references/") else (SKILL_ROOT / match).resolve()
        try:
            resolved.append(target.relative_to(SKILL_ROOT).as_posix())
        except ValueError:
            resolved.append(target.as_posix())
    return resolved


def collect_task_usage() -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, Any]]:
    skill_used_by: dict[str, list[str]] = defaultdict(list)
    script_used_by: dict[str, list[str]] = defaultdict(list)
    manifest: dict[str, Any] = {}
    if not TASK_MANIFEST.exists():
        return skill_used_by, script_used_by, manifest
    manifest = json.loads(TASK_MANIFEST.read_text(encoding="utf-8"))
    for task_name, task in manifest.get("tasks", {}).items():
        skill = task.get("skill")
        script = task.get("script")
        if skill:
            skill_used_by[skill].append(f"task:{task_name}")
        if script:
            script_used_by[script].append(f"task:{task_name}")
    return skill_used_by, script_used_by, manifest


def ensure_registry_task(manifest: dict[str, Any]) -> bool:
    if not manifest:
        return False
    tasks = manifest.setdefault("tasks", {})
    if "skill-registry" in tasks:
        return False
    tasks["skill-registry"] = {
        "skill": "skill-asset-registry",
        "script": "_shared/scripts/govern_skill_assets.py",
        "args": [],
        "outputs": [
            ".codex/skill/current/skill-asset-registry/references/skill-asset-registry.json",
            ".codex/skill/current/skill-asset-registry/references/asset-audit-report.md",
        ],
        "description": "生成小蟹 Skill 注册表、脚本索引、文档索引和治理审计报告。",
    }
    TASK_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def missing_template_fields(text: str) -> list[str]:
    missing: list[str] = []
    if not any(section_exists(text, title) for title in SUMMARY_ALIASES):
        missing.append("中文功能摘要")
    for title in ["输入", "输出", "依赖", "适用场景"]:
        if not extract_section_lines(text, title):
            missing.append(title)
    return missing


def append_missing_template_sections(skill_dir: Path, text: str, missing: list[str]) -> bool:
    if not missing:
        return False
    description = first_heading(text) or "TODO"
    blocks: list[str] = []
    if "中文功能摘要" in missing:
        blocks.append(
            "## 中文功能摘要\n\n"
            f"TODO: 根据现有 Skill 内容补充一句中文功能摘要。当前描述参考：{description}\n"
        )
    if "输入" in missing:
        blocks.append(
            "## 输入\n\n"
            "- TODO: 补充该 Skill 需要读取的数据、文件、用户输入或前置任务。\n"
        )
    if "输出" in missing:
        blocks.append(
            "## 输出\n\n"
            "- TODO: 补充该 Skill 会生成的结论、文件、页面、数据或动作建议。\n"
        )
    if "依赖" in missing:
        blocks.append(
            "## 依赖\n\n"
            "- needs-review: 由 skill-asset-registry 统一登记脚本、文档和上游 Skill 关系。\n"
        )
    if "适用场景" in missing:
        blocks.append(
            "## 适用场景\n\n"
            "- TODO: 补充何时应该调用该 Skill，以及不应该调用的边界。\n"
        )
    new_text = text.rstrip() + "\n\n" + "\n\n".join(blocks).rstrip() + "\n"
    (skill_dir / "SKILL.md").write_text(new_text, encoding="utf-8", newline="\n")
    return True


def build_asset_governance_block(skill_dir: Path, text: str, script_paths: list[Path], document_paths: list[Path]) -> str:
    metadata = parse_frontmatter(text)
    title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), skill_dir.name)
    description = first_heading(text) or "TODO"
    summary_lines = extract_section_lines(text, "中文功能摘要")
    summary = summary_lines[0] if summary_lines else description
    script_list = "; ".join(rel(path) for path in script_paths) or "none"
    document_list = "; ".join(rel(path) for path in document_paths) or "none"
    category = infer_category(skill_dir.name)
    tags = infer_skill_tags(skill_dir.name, category)
    maintainer_notes = infer_skill_maintainer_notes(skill_dir.name)
    return (
        "\n\n## 资产治理字段\n\n"
        f"- id: {skill_dir.name}\n"
        f"- name: {metadata.get('name', skill_dir.name)}\n"
        f"- title: {title}\n"
        f"- summary: {summary}\n"
        f"- purpose: {description}\n"
        f"- category: {category}\n"
        "- inputs: 见 `## 输入`\n"
        "- outputs: 见 `## 输出`\n"
        "- dependencies: 见 `## 依赖`\n"
        f"- scripts: {script_list}\n"
        f"- documents: {document_list}\n"
        "- usageScenarios: 见 `## 适用场景`\n"
        "- status: active\n"
        f"- tags: {tags}\n"
        f"- maintainerNotes: {maintainer_notes}\n"
    )


def ensure_asset_governance_block(skill_dir: Path, text: str, script_paths: list[Path], document_paths: list[Path]) -> bool:
    if skill_dir.name == "skill-asset-registry":
        return False
    block = build_asset_governance_block(skill_dir, text, script_paths, document_paths)
    stripped = text.rstrip()
    old_status_pattern = re.compile(r"\n\n## 资产治理状态\n\n(?:- .*(?:\n|$))*\s*$", flags=re.MULTILINE)
    old_fields_pattern = re.compile(r"\n\n## 资产治理字段\n\n(?:- .*(?:\n|$))*\s*$", flags=re.MULTILINE)
    if old_status_pattern.search(stripped):
        new_text = old_status_pattern.sub(block, stripped) + "\n"
    elif old_fields_pattern.search(stripped):
        new_text = old_fields_pattern.sub(block, stripped) + "\n"
    else:
        new_text = stripped + block + "\n"
    if new_text != text:
        (skill_dir / "SKILL.md").write_text(new_text, encoding="utf-8", newline="\n")
        return True
    return False


def build_registry_skill() -> None:
    REGISTRY_REFERENCES.mkdir(parents=True, exist_ok=True)
    skill_md = """---
name: skill-asset-registry
description: 用于小蟹 Skill 资产治理、注册表维护、依赖审计、模板规范化、重复引用检查、孤儿 Skill 分类、脚本/文档索引和 Skill 蓝图结构管理。
---

# Skill 总管

## 中文功能摘要

统一登记小蟹 3.0 所有 Skill、脚本、文档、依赖、复用关系和治理异常，是维护 Skill 体系前必须先读取的总管入口。

## 输入

- `data/skills/current/*/SKILL.md`
- `data/skills/current/*/scripts/`
- `data/skills/current/*/references/`
- `data/skills/current/_shared/references/task_manifest.json`
- 3.0 蓝图扫描结果和依赖校验结果。

## 输出

- `references/skill-asset-registry.json`
- `references/skill-asset-registry.md`
- `references/scripts-index.md`
- `references/docs-index.md`
- `references/asset-audit-report.md`

## 依赖

- `_shared/scripts/govern_skill_assets.py`
- `_shared/references/task_manifest.json`
- `backend/xiaoxie3/skill_graph.py`

## 适用场景

- 新增、修改、合并或废弃 Skill 前，先读取总管 Skill。
- 排查重复引用、孤儿 Skill、缺少模板字段、无效路径和断链。
- 维护脚本、文档、共享资产和蓝图展示结构。
- 为 3.0 Skill 蓝图提供总管入口和资产分组信息。

## 资产治理字段

- id: skill-asset-registry
- name: skill-asset-registry
- title: Skill 总管
- summary: 统一维护 Skill 资产、脚本、文档、依赖、共享和异常关系。
- purpose: 让 AI 和开发者先从一个入口理解 Skill 体系。
- category: registry
- status: active
- tags: skill-governance, registry, blueprint, dependency-audit
- maintainerNotes: 所有不确定项必须标记 needs-review，不允许直接删除原资产。

## 使用规则

1. 不直接删除 Skill、脚本、文档。
2. 不随意改路径；确需迁移时必须记录 oldPath、newPath、reason、affectedSkills。
3. 正常共享资产登记为 shared，不作为错误处理。
4. 孤儿 Skill 先分类为 standalone、utility、deprecated-candidate、merge-candidate 或 needs-review。
5. 缺少字段可以先补“待确认”“未知”“需复核”，不能编造确定结论。
6. 重跑治理脚本后必须执行 3.0 verify 和 3.0 Skill 图谱校验。
"""
    safe_write(REGISTRY_DIR / "SKILL.md", skill_md)
    agents_dir = REGISTRY_DIR / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    safe_write(
        agents_dir / "openai.yaml",
        "name: skill-asset-registry\n"
        "description: 维护小蟹 Skill 资产治理注册表和索引。\n"
        "version: 0.1.0\n",
    )


def classify_orphan(skill_id: str) -> dict[str, str]:
    if skill_id == "skill-asset-registry":
        return {"class": "registry-entry", "status": "active", "reason": "总管 Skill 作为全局入口。"}
    utility_keywords = ["git", "deployment", "data", "open-source", "heatmap", "pipeline", "llm"]
    if any(keyword in skill_id for keyword in utility_keywords):
        return {"class": "standalone-utility", "status": "active", "reason": "工具/基础设施类 Skill，可独立调用。"}
    if any(keyword in skill_id for keyword in ["joinquant", "note-capture", "stock-pool"]):
        return {"class": "standalone", "status": "active", "reason": "场景型 Skill，可能不在固定任务链路中。"}
    return {"class": "needs-review", "status": "needs-review", "reason": "未发现稳定上游入口，需要人工确认是否接入主流程。"}


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    lines.extend("| " + " | ".join(str(cell).replace("\n", "<br>") for cell in row) + " |" for row in rows)
    return "\n".join(lines)


def main() -> None:
    build_registry_skill()
    skill_used_by_tasks, script_used_by_tasks, manifest = collect_task_usage()
    registry_task_added = ensure_registry_task(manifest)

    skills: list[dict[str, Any]] = []
    scripts: dict[str, dict[str, Any]] = {}
    documents: dict[str, dict[str, Any]] = {}
    duplicate_references: list[dict[str, Any]] = []
    missing_before: dict[str, list[str]] = {}
    template_updates: list[str] = []
    governance_updates: list[str] = []
    mention_usage: dict[str, list[str]] = defaultdict(list)

    for skill_dir in iter_skill_dirs(include_registry=True):
        skill_md = skill_dir / "SKILL.md"
        text = safe_read(skill_md) if skill_md.exists() else ""
        metadata = parse_frontmatter(text)
        description = first_heading(text)
        missing = missing_template_fields(text) if text else REQUIRED_TEMPLATE_FIELDS.copy()
        if missing:
            missing_before[skill_dir.name] = missing
            if skill_md.exists() and append_missing_template_sections(skill_dir, text, missing):
                template_updates.append(skill_dir.name)
                text = safe_read(skill_md)

        script_paths = sorted((skill_dir / "scripts").rglob("*.py")) if (skill_dir / "scripts").exists() else []
        document_paths = sorted([p for p in (skill_dir / "references").rglob("*") if p.is_file()]) if (skill_dir / "references").exists() else []
        if skill_md.exists() and ensure_asset_governance_block(skill_dir, text, script_paths, document_paths):
            governance_updates.append(skill_dir.name)
            text = safe_read(skill_md)
        mention_paths = collect_reference_mentions(skill_dir, text) if text else []
        for resource, count in Counter(mention_paths).items():
            if count > 1:
                duplicate_references.append(
                    {
                        "skill": skill_dir.name,
                        "resource": resource,
                        "count": count,
                        "class": "无意义重复" if Path(resource).exists() else "重复引用",
                        "action": "同一 Skill 内重复声明时由蓝图扫描去重；跨 Skill 共享登记为 shared。",
                    }
                )
        for resource in sorted(set(mention_paths)):
            mention_usage[resource].append(skill_dir.name)

        for script in script_paths:
            key = rel(script)
            used_by = [skill_dir.name] + script_used_by_tasks.get(key, [])
            scripts[key] = {
                "id": f"script:{slug(key)}",
                "path": key,
                "name": script.name,
                "purpose": infer_purpose(script, used_by, "script"),
                "usedBySkills": sorted(set([skill_dir.name])),
                "shared": False,
                "status": "active",
                "exists": script.exists(),
                "notes": "由所属 Skill 管理。",
            }

        for doc in document_paths:
            key = rel(doc)
            documents[key] = {
                "id": f"document:{slug(key)}",
                "path": key,
                "name": doc.name,
                "purpose": infer_purpose(doc, [skill_dir.name], "document"),
                "usedBySkills": sorted(set([skill_dir.name] + mention_usage.get(key, []))),
                "shared": False,
                "status": "active",
                "exists": doc.exists(),
                "notes": "由所属 Skill references 管理。",
            }

        orphan_info = classify_orphan(skill_dir.name) if not skill_used_by_tasks.get(skill_dir.name) else {"class": "connected", "status": "active", "reason": "已由 task_manifest 登记。"}
        dependencies = extract_skill_dependencies(skill_dir, text)
        if skill_dir.name != "skill-asset-registry":
            dependencies.append("skill-asset-registry")
        skills.append(
            {
                "id": skill_dir.name,
                "name": metadata.get("name", skill_dir.name),
                "title": next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), skill_dir.name),
                "summary": extract_section_lines(text, "中文功能摘要")[0] if extract_section_lines(text, "中文功能摘要") else description,
                "category": infer_category(skill_dir.name),
                "status": orphan_info["status"],
                "owner/module": infer_category(skill_dir.name),
                "inputs": extract_section_lines(text, "输入") or ["needs-review"],
                "outputs": extract_section_lines(text, "输出") or ["needs-review"],
                "dependsOn": sorted(set(dependencies)),
                "usedBy": sorted(skill_used_by_tasks.get(skill_dir.name, [])),
                "scripts": [rel(p) for p in script_paths],
                "documents": [rel(p) for p in document_paths],
                "tags": [infer_category(skill_dir.name), orphan_info["class"]],
                "notes": orphan_info["reason"],
                "orphanClass": orphan_info["class"],
                "missingTemplateFieldsBefore": missing_before.get(skill_dir.name, []),
            }
        )

    shared_script_paths = sorted((SKILL_ROOT / "_shared" / "scripts").rglob("*.py")) if (SKILL_ROOT / "_shared" / "scripts").exists() else []
    for script in shared_script_paths:
        key = rel(script)
        users = sorted(set(script_used_by_tasks.get(key, [])))
        if key == "_shared/scripts/govern_skill_assets.py":
            users.append("skill-asset-registry")
        scripts[key] = {
            "id": f"script:{slug(key)}",
            "path": key,
            "name": script.name,
            "purpose": infer_purpose(script, users, "script"),
            "usedBySkills": sorted(set(users)),
            "shared": True,
            "status": "active",
            "exists": script.exists(),
            "notes": "共享脚本，由 _shared 管理。",
        }

    shared_document_paths = (
        sorted([p for p in (SKILL_ROOT / "_shared" / "references").rglob("*") if p.is_file()])
        if (SKILL_ROOT / "_shared" / "references").exists()
        else []
    )
    for doc in shared_document_paths:
        key = rel(doc)
        users = sorted(set(mention_usage.get(key, [])))
        if key == "_shared/references/task_manifest.json":
            users.append("skill-asset-registry")
        documents[key] = {
            "id": f"document:{slug(key)}",
            "path": key,
            "name": doc.name,
            "purpose": infer_purpose(doc, users, "document"),
            "usedBySkills": sorted(set(users)),
            "shared": True,
            "status": "active",
            "exists": doc.exists(),
            "notes": "共享文档，由 _shared 管理。",
        }

    shared_documents: list[dict[str, Any]] = []
    for resource, users in mention_usage.items():
        if resource in documents:
            documents[resource]["usedBySkills"] = sorted(set(documents[resource]["usedBySkills"] + users))
        elif resource.endswith((".md", ".json", ".yaml", ".yml", ".txt")):
            target = (SKILL_ROOT / resource).resolve()
            documents[resource] = {
                "id": f"document:{slug(resource)}",
                "path": resource,
                "name": target.name,
                "purpose": infer_purpose(target, users, "document"),
                "usedBySkills": sorted(set(users)),
                "shared": False,
                "status": "active" if target.exists() else "needs-review",
                "exists": target.exists(),
                "notes": "由 SKILL.md 引用识别。",
            }

    for item in documents.values():
        item["shared"] = len(item["usedBySkills"]) > 1
        if item["shared"]:
            shared_documents.append(item)

    for item in scripts.values():
        item["shared"] = item["shared"] or len(item["usedBySkills"]) > 1 or item["path"].startswith("_shared/")

    shared_scripts = [item for item in scripts.values() if item["shared"]]

    orphan_skills = [skill for skill in skills if skill["orphanClass"] != "connected"]
    missing_after = {
        skill_dir.name: missing_template_fields(safe_read(skill_dir / "SKILL.md"))
        for skill_dir in iter_skill_dirs(include_registry=True)
        if (skill_dir / "SKILL.md").exists() and missing_template_fields(safe_read(skill_dir / "SKILL.md"))
    }

    registry = {
        "generated_at": now_iso(),
        "schema_version": "0.1.0",
        "source_root": rel(SKILL_ROOT),
        "skills": sorted(skills, key=lambda item: item["id"]),
        "scripts": sorted(scripts.values(), key=lambda item: item["path"]),
        "documents": sorted(documents.values(), key=lambda item: item["path"]),
        "shared": {
            "scripts": sorted(shared_scripts, key=lambda item: item["path"]),
            "documents": sorted(shared_documents, key=lambda item: item["path"]),
            "duplicateReferences": duplicate_references,
        },
        "exceptions": {
            "orphanSkills": orphan_skills,
            "duplicateReferences": duplicate_references,
            "missingTemplateFieldsBefore": missing_before,
            "missingTemplateFieldsAfter": missing_after,
            "deprecatedCandidates": [],
            "reviewRequired": [
                skill for skill in orphan_skills if skill["orphanClass"] in {"needs-review", "merge-candidate", "deprecated-candidate"}
            ],
        },
        "changes": {
            "registryTaskAdded": registry_task_added,
            "templateFieldsAppended": sorted(template_updates),
            "assetGovernanceBlocksUpdated": sorted(governance_updates),
            "movedFiles": [],
            "deletedFiles": [],
        },
    }
    json_write(REGISTRY_JSON, registry)

    skill_rows = [
        [
            skill["id"],
            skill["category"],
            skill["status"],
            skill["orphanClass"],
            str(len(skill["scripts"])),
            str(len(skill["documents"])),
            ", ".join(skill["missingTemplateFieldsBefore"]) or "-",
        ]
        for skill in registry["skills"]
    ]
    safe_write(
        REGISTRY_MD,
        "# Skill 注册表\n\n"
        f"- 生成时间：{registry['generated_at']}\n"
        f"- Skill 数：{len(registry['skills'])}\n"
        f"- 脚本数：{len(registry['scripts'])}\n"
        f"- 文档数：{len(registry['documents'])}\n\n"
        + table(["Skill", "分类", "状态", "孤儿分类", "脚本", "文档", "治理前缺字段"], skill_rows)
        + "\n",
    )

    safe_write(
        SCRIPTS_INDEX_MD,
        "# 脚本索引\n\n"
        f"- 生成时间：{registry['generated_at']}\n\n"
        + table(
            ["路径", "用途", "被 Skill 使用", "共享", "状态", "备注"],
            [
                [
                    item["path"],
                    item["purpose"],
                    ", ".join(item["usedBySkills"]) or "-",
                    "是" if item["shared"] else "否",
                    item["status"],
                    item["notes"],
                ]
                for item in registry["scripts"]
            ],
        )
        + "\n",
    )

    safe_write(
        DOCS_INDEX_MD,
        "# 文档索引\n\n"
        f"- 生成时间：{registry['generated_at']}\n\n"
        + table(
            ["路径", "用途", "被 Skill 使用", "共享", "状态", "备注"],
            [
                [
                    item["path"],
                    item["purpose"],
                    ", ".join(item["usedBySkills"]) or "-",
                    "是" if item["shared"] else "否",
                    item["status"],
                    item["notes"],
                ]
                for item in registry["documents"]
            ],
        )
        + "\n",
    )

    safe_write(
        AUDIT_REPORT_MD,
        "# Skill 资产治理审计报告\n\n"
        f"- 生成时间：{registry['generated_at']}\n"
        f"- Skill 总数：{len(registry['skills'])}\n"
        f"- 脚本总数：{len(registry['scripts'])}\n"
        f"- 文档总数：{len(registry['documents'])}\n"
        f"- 重复引用：{len(duplicate_references)}\n"
        f"- 孤儿 Skill：{len(orphan_skills)}\n"
        f"- 治理前缺少模板字段 Skill：{len(missing_before)}\n"
        f"- 治理后缺少模板字段 Skill：{len(missing_after)}\n\n"
        "## 重复引用分类\n\n"
        + (
            table(["Skill", "资源", "次数", "分类", "处理"], [[i["skill"], i["resource"], str(i["count"]), i["class"], i["action"]] for i in duplicate_references])
            if duplicate_references
            else "无。\n"
        )
        + "\n\n## 孤儿 Skill 分类\n\n"
        + table(["Skill", "分类", "状态", "原因"], [[i["id"], i["orphanClass"], i["status"], i["notes"]] for i in orphan_skills])
        + "\n\n## 高风险改动点\n\n"
        "- 未移动文件。\n"
        "- 未删除 Skill、脚本或文档。\n"
        "- 仅补齐缺失模板字段，并生成 registry/index 文件。\n"
        "- 跨 Skill 共享资产登记为 shared，不作为错误删除。\n",
    )

    print(json.dumps({
        "skills": len(registry["skills"]),
        "scripts": len(registry["scripts"]),
        "documents": len(registry["documents"]),
        "duplicateReferences": len(duplicate_references),
        "orphanSkills": len(orphan_skills),
        "missingTemplateFieldsBeforeSkills": len(missing_before),
        "missingTemplateFieldsAfterSkills": len(missing_after),
        "templateFieldsAppended": sorted(template_updates),
        "assetGovernanceBlocksUpdated": sorted(governance_updates),
        "registryTaskAdded": registry_task_added,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

