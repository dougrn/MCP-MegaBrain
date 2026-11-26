"""Model Context Protocol (MCP) Server for MegaBrain."""

from typing import Optional
from megabrain.db import MegaBrainDB

# Compatibility import for mcp 1.x and 2.x
try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer

# Initialize server and database
server = MCPServer(
    name="MegaBrain",
    instructions=(
        "MegaBrain is your persistent external brain and memory across all AI coding sessions. "
        "Before generating code, querying databases, or designing features, you MUST call `brain_consult`. "
        "After solving a tricky bug, struggling with retries, or discovering a non-obvious pitfall, "
        "you MUST call `brain_record_experience` so the mistake is vaccinated and never repeated."
    ),
)
db = MegaBrainDB()


@server.tool()
def brain_consult(context: str = "", project: str = "global", model: str = "all") -> str:
    """
    MANDATORY PRE-FLIGHT CHECK: Call this before writing, designing, or refactoring code.
    Returns:
    - Active project rules & hard constraints
    - Prerequisite specifications you MUST inspect before coding
    - Known AI blind spots (previous traps & working vaccines)
    - Golden Patterns (verified working code snippets to use directly)

    Args:
        context: The topic, stack, or task description (e.g., 'php mysql pdo', 'react button design', 'authentication'). Leave empty or 'all' to load everything.
        project: Identifier of the current project (e.g., 'ldg', 'casafleet', 'buscapjota'). Do not use 'global' if working inside a specific project.
        model: (Optional) Identifier of the AI model being used (e.g., 'gemini-1.5-pro', 'claude-3-5-sonnet', 'gpt-4o'). If omitted or 'all', returns general rules and vaccines.
    """
    result = db.consult(context_query=context, project=project, model=model)
    return result.formatted_prompt


@server.tool()
def brain_load_project(project: str = "global", model: str = "all") -> str:
    """
    LOAD COMPLETE BRAIN KNOWLEDGE: Call this whenever the user says:
    - 'leia todas as regras do projeto'
    - 'carregue as regras do MegaBrain'
    - 'load all project rules'
    - 'what are the rules for this project?'
    Returns all active rules, mandatory specifications, anti-patterns, and golden patterns for the project.

    Args:
        project: Identifier of the current project (e.g., 'ldg', 'casafleet', 'buscapjota').
        model: (Optional) Identifier of the AI model being used (e.g., 'gemini-1.5-pro', 'claude-3-5-sonnet'). Defaults to 'all'.
    """
    result = db.consult(context_query="all", project=project, model=model)
    return result.formatted_prompt


@server.tool()
def brain_record_experience(
    context: str,
    what_failed: str,
    fix_applied: str,
    project: str = "global",
    verified_snippet: str = "",
    model: str = "all",
) -> str:
    """
    VACCINATE AGAINST MISTAKES: Call this whenever you spent >= 2 attempts fixing an error,
    encountered an unexpected runtime pitfall, or when the user says 'grava isso' / 'aprende isso'.

    Args:
        context: Stack/domain keywords (e.g., 'php mysql utf8mb4', 'docker windows networking')
        what_failed: The anti-pattern or rookie mistake the AI made
        fix_applied: The exact working solution or insight that solved it
        project: Identifier of the current project (e.g., 'ldg', 'casafleet', 'buscapjota'). CRITICAL: Never use 'global' unless universally applicable to all software repositories.
        verified_snippet: (Optional) The working code block to also save as a Golden Pattern
        model: (Optional) Identifier of the AI model that encountered this error (e.g., 'claude-3-5-sonnet', 'gemini-1.5-pro'). Defaults to 'all'.
    """
    exp = db.record_experience(
        context=context,
        what_failed=what_failed,
        fix_applied=fix_applied,
        project=project,
        model=model,
    )

    pattern_msg = ""
    if verified_snippet and verified_snippet.strip():
        title = f"Fix for: {what_failed[:50]}"
        pat = db.add_golden_pattern(
            title=title,
            context=context,
            code_snippet=verified_snippet.strip(),
            explanation=fix_applied,
            project=project,
            model=model,
        )
        pattern_msg = f" Also created Golden Pattern #{pat.id} ('{pat.title}')."

    scope_warn = " ⚠️ [Saved as 'global' - this will apply to ALL projects]" if exp.project == "global" else ""
    model_info = f", Model: '{exp.model}'" if exp.model != "all" else ""
    return (
        f"✅ Experience recorded successfully [ID: {exp.id}, Recurrence: {exp.recurrence_count}x, Project: '{exp.project}'{model_info}]. "
        f"Trap '{what_failed[:40]}...' is now vaccinated for '{context}'.{pattern_msg}{scope_warn}"
    )


@server.tool()
def brain_record_rule(
    rule: str,
    category: str = "general",
    project: str = "global",
    severity: str = "CRITICAL",
    model: str = "all",
) -> str:
    """
    Enforce a strict constraint that agents must always obey.

    Args:
        rule: The constraint statement (e.g., 'All code comments and docs must be in English')
        category: Category like 'language', 'architecture', 'security', 'git', 'style', 'general'
        project: Identifier of the current project (e.g., 'ldg', 'casafleet', 'buscapjota'). CRITICAL: Never use 'global' for project-specific rules, as 'global' rules are injected into every single repository!
        severity: 'CRITICAL', 'HIGH', 'MEDIUM', or 'LOW'
        model: (Optional) Identifier of the AI model this rule applies to. Defaults to 'all'.
    """
    created = db.add_rule(rule=rule, category=category, project=project, severity=severity, model=model)
    scope_warn = " ⚠️ [Saved as 'global' - this rule will be injected into ALL projects!]" if created.project == "global" else ""
    model_info = f" [Model: {created.model}]" if created.model != "all" else ""
    return f"✅ Rule registered [ID: {created.id}] for project '{created.project}'{model_info}: [{created.severity}] {created.rule}{scope_warn}"


@server.tool()
def brain_require_spec(
    spec_path: str,
    trigger_pattern: str,
    instruction: str = "",
    project: str = "global",
) -> str:
    """
    Register a specification file that the agent MUST read before working on matching topics.

    Args:
        spec_path: Path to spec file (e.g., 'specs/design-tokens.md', 'docs/api.md')
        trigger_pattern: Comma-separated keywords triggering this requirement (e.g., 'design, ui, layout, componentes')
        instruction: Directive for the agent (e.g., 'Read design tokens before generating CSS')
        project: Identifier of the current project (e.g., 'ldg', 'casafleet', 'buscapjota'). Do NOT use 'global' unless the spec file exists in all projects.
    """
    spec = db.add_spec(
        spec_path=spec_path,
        trigger_pattern=trigger_pattern,
        instruction=instruction,
        project=project,
    )
    return (
        f"✅ Prerequisite Spec registered [ID: {spec.id}] for project '{spec.project}': "
        f"When task matches '{spec.trigger_pattern}' -> MUST read '{spec.spec_path}'."
    )


@server.tool()
def brain_record_golden_pattern(
    title: str,
    context: str,
    code_snippet: str,
    explanation: str = "",
    project: str = "global",
    model: str = "all",
) -> str:
    """
    Save a battle-tested code snippet that agents must copy/adopt instead of reinventing boilerplate.

    Args:
        title: Short descriptive title
        context: Stack/domain keywords (e.g., 'php mysql pdo')
        code_snippet: The exact verified working code
        explanation: Explanation of why this pattern is preferred
        project: Identifier of the current project (e.g., 'ldg', 'casafleet', 'buscapjota'). Do NOT use 'global' unless universally applicable.
        model: (Optional) Identifier of the AI model this pattern applies to. Defaults to 'all'.
    """
    pat = db.add_golden_pattern(
        title=title,
        context=context,
        code_snippet=code_snippet,
        explanation=explanation,
        project=project,
        model=model,
    )
    model_info = f", Model: '{pat.model}'" if pat.model != "all" else ""
    return f"✅ Golden Pattern registered [ID: {pat.id}]: '{pat.title}' for context '{pat.context}' (Project: '{pat.project}'{model_info})."


@server.tool()
def brain_delete_record(item_type: str, item_id: int) -> str:
    """
    Delete a stored memory record by its type and ID.

    Args:
        item_type: Type of item to delete: 'rule', 'spec', 'experience', or 'pattern'
        item_id: The integer ID of the record to delete
    """
    target = item_type.strip().lower()
    if target in ("rule", "rules", "r"):
        success = db.delete_rule(item_id)
        label = "Rule"
    elif target in ("spec", "specs", "s", "mandatory_spec", "mandatory_specs"):
        success = db.delete_spec(item_id)
        label = "Prerequisite Spec"
    elif target in ("experience", "experiences", "exp", "trap", "traps", "e"):
        success = db.delete_experience(item_id)
        label = "Experience"
    elif target in ("pattern", "patterns", "golden_pattern", "golden_patterns", "pat", "p"):
        success = db.delete_golden_pattern(item_id)
        label = "Golden Pattern"
    else:
        return (
            f"❌ Unknown item_type '{item_type}'. "
            "Supported types: 'rule', 'spec', 'experience', 'pattern'."
        )

    if success:
        return f"✅ {label} #{item_id} deleted successfully."
    return f"❌ {label} #{item_id} not found."


@server.tool()
def brain_list_items(item_type: str = "rules", project: str = "all") -> str:
    """
    List stored records with their IDs, allowing inspection before deleting or updating.

    Args:
        item_type: Category to list ('rules', 'specs', 'experiences', 'patterns', or 'all')
        project: Filter by project name or 'all' (default: 'all')
    """
    target = item_type.strip().lower()
    p = project.strip().lower() if project else "all"
    output_sections = []

    if target in ("rule", "rules", "r", "all"):
        rules = db.list_rules(project=p)
        if rules:
            lines = [f"### Rules (Project: '{p}'):"]
            for r in rules:
                model_tag = f" [{r.model}]" if r.model != "all" else ""
                lines.append(f"- [{r.id}] **[{r.severity}] ({r.project} / {r.category}){model_tag}**: {r.rule}")
            output_sections.append("\n".join(lines))
        elif target != "all":
            output_sections.append(f"No rules found for project '{p}'.")

    if target in ("spec", "specs", "s", "mandatory_spec", "all"):
        specs = db.list_specs(project=p)
        if specs:
            lines = [f"### Prerequisite Specs (Project: '{p}'):"]
            for s in specs:
                lines.append(f"- [{s.id}] **({s.project})** Trigger: `{s.trigger_pattern}` -> File: `{s.spec_path}` ({s.instruction})")
            output_sections.append("\n".join(lines))
        elif target != "all":
            output_sections.append(f"No prerequisite specs found for project '{p}'.")

    if target in ("experience", "experiences", "exp", "trap", "traps", "e", "all"):
        experiences = db.list_experiences(project=p)
        if experiences:
            lines = [f"### Experiences / Vaccines (Project: '{p}'):"]
            for e in experiences:
                model_tag = f" [{e.model}]" if e.model != "all" else ""
                lines.append(f"- [{e.id}] **({e.project} / {e.context}){model_tag}** [{e.recurrence_count}x]:\n  - Trap: {e.what_failed}\n  - Fix: {e.fix_applied}")
            output_sections.append("\n".join(lines))
        elif target != "all":
            output_sections.append(f"No experiences found for project '{p}'.")

    if target in ("pattern", "patterns", "golden_pattern", "golden_patterns", "pat", "p", "all"):
        patterns = db.list_golden_patterns(project=p)
        if patterns:
            lines = [f"### Golden Patterns (Project: '{p}'):"]
            for pat in patterns:
                model_tag = f" [{pat.model}]" if pat.model != "all" else ""
                snippet_preview = pat.code_snippet[:60].replace("\n", " ")
                lines.append(f"- [{pat.id}] **({pat.project} / {pat.context}){model_tag}** '{pat.title}': `{snippet_preview}...`")
            output_sections.append("\n".join(lines))
        elif target != "all":
            output_sections.append(f"No golden patterns found for project '{p}'.")

    if not output_sections:
        if target == "all":
            return f"No records found in database for project '{p}'."
        return f"❌ Unknown item_type '{item_type}'. Supported types: 'rules', 'specs', 'experiences', 'patterns', 'all'."

    return "\n\n".join(output_sections)


@server.tool()
def brain_list_rules(project: str = "global", model: str = "all") -> str:
    """
    List all active rules for the given project including global rules, optionally filtered by model.

    Args:
        project: Project identifier (e.g. 'ldg', 'global')
        model: (Optional) Filter by model identifier. Defaults to 'all'.
    """
    rules = db.list_rules(project=project, model=model)
    if not rules:
        return f"No rules recorded for project '{project}'."
    lines = [f"### Rules for project '{project}':"]
    for r in rules:
        model_tag = f" [{r.model}]" if r.model != "all" else ""
        lines.append(f"- [{r.id}] **[{r.severity}] ({r.project} / {r.category}){model_tag}**: {r.rule}")
    return "\n".join(lines)


@server.tool()
def brain_stats() -> str:
    """Get current knowledge base statistics."""
    stats = db.get_stats()
    return (
        f"📊 MegaBrain Database: {stats['db_path']}\n"
        f"- Rules: {stats['rules']}\n"
        f"- Mandatory Specs: {stats['mandatory_specs']}\n"
        f"- Experiences (Vaccines): {stats['experiences']}\n"
        f"- Golden Patterns: {stats['golden_patterns']}"
    )


# MCP Resources
@server.resource("megabrain://rules")
def resource_rules() -> str:
    """Read all global and project rules."""
    rules = db.list_rules("all")
    return "\n".join([f"- [{r.project} / {r.severity}] ({r.category}): {r.rule}" for r in rules])


@server.resource("megabrain://stats")
def resource_stats() -> str:
    """Read knowledge base statistics."""
    return brain_stats()


def main():
    """Main entrypoint for MCP stdio transport."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
