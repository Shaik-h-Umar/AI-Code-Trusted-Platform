"""Initial CodeTrust schema

Revision ID: 0001
Revises:
Create Date: 2026-11-22

"""

import re
from pathlib import Path

from alembic import op
from sqlalchemy import text

# revision identifiers, used by Alembic.
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _read_schema() -> str:
    """Read the schema.sql file and return its contents."""
    schema_path = Path(__file__).resolve().parents[2] / "db" / "schema.sql"
    return schema_path.read_text()


def upgrade() -> None:
    """Apply the complete schema from db/schema.sql."""
    schema_sql = _read_schema()
    # Split on semicolon at statement boundaries, respecting dollar-quoted strings
    statements = _split_sql_statements(schema_sql)
    conn = op.get_bind()
    for stmt in statements:
        # Strip all comments to avoid parameter parsing issues with colons in JSON examples
        stmt = _strip_all_comments(stmt).strip()
        if stmt:
            # Use text() with literal_binds to avoid parameter parsing issues
            conn.execute(text(stmt).execution_options(compile_kwargs={"literal_binds": True}))


def _strip_all_comments(sql: str) -> str:
    """Remove all comments (both -- and /* */) from SQL, respecting string literals and dollar quotes."""
    result = []
    i = 0
    n = len(sql)
    in_single_quote = False
    in_double_quote = False
    in_dollar_quote = False
    dollar_tag = ""
    in_single_line_comment = False
    in_multi_line_comment = False

    while i < n:
        ch = sql[i]

        if in_single_line_comment:
            if ch == "\n":
                in_single_line_comment = False
                result.append(ch)
            i += 1
            continue

        if in_multi_line_comment:
            if ch == "*" and i + 1 < n and sql[i + 1] == "/":
                in_multi_line_comment = False
                i += 2
            else:
                i += 1
            continue

        if in_dollar_quote:
            result.append(ch)
            if ch == "$" and sql.startswith(dollar_tag, i):
                result.append(dollar_tag[1:])
                in_dollar_quote = False
                i += len(dollar_tag)
            else:
                i += 1
            continue

        if ch == "'" and not in_double_quote:
            in_single_quote = not in_single_quote
            result.append(ch)
            i += 1
            continue

        if ch == '"' and not in_single_quote:
            in_double_quote = not in_double_quote
            result.append(ch)
            i += 1
            continue

        if ch == "-" and i + 1 < n and sql[i + 1] == "-" and not in_single_quote and not in_double_quote:
            in_single_line_comment = True
            i += 2
            continue

        if ch == "/" and i + 1 < n and sql[i + 1] == "*" and not in_single_quote and not in_double_quote:
            in_multi_line_comment = True
            i += 2
            continue

        if ch == "$" and not in_single_quote and not in_double_quote:
            tag_end = sql.find("$", i + 1)
            if tag_end != -1:
                potential_tag = sql[i : tag_end + 1]
                tag_content = potential_tag[1:-1]
                if re.match(r"^[a-zA-Z0-9_]*$", tag_content):
                    result.append(potential_tag)
                    in_dollar_quote = True
                    dollar_tag = potential_tag
                    i = tag_end + 1
                    continue

        result.append(ch)
        i += 1

    return "".join(result)


def _split_sql_statements(sql: str) -> list[str]:
    """Split SQL into individual statements, respecting dollar-quoted strings and comments."""
    statements = []
    current = []
    i = 0
    n = len(sql)

    # State
    in_single_quote = False
    in_double_quote = False
    in_dollar_quote = False
    dollar_tag = ""
    in_single_line_comment = False
    in_multi_line_comment = False

    while i < n:
        ch = sql[i]

        # Handle single-line comment
        if in_single_line_comment:
            current.append(ch)
            if ch == "\n":
                in_single_line_comment = False
            i += 1
            continue

        # Handle multi-line comment
        if in_multi_line_comment:
            current.append(ch)
            if ch == "*" and i + 1 < n and sql[i + 1] == "/":
                current.append("/")
                in_multi_line_comment = False
                i += 2
            else:
                i += 1
            continue

        # Handle dollar-quoted string
        if in_dollar_quote:
            current.append(ch)
            # Check for closing dollar tag
            if ch == "$" and sql.startswith(dollar_tag, i):
                current.append(dollar_tag[1:])  # append rest of tag (without first $)
                in_dollar_quote = False
                i += len(dollar_tag)
            else:
                i += 1
            continue

        # Handle single quotes
        if ch == "'" and not in_double_quote:
            current.append(ch)
            in_single_quote = not in_single_quote
            i += 1
            continue

        # Handle double quotes
        if ch == '"' and not in_single_quote:
            current.append(ch)
            in_double_quote = not in_double_quote
            i += 1
            continue

        # Check for comment starts
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            current.append("-")
            current.append("-")
            in_single_line_comment = True
            i += 2
            continue

        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            current.append("/")
            current.append("*")
            in_multi_line_comment = True
            i += 2
            continue

        # Check for dollar-quoted string start ($tag$)
        if ch == "$" and not in_single_quote and not in_double_quote:
            # Find the next $ to get the tag
            tag_end = sql.find("$", i + 1)
            if tag_end != -1:
                potential_tag = sql[i : tag_end + 1]  # includes both $...$
                # Verify it's a valid dollar quote tag (alphanumeric/underscore between $)
                tag_content = potential_tag[1:-1]
                if re.match(r"^[a-zA-Z0-9_]*$", tag_content):
                    current.append(potential_tag)
                    in_dollar_quote = True
                    dollar_tag = potential_tag
                    i = tag_end + 1
                    continue

        # Statement terminator
        if ch == ";" and not in_single_quote and not in_double_quote and not in_dollar_quote:
            statements.append("".join(current))
            current = []
            i += 1
            continue

        current.append(ch)
        i += 1

    # Add remaining
    if current:
        statements.append("".join(current))

    return statements


def downgrade() -> None:
    """Cleanly drop all objects created by 0001_initial.

    Order matters: drop dependent objects first, then tables, then types/functions.
    """
    op.execute("""
        -- Drop triggers first
        DROP TRIGGER IF EXISTS trg_workers_seen ON worker_heartbeats;
        DROP TRIGGER IF EXISTS trg_audit_no_truncate ON audit_logs;
        DROP TRIGGER IF EXISTS trg_audit_no_update ON audit_logs;
        DROP TRIGGER IF EXISTS trg_findings_updated ON findings;
        DROP TRIGGER IF EXISTS trg_runs_updated ON analysis_runs;
        DROP TRIGGER IF EXISTS trg_pr_updated ON pull_requests;
        DROP TRIGGER IF EXISTS trg_repos_updated ON repositories;
        DROP TRIGGER IF EXISTS trg_inst_updated ON github_installations;
        DROP TRIGGER IF EXISTS trg_users_updated ON users;
        DROP TRIGGER IF EXISTS trg_org_updated ON organizations;

        -- Drop functions
        DROP FUNCTION IF EXISTS audit_logs_immutable();
        DROP FUNCTION IF EXISTS set_updated_at();

        -- Drop tables in dependency order (children first)
        DROP TABLE IF EXISTS mutants CASCADE;
        DROP TABLE IF EXISTS mutation_runs CASCADE;
        DROP TABLE IF EXISTS evidence_artifacts CASCADE;
        DROP TABLE IF EXISTS finding_dispositions CASCADE;
        DROP TABLE IF EXISTS findings CASCADE;
        DROP TABLE IF EXISTS llm_calls CASCADE;
        DROP TABLE IF EXISTS analysis_run_events CASCADE;
        DROP TABLE IF EXISTS analysis_runs CASCADE;
        DROP TABLE IF EXISTS pull_requests CASCADE;
        DROP TABLE IF EXISTS repositories CASCADE;
        DROP TABLE IF EXISTS github_installations CASCADE;
        DROP TABLE IF EXISTS user_sessions CASCADE;
        DROP TABLE IF EXISTS org_memberships CASCADE;
        DROP TABLE IF EXISTS users CASCADE;
        DROP TABLE IF EXISTS organizations CASCADE;
        DROP TABLE IF EXISTS webhook_deliveries CASCADE;
        DROP TABLE IF EXISTS audit_logs CASCADE;
        DROP TABLE IF EXISTS worker_heartbeats CASCADE;

        -- Drop enum types
        DROP TYPE IF EXISTS account_type;
        DROP TYPE IF EXISTS org_role;
        DROP TYPE IF EXISTS repository_selection;
        DROP TYPE IF EXISTS gate_mode;
        DROP TYPE IF EXISTS pr_state;
        DROP TYPE IF EXISTS trigger_type;
        DROP TYPE IF EXISTS analysis_status;
        DROP TYPE IF EXISTS risk_tier;
        DROP TYPE IF EXISTS dynamic_mode;
        DROP TYPE IF EXISTS dimension_state;
        DROP TYPE IF EXISTS check_conclusion;
        DROP TYPE IF EXISTS report_status;
        DROP TYPE IF EXISTS severity;
        DROP TYPE IF EXISTS confidence_tier;
        DROP TYPE IF EXISTS finding_source;
        DROP TYPE IF EXISTS detection_mode;
        DROP TYPE IF EXISTS finding_category;
        DROP TYPE IF EXISTS finding_status;
        DROP TYPE IF EXISTS llm_verdict;
        DROP TYPE IF EXISTS artifact_type;
        DROP TYPE IF EXISTS execution_outcome;
        DROP TYPE IF EXISTS mutation_run_status;
        DROP TYPE IF EXISTS mutant_status;
        DROP TYPE IF EXISTS webhook_status;
        DROP TYPE IF EXISTS audit_actor_type;
        DROP TYPE IF EXISTS llm_purpose;
        DROP TYPE IF EXISTS llm_call_status;
    """)
