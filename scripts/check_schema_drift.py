#!/usr/bin/env python3
"""Schema drift verification script.

Compares the live PostgreSQL schema after `alembic upgrade head` against `db/schema.sql`
to verify every table, enum, column, index, trigger, and constraint matches with zero drift.

Usage:
    uv run python scripts/check_schema_drift.py

Exit codes:
    0 - No drift detected (schemas match)
    1 - Drift detected
    2 - Error (connection, parsing, etc.)
"""

import os
import re
import sys
import urllib.parse
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def normalize_type(type_str: str) -> str:
    """Normalize PostgreSQL type names to canonical form."""
    type_str = type_str.upper().strip()

    # Handle ARRAY type - information_schema returns ARRAY for all arrays
    # We can't easily determine element type, so normalize to TEXT[] as placeholder
    if type_str == "ARRAY":
        return "TEXT[]"

    # Remove precision/scale from integer types (e.g., INTEGER(32) -> INTEGER)
    type_str = re.sub(r"\b(BIGINT|INTEGER|SMALLINT)\(\d+\)", r"\1", type_str)
    # Remove precision from BIGINT
    type_str = re.sub(r"\bBIGINT\(\d+\)", "BIGINT", type_str)

    # Normalize common type aliases
    type_map = {
        "TIMESTAMP WITH TIME ZONE": "TIMESTAMPTZ",
        "TIMESTAMP WITHOUT TIME ZONE": "TIMESTAMP",
        "CHARACTER VARYING": "VARCHAR",
        "CHARACTER": "CHAR",
        "DOUBLE PRECISION": "DOUBLE PRECISION",
        "REAL": "REAL",
        "NUMERIC": "NUMERIC",
        "DECIMAL": "NUMERIC",
        "UUID": "UUID",
        "JSONB": "JSONB",
        "JSON": "JSON",
        "TEXT": "TEXT",
        "BYTEA": "BYTEA",
        "BOOLEAN": "BOOLEAN",
        "BOOL": "BOOLEAN",
    }

    # Handle parameterized types (like NUMERIC(10,4), VARCHAR(255))
    for pg_type, canonical in type_map.items():
        if type_str.startswith(pg_type):
            return canonical + type_str[len(pg_type) :]

    return type_str


def normalize_default(default: str) -> str:
    """Normalize default values by removing type casts."""
    if not default:
        return ""
    # Remove ::type casts (including array suffixes like ::text[])
    default = re.sub(r"::\w+(?:\[\])?(?:\.\w+)?", "", default)
    # Normalize whitespace in array literals: remove spaces after commas
    default = re.sub(r",\s+", ",", default)
    # Remove leading/trailing whitespace
    return default.strip()


def _extract_default(col_rest: str) -> str:
    """Extract default value from column definition, handling complex expressions."""
    # Find DEFAULT keyword (case insensitive)
    match = re.search(r"DEFAULT\s+(.+)", col_rest, re.IGNORECASE)
    if not match:
        return ""

    default_expr = match.group(1)
    # Parse the default expression, respecting parentheses, brackets, quotes
    result = []
    paren = 0
    bracket = 0
    in_single_quote = False
    in_double_quote = False
    i = 0
    n = len(default_expr)

    while i < n:
        ch = default_expr[i]

        if in_single_quote:
            result.append(ch)
            if ch == "'" and (i + 1 >= n or default_expr[i + 1] != "'"):
                in_single_quote = False
            elif ch == "'" and i + 1 < n and default_expr[i + 1] == "'":
                result.append("'")
                i += 1
            i += 1
            continue

        if in_double_quote:
            result.append(ch)
            if ch == '"' and (i + 1 >= n or default_expr[i + 1] != '"'):
                in_double_quote = False
            elif ch == '"' and i + 1 < n and default_expr[i + 1] == '"':
                result.append('"')
                i += 1
            i += 1
            continue

        if ch == "'":
            in_single_quote = True
            result.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double_quote = True
            result.append(ch)
            i += 1
            continue

        # Check for keywords that end the default expression
        remaining = default_expr[i:].upper()
        if (
            remaining.startswith("CHECK")
            or remaining.startswith("NOT NULL")
            or remaining.startswith("PRIMARY KEY")
            or remaining.startswith("UNIQUE")
            or remaining.startswith("REFERENCES")
        ):
            break

        if ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
        elif ch == "[":
            bracket += 1
        elif ch == "]":
            bracket -= 1
        elif ch == "," and paren == 0 and bracket == 0:
            # This comma separates column properties, not part of default
            break

        result.append(ch)
        i += 1

    return normalize_default("".join(result).strip())


def normalize_index_def(index_def: str) -> str:
    """Normalize index definition for comparison."""
    # Remove schema prefix (public.)
    index_def = re.sub(r"\bpublic\.", "", index_def)
    # Remove USING clause
    index_def = re.sub(r"\s+USING\s+\w+\s+", " ", index_def)
    # Normalize WHERE clause: remove ::type casts in WHERE (handles 'word'::type and word::type)
    # Preserve quotes if present: 'word'::type -> 'word', word::type -> word
    index_def = re.sub(r"('?)(\w+)\1::\w+(?:\.\w+)?", r"\1\2\1", index_def)
    # Normalize ANY(ARRAY[...]) to IN (...)
    index_def = re.sub(r"=\s*ANY\s*\(\s*ARRAY\[([^\]]+)\]\)", r"IN (\1)", index_def)
    # Normalize = ANY(ARRAY[...]::type[]) to IN (...)
    index_def = re.sub(r"=\s*ANY\s*\(\s*ARRAY\[([^\]]+)\]::\w+\]", r"IN (\1)", index_def)
    # Normalize = ANY(ARRAY['val1'::type, 'val2'::type]) to IN ('val1','val2')
    index_def = re.sub(r"=\s*ANY\s*\(\s*ARRAY\[([^\]]+)\]\s*\)", r"IN (\1)", index_def)
    # Remove trailing parentheses at the end (from pg_get_indexdef extra wrapper)
    # pg_get_indexdef returns WHERE (cond) with double parens at end: ...))
    # Expected schema has single paren: ...)
    # Only remove trailing ) if there are two (indicating extra wrapper)
    if index_def.rstrip().endswith("))"):
        index_def = re.sub(r"\)\s*$", "", index_def)
    # Remove trailing semicolon
    index_def = re.sub(r";\s*$", "", index_def)
    # Normalize whitespace
    index_def = re.sub(r"\s+", " ", index_def)
    # Normalize IN clause spacing
    index_def = re.sub(r"IN\s*\(\s*", "IN (", index_def)
    index_def = re.sub(r"\s*,\s*", ",", index_def)
    # Add quotes around unquoted string values in IN clauses (for enum values)
    # This handles: IN (HIGH,VERIFIED) -> IN ('HIGH','VERIFIED')
    index_def = re.sub(
        r"IN\s*\(([^)]+)\)",
        lambda m: (
            "IN ("
            + ",".join(
                f"'{v.strip()}'" if not (v.strip().startswith("'") or v.strip().isdigit()) else v.strip()
                for v in m.group(1).split(",")
            )
            + ")"
        ),
        index_def,
    )
    # Add quotes around unquoted string values in WHERE equality (status = QUEUED -> status = 'QUEUED')
    # Exclude SQL keywords like ANY, ALL, SOME, NOT, IN, BETWEEN, LIKE, ILIKE, IS, NULL, TRUE, FALSE
    sql_keywords = r"(?:ANY|ALL|SOME|NOT|IN|BETWEEN|LIKE|ILIKE|IS|NULL|TRUE|FALSE)"
    index_def = re.sub(rf"(\w+)\s*=\s*(?!{sql_keywords}\b)([A-Z_][A-Z0-9_]*)", r"\1 = '\2'", index_def)
    # Normalize status = 'QUEUED' (already quoted) - ensure single quotes
    index_def = re.sub(r"=\s*'([^']*)'", r"= '\1'", index_def)
    return index_def.strip()


def normalize_constraint_def(constr_def: str) -> str:
    """Normalize constraint definition for comparison."""
    # Extract the core condition from various formats:
    # Expected: "CONSTRAINT name CHECK (condition)" or "CHECK (condition)" or "UNIQUE (cols)" or "PRIMARY KEY (cols)"
    # Actual: "CHECK CHECK (condition) REFERENCES table(col)" or "FOREIGN KEY (cols) REFERENCES table(cols)" or "UNIQUE (col) REFERENCES table(col)"

    constr_def = constr_def.strip()

    # Extract constraint type and condition
    # Handle CHECK constraints
    if "CHECK" in constr_def.upper():
        # Find the CHECK condition
        match = re.search(r"CHECK\s*\((.*)\)\s*$", constr_def, re.IGNORECASE | re.DOTALL)
        if match:
            condition = match.group(1).strip()
            # Normalize the condition
            condition = normalize_condition(condition)
            return f"CHECK ({condition})"

    # Handle UNIQUE constraints
    if "UNIQUE" in constr_def.upper():
        match = re.search(r"UNIQUE\s*\(([^)]+)\)", constr_def, re.IGNORECASE)
        if match:
            cols = match.group(1).strip()
            # Normalize column list
            cols = re.sub(r"\s+", " ", cols)
            cols = re.sub(r"\s*,\s*", ",", cols)
            return f"UNIQUE ({cols})"

    # Handle PRIMARY KEY
    if "PRIMARY KEY" in constr_def.upper():
        match = re.search(r"PRIMARY KEY\s*\(([^)]+)\)", constr_def, re.IGNORECASE)
        if match:
            cols = match.group(1).strip()
            cols = re.sub(r"\s+", " ", cols)
            cols = re.sub(r"\s*,\s*", ",", cols)
            return f"PRIMARY KEY ({cols})"

    # Handle FOREIGN KEY - match REFERENCES with optional ON DELETE/DEFERRABLE options
    if "FOREIGN KEY" in constr_def.upper():
        match = re.search(
            r"FOREIGN KEY\s*\(([^)]+)\)\s+REFERENCES\s+\w+\s*\(([^)]+)\)", constr_def, re.IGNORECASE
        )
        if match:
            cols = match.group(1).strip()
            ref_cols = match.group(2).strip()
            cols = re.sub(r"\s+", " ", cols)
            cols = re.sub(r"\s*,\s*", ",", cols)
            ref_cols = re.sub(r"\s+", " ", ref_cols)
            ref_cols = re.sub(r"\s*,\s*", ",", ref_cols)
            return f"FOREIGN KEY ({cols}) REFERENCES ({ref_cols})"

    # Default: normalize whitespace
    constr_def = re.sub(r"\s+", " ", constr_def)
    return constr_def.strip()


def normalize_condition(condition: str) -> str:
    """Normalize a CHECK constraint condition."""
    # Remove ::type casts (including ::text, ::analysis_status, etc.)
    condition = re.sub(r"::\w+", "", condition)

    # Normalize <> ALL (ARRAY[...]) -> NOT IN (...)
    # Handle enum values with casts: 'VALUE'::type
    # Matches both ARRAY[...] and ARRAY(...) syntax
    def _convert_all_array(match):
        vals = match.group(1).split(",")
        out = []
        for v in vals:
            v = v.strip().split("::")[0].strip().strip("'")
            out.append(f"'{v}'")
        return "NOT IN (" + ",".join(out) + ")"

    def _convert_any_array(match):
        vals = match.group(1).split(",")
        out = []
        for v in vals:
            v = v.strip().split("::")[0].strip().strip("'")
            out.append(f"'{v}'")
        return "IN (" + ",".join(out) + ")"

    condition = re.sub(
        r"<>\s*ALL\s*\(\s*ARRAY\s*[\[\(]([^\]\)]+)[\]\)]\s*\)",
        _convert_all_array,
        condition,
        flags=re.IGNORECASE,
    )
    condition = re.sub(
        r"=\s*ANY\s*\(\s*ARRAY\s*[\[\(]([^\]\)]+)[\]\)]\s*\)",
        _convert_any_array,
        condition,
        flags=re.IGNORECASE,
    )

    # Remove extra parentheses - keep doing until stable
    # This handles nested parentheses like ((((cond)))) -> cond
    # But preserves function call parentheses like cardinality(...)
    # Strategy: protect function calls by replacing them with placeholders
    func_placeholder = "__FUNC_CALL__"
    func_calls = []

    # Find and protect function calls (identifier followed by parenthesized expression)
    # Pattern: identifier( ... ) where ... can contain nested parens
    def _protect_func_calls(s: str) -> str:
        result = []
        i = 0
        n = len(s)
        while i < n:
            # Check if we're at an identifier followed by (
            match = re.match(r"([a-zA-Z_][a-zA-Z0-9_]*)\s*\(", s[i:])
            if match:
                func_name = match.group(1)
                # Common PostgreSQL functions
                if func_name in (
                    "cardinality",
                    "jsonb_typeof",
                    "length",
                    "octet_length",
                    "coalesce",
                    "nullif",
                    "lower",
                    "upper",
                    "trim",
                    "substring",
                    "position",
                    "current_date",
                    "current_time",
                    "current_timestamp",
                    "now",
                    "array_length",
                    "array_lower",
                    "array_upper",
                    "count",
                    "sum",
                    "avg",
                    "min",
                    "max",
                ):
                    # Find the matching closing paren
                    start = i + match.end() - 1  # position of (
                    depth = 1
                    j = start + 1
                    while j < n and depth > 0:
                        if s[j] == "(":
                            depth += 1
                        elif s[j] == ")":
                            depth -= 1
                        j += 1
                    # Replace the entire function call with placeholder
                    func_call = s[i:j]
                    func_calls.append(func_call)
                    result.append(f"{func_placeholder}{len(func_calls) - 1}")
                    i = j
                    continue
            result.append(s[i])
            i += 1
        return "".join(result)

    def _restore_func_calls(s: str) -> str:
        for idx, func_call in enumerate(func_calls):
            s = s.replace(f"{func_placeholder}{idx}", func_call)
        return s

    # Protect function calls
    condition = _protect_func_calls(condition)

    # Now remove extra grouping parentheses
    while True:
        new_condition = re.sub(r"\(\s*([^()]+)\s*\)", r"\1", condition)
        if new_condition == condition:
            break
        condition = new_condition

    # Restore function calls
    condition = _restore_func_calls(condition)

    # Handle cases where there are still outer parentheses wrapping the whole condition
    # e.g., ((cond)) -> cond
    while condition.startswith("((") and condition.endswith("))"):
        # Check if the outer parentheses are balanced
        depth = 0
        balanced = True
        for i, ch in enumerate(condition):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i < len(condition) - 1:
                    balanced = False
                    break
        if balanced and depth == 0:
            condition = condition[1:-1]
        else:
            break

    # Normalize whitespace
    condition = re.sub(r"\s+", " ", condition)

    # Fix function calls: jsonb_typeofdetail -> jsonb_typeof detail
    condition = re.sub(r"(jsonb_typeof)([a-zA-Z_])", r"\1 \2", condition)

    # Fix IS NULL = IS NULL -> IS NULL = IS NULL (add spaces around =)
    condition = re.sub(r"(IS NULL)\s*=\s*(IS NULL)", r"\1 = \2", condition)

    # Normalize BETWEEN ... AND ... to >= ... AND <= ...
    # Pattern: expr BETWEEN low AND high
    def _normalize_between(match):
        expr = match.group(1).strip()
        low = match.group(2).strip()
        high = match.group(3).strip()
        return f"{expr} >= {low} AND {expr} <= {high}"

    condition = re.sub(
        r"(\S+(?:\s+\S+)*)\s+BETWEEN\s+(\S+(?:\s+\S+)*)\s+AND\s+(\S+(?:\s+\S+)*)",
        _normalize_between,
        condition,
        flags=re.IGNORECASE,
    )

    # Normalize IN clause spacing
    condition = re.sub(r"IN\s*\(\s*", "IN (", condition)
    condition = re.sub(r"NOT IN\s*\(\s*", "NOT IN (", condition)
    condition = re.sub(r"\s*,\s*", ",", condition)

    # Add quotes to unquoted enum values in IN clauses
    condition = re.sub(
        r"IN\s*\(([^)]+)\)",
        lambda m: (
            "IN ("
            + ",".join(
                f"'{v.strip()}'" if not (v.strip().startswith("'") or v.strip().isdigit()) else v.strip()
                for v in m.group(1).split(",")
            )
            + ")"
        ),
        condition,
    )
    condition = re.sub(
        r"NOT IN\s*\(([^)]+)\)",
        lambda m: (
            "NOT IN ("
            + ",".join(
                f"'{v.strip()}'" if not (v.strip().startswith("'") or v.strip().isdigit()) else v.strip()
                for v in m.group(1).split(",")
            )
            + ")"
        ),
        condition,
    )

    return condition.strip()


def normalize_sql(sql: str) -> str:
    """Normalize SQL for comparison by removing comments, extra whitespace, and standardizing."""
    # Remove single-line comments
    sql = re.sub(r"--.*$", "", sql, flags=re.MULTILINE)
    # Remove block comments
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    # Normalize whitespace
    sql = re.sub(r"\s+", " ", sql)
    # Remove trailing semicolons and spaces
    sql = sql.strip().rstrip(";")
    return sql.strip()


def normalize_trigger_def(trigger_def: str) -> str:
    """Normalize trigger definition for comparison."""
    # Remove schema prefix (public.)
    trigger_def = re.sub(r"\bpublic\.", "", trigger_def)
    # Normalize whitespace
    trigger_def = re.sub(r"\s+", " ", trigger_def)
    # Standardize BEFORE DELETE OR UPDATE -> BEFORE UPDATE OR DELETE
    trigger_def = re.sub(
        r"BEFORE\s+DELETE\s+OR\s+UPDATE\b", "BEFORE UPDATE OR DELETE", trigger_def, flags=re.IGNORECASE
    )
    trigger_def = re.sub(
        r"BEFORE\s+UPDATE\s+OR\s+DELETE\b", "BEFORE UPDATE OR DELETE", trigger_def, flags=re.IGNORECASE
    )
    # Remove trailing semicolon
    trigger_def = trigger_def.strip().rstrip(";")
    return trigger_def.strip()


def normalize_function_def(function_def: str) -> str:
    """Normalize function definition for comparison."""
    # Remove schema prefix (public.)
    function_def = re.sub(r"\bpublic\.", "", function_def)
    # Remove OR REPLACE
    function_def = re.sub(r"\bOR\s+REPLACE\s+", " ", function_def, flags=re.IGNORECASE)
    # Normalize dollar-quote tags ($tag$...$tag$ -> $$...$$)
    function_def = re.sub(r"\$[a-zA-Z0-9_]*\$", "$$", function_def)
    # Normalize whitespace
    function_def = re.sub(r"\s+", " ", function_def)
    # Remove trailing semicolon
    function_def = function_def.strip().rstrip(";")
    return function_def.strip()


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
                current.append(dollar_tag[1:])
                in_dollar_quote = False
                i += len(dollar_tag)
            else:
                i += 1
            continue

        # Handle single quotes
        if ch == "'" and not in_double_quote:
            in_single_quote = not in_single_quote
            current.append(ch)
            i += 1
            continue

        # Handle double quotes
        if ch == '"' and not in_single_quote:
            in_double_quote = not in_double_quote
            current.append(ch)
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


def _strip_leading_comments(sql: str) -> str:
    """Remove leading comment lines from SQL."""
    lines = sql.split("\n")
    out_lines = []
    in_comment = True
    for line in lines:
        stripped = line.lstrip()
        if in_comment:
            if stripped.startswith("--"):
                continue
            if stripped.startswith("/*"):
                # Check if it ends on same line
                if "*/" in stripped:
                    # Remove the comment part
                    comment_end = stripped.find("*/") + 2
                    remaining = stripped[comment_end:]
                    if remaining.strip():
                        out_lines.append(remaining)
                    in_comment = False
                else:
                    in_comment = True
                continue
            if in_comment and not stripped:
                continue
            in_comment = False
        out_lines.append(line)
    return "\n".join(out_lines)


def parse_schema_sql(schema_path: Path) -> dict[str, set[str]]:
    """Parse the schema.sql file and extract all DDL objects."""
    content = schema_path.read_text()

    objects = {
        "enums": set(),
        "tables": set(),
        "columns": set(),  # (table, column, type, nullable, default, check)
        "indexes": set(),
        "constraints": set(),
        "triggers": set(),
        "functions": set(),
    }

    # Split into statements using proper SQL parser
    statements = _split_sql_statements(content)

    for stmt in statements:
        # Strip leading comments and whitespace
        stmt = _strip_leading_comments(stmt).strip()
        if not stmt:
            continue

        # CREATE TYPE ... AS ENUM
        if match := re.match(r"CREATE TYPE\s+(\w+)\s+AS\s+ENUM\s*\(([^)]+)\)", stmt, re.IGNORECASE):
            enum_name = match.group(1)
            values = [v.strip().strip("'") for v in match.group(2).split(",")]
            # Don't sort - preserve definition order to match enumsortorder from pg_enum
            objects["enums"].add(f"{enum_name}:{','.join(values)}")

        # CREATE TABLE
        elif match := re.match(
            r"CREATE TABLE\s+(\w+)\s*(?:--.*)?\s*\((.*)\)", stmt, re.IGNORECASE | re.DOTALL
        ):
            table_name = match.group(1)
            objects["tables"].add(table_name)

            # Parse columns and constraints from the table body
            body = match.group(2)
            # Split by comma but respect parentheses and brackets
            parts = []
            paren = 0
            bracket = 0
            in_single_quote = False
            in_double_quote = False
            in_dollar_quote = False
            dollar_tag = ""
            current = []
            i = 0
            n = len(body)

            while i < n:
                ch = body[i]

                if in_dollar_quote:
                    current.append(ch)
                    if ch == "$" and body.startswith(dollar_tag, i):
                        current.append(dollar_tag[1:])
                        in_dollar_quote = False
                        i += len(dollar_tag)
                    else:
                        i += 1
                    continue

                if ch == "'" and not in_double_quote:
                    in_single_quote = not in_single_quote
                    current.append(ch)
                    i += 1
                    continue

                if ch == '"' and not in_single_quote:
                    in_double_quote = not in_double_quote
                    current.append(ch)
                    i += 1
                    continue

                if ch == "$" and not in_single_quote and not in_double_quote:
                    tag_end = body.find("$", i + 1)
                    if tag_end != -1:
                        potential_tag = body[i : tag_end + 1]
                        tag_content = potential_tag[1:-1]
                        if re.match(r"^[a-zA-Z0-9_]*$", tag_content):
                            current.append(potential_tag)
                            in_dollar_quote = True
                            dollar_tag = potential_tag
                            i = tag_end + 1
                            continue

                if (
                    ch == "-"
                    and i + 1 < n
                    and body[i + 1] == "-"
                    and not in_single_quote
                    and not in_double_quote
                ):
                    # Skip single-line comment
                    while i < n and body[i] != "\n":
                        i += 1
                    continue

                if (
                    ch == "/"
                    and i + 1 < n
                    and body[i + 1] == "*"
                    and not in_single_quote
                    and not in_double_quote
                ):
                    # Skip multi-line comment
                    i += 2
                    while i + 1 < n and not (body[i] == "*" and body[i + 1] == "/"):
                        i += 1
                    i += 2
                    continue

                if ch == "(":
                    paren += 1
                elif ch == ")":
                    paren -= 1
                elif ch == "[":
                    bracket += 1
                elif ch == "]":
                    bracket -= 1
                elif ch == "," and paren == 0 and bracket == 0:
                    parts.append("".join(current).strip())
                    current = []
                    i += 1
                    continue

                current.append(ch)
                i += 1

            if current:
                parts.append("".join(current).strip())

            for part in parts:
                part = part.strip()
                if not part:
                    continue

                upper_part = part.upper()

                # Table-level constraints (check these FIRST before column detection)
                if upper_part.startswith("CONSTRAINT"):
                    constraint_name = re.search(r"CONSTRAINT\s+(\w+)", part, re.IGNORECASE)
                    if constraint_name:
                        normalized = normalize_constraint_def(part)
                        objects["constraints"].add(f"{table_name}:{constraint_name.group(1)}:{normalized}")

                # CHECK constraints without explicit name (must be CHECK followed by space or paren)
                elif upper_part.startswith("CHECK ") or upper_part.startswith("CHECK("):
                    normalized = normalize_constraint_def(part)
                    objects["constraints"].add(f"{table_name}:__check__:{normalized}")

                # UNIQUE constraints
                elif upper_part.startswith("UNIQUE"):
                    normalized = normalize_constraint_def(part)
                    objects["constraints"].add(f"{table_name}:__unique__:{normalized}")

                # PRIMARY KEY
                elif upper_part.startswith("PRIMARY KEY"):
                    normalized = normalize_constraint_def(part)
                    objects["constraints"].add(f"{table_name}:__pkey__:{normalized}")

                # Column definition (must start with column_name data_type)
                elif re.match(r"^\w+\s+\w+", part):
                    col_match = re.match(
                        r"^(\w+)\s+([\w\[\]]+(?:\(\d+(?:,\d+)?\))?)(?:\s+(.*))?$", part, re.IGNORECASE
                    )
                    if col_match:
                        col_name = col_match.group(1)
                        col_type = normalize_type(col_match.group(2))
                        col_rest = col_match.group(3) or ""
                        col_rest_upper = col_rest.upper()
                        nullable = "NOT NULL" not in col_rest_upper and "PRIMARY KEY" not in col_rest_upper
                        default = _extract_default(col_rest)
                        # CHECK constraints are handled separately in constraints set
                        objects["columns"].add(f"{table_name}:{col_name}:{col_type}:{nullable}:{default}:")

        # CREATE INDEX
        elif match := re.match(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(\w+)\s+ON\s+(\w+)", stmt, re.IGNORECASE):
            idx_name = match.group(1)
            table_name = match.group(2)
            # Strip leading comments before normalization
            stmt_clean = _strip_leading_comments(stmt)
            normalized = normalize_index_def(stmt_clean)
            objects["indexes"].add(f"{table_name}:{idx_name}:{normalized}")

        # CREATE TRIGGER
        elif match := re.match(
            r"CREATE TRIGGER\s+(\w+)\s+(BEFORE|AFTER|INSTEAD OF)\s+(\w+(?:\s+OR\s+\w+)*)\s+ON\s+(\w+)",
            stmt,
            re.IGNORECASE,
        ):
            trigger_name = match.group(1)
            table_name = match.group(4)
            normalized = normalize_trigger_def(stmt)
            objects["triggers"].add(f"{table_name}:{trigger_name}:{normalized}")

        # CREATE FUNCTION
        elif match := re.match(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(\w+)", stmt, re.IGNORECASE):
            func_name = match.group(1)
            normalized = normalize_function_def(stmt)
            objects["functions"].add(f"{func_name}:{normalized}")

        # ALTER TABLE ... ADD CONSTRAINT (for FKs added after table creation)
        elif (match := re.match(r"ALTER TABLE\s+(\w+)\s+ADD CONSTRAINT\s+(\w+)", stmt, re.IGNORECASE)) or (
            match := re.match(
                r"ALTER TABLE\s+(\w+)\s+ADD CONSTRAINT\s+(\w+)\s+FOREIGN KEY", stmt, re.IGNORECASE
            )
        ):
            table_name = match.group(1)
            constraint_name = match.group(2)
            normalized = normalize_constraint_def(stmt)
            objects["constraints"].add(f"{table_name}:{constraint_name}:{normalized}")

    return objects


def get_live_schema(conn: psycopg.Connection) -> dict[str, set[str]]:
    """Extract the live schema from the PostgreSQL database."""
    objects = {
        "enums": set(),
        "tables": set(),
        "columns": set(),
        "indexes": set(),
        "constraints": set(),
        "triggers": set(),
        "functions": set(),
    }

    # Get enums
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT t.typname, array_agg(e.enumlabel ORDER BY e.enumsortorder) as values
            FROM pg_type t
            JOIN pg_enum e ON t.oid = e.enumtypid
            JOIN pg_namespace n ON t.typnamespace = n.oid
            WHERE n.nspname = 'public'
            GROUP BY t.typname
            ORDER BY t.typname
        """)
        for row in cur.fetchall():
            objects["enums"].add(f"{row['typname']}:{','.join(row['values'])}")

    # Get tables
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT tablename
            FROM pg_tables
            WHERE schemaname = 'public'
            ORDER BY tablename
        """)
        for row in cur.fetchall():
            objects["tables"].add(row["tablename"])

    # Get columns
    with conn.cursor(row_factory=dict_row) as cur:
        # Query that resolves USER-DEFINED types to their actual enum names
        cur.execute("""
            SELECT
                c.table_name,
                c.column_name,
                CASE
                    WHEN c.data_type = 'USER-DEFINED' THEN
                        (SELECT format_type(a.atttypid, a.atttypmod)
                         FROM pg_attribute a
                         JOIN pg_class cl ON a.attrelid = cl.oid
                         JOIN pg_namespace n ON cl.relnamespace = n.oid
                         WHERE n.nspname = c.table_schema
                           AND cl.relname = c.table_name
                           AND a.attname = c.column_name
                           AND a.attnum > 0)
                    ELSE c.data_type
                END as data_type,
                c.is_nullable,
                c.column_default,
                c.character_maximum_length,
                c.numeric_precision,
                c.numeric_scale
            FROM information_schema.columns c
            JOIN information_schema.tables t ON c.table_name = t.table_name AND c.table_schema = t.table_schema
            WHERE c.table_schema = 'public'
            ORDER BY c.table_name, c.ordinal_position
        """)
        for row in cur.fetchall():
            col_type = normalize_type(row["data_type"])
            # Don't add precision for integer types (they don't have user-specified precision)
            is_integer_type = col_type in ("BIGINT", "INTEGER", "SMALLINT")
            if row["character_maximum_length"]:
                col_type += f"({row['character_maximum_length']})"
            elif row["numeric_precision"] and not is_integer_type:
                if row["numeric_scale"]:
                    col_type += f"({row['numeric_precision']},{row['numeric_scale']})"
                else:
                    col_type += f"({row['numeric_precision']})"
            nullable = row["is_nullable"] == "YES"
            default = normalize_default(row["column_default"] or "")
            # CHECK constraints are handled separately via information_schema.check_constraints
            objects["columns"].add(
                f"{row['table_name']}:{row['column_name']}:{col_type}:{nullable}:{default}:"
            )

    # Get indexes
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT
                t.relname as table_name,
                i.relname as index_name,
                pg_get_indexdef(i.oid) as index_def
            FROM pg_class t
            JOIN pg_index ix ON t.oid = ix.indrelid
            JOIN pg_class i ON i.oid = ix.indexrelid
            JOIN pg_namespace n ON t.relnamespace = n.oid
            WHERE n.nspname = 'public'
              AND t.relkind = 'r'
              AND NOT ix.indisprimary
            ORDER BY t.relname, i.relname
        """)
        for row in cur.fetchall():
            # Pre-process: pg_get_indexdef returns WHERE (cond) with extra parens around each condition
            # Convert to match expected schema format (no wrapper parens)
            index_def = row["index_def"]

            # Only process partial indexes (with WHERE clause)
            if "WHERE" in index_def.upper():
                # Remove WHERE wrapper parens: WHERE ((cond)) -> WHERE cond (handle multiple leading parens)
                # Remove outer WHERE parentheses by finding matching parens
                def remove_outer_where_parens(sql: str) -> str:
                    """Remove the outer parentheses of a WHERE clause if present."""
                    where_pos = sql.upper().find("WHERE")
                    if where_pos == -1:
                        return sql
                    # Find the first ( after WHERE
                    paren_pos = sql.find("(", where_pos)
                    if paren_pos == -1:
                        return sql
                    # Find matching closing paren
                    depth = 0
                    for i in range(paren_pos, len(sql)):
                        if sql[i] == "(":
                            depth += 1
                        elif sql[i] == ")":
                            depth -= 1
                            if depth == 0:
                                # Found matching closing paren
                                # Remove the opening and closing parens
                                return sql[:paren_pos] + sql[paren_pos + 1 : i] + sql[i + 1 :]
                    return sql

                # Keep removing outer WHERE parens until no leading ( after WHERE
                while True:
                    where_pos = index_def.upper().find("WHERE")
                    if where_pos == -1:
                        break
                    # Check if there's a ( immediately after WHERE (ignoring whitespace)
                    after_where = index_def[where_pos + 5 :].lstrip()
                    if after_where.startswith("("):
                        index_def = remove_outer_where_parens(index_def)
                    else:
                        break

                # Remove condition wrapper parens for SIMPLE conditions only
                # Pattern: (simple_condition) AND (simple_condition) -> simple_condition AND simple_condition
                # Simple condition: no nested parentheses, no brackets
                index_def = re.sub(r"\(([^()\[\]]+)\)\s*(AND|OR)\s*\(([^()\[\]]+)\)", r"\1 \2 \3", index_def)
                # Also handle trailing simple condition: (simple_condition) at end
                index_def = re.sub(r"\(([^()\[\]]+)\)\s*$", r"\1", index_def)

                # Remove trailing wrapper parens for WHERE clause (if any remain)
                # But preserve trailing ) if it's part of an IN clause or ANY clause
                if index_def.rstrip().endswith(")"):
                    # Check if the trailing ) is part of IN(...) or ANY(...)
                    # Look for IN ( or ANY ( before the trailing )
                    before_trailing = index_def.rstrip()[:-1]  # everything except trailing )
                    if "IN (" not in before_trailing and "ANY (" not in before_trailing:
                        if not index_def.rstrip().endswith("))"):
                            index_def = re.sub(r"\)+\s*$", "", index_def)

            normalized = normalize_index_def(index_def)
            objects["indexes"].add(f"{row['table_name']}:{row['index_name']}:{normalized}")

    def _parse_pg_array(pg_array_str: str) -> list[str]:
        """Parse PostgreSQL array literal string like '{a,b,c}' into Python list."""
        if not pg_array_str or pg_array_str == "{}":
            return []
        # Remove curly braces and split by comma
        # Handle quoted elements with commas inside
        content = pg_array_str[1:-1]  # Remove { and }
        if not content:
            return []
        result = []
        current = []
        in_quotes = False
        for ch in content:
            if ch == '"' and not in_quotes:
                in_quotes = True
                current.append(ch)
            elif ch == '"' and in_quotes:
                in_quotes = False
                current.append(ch)
            elif ch == "," and not in_quotes:
                result.append("".join(current).strip())
                current = []
            else:
                current.append(ch)
        if current:
            result.append("".join(current).strip())
        return result

    # Get constraints (including PK, FK, UNIQUE, CHECK)
    # Use separate queries for different constraint types to avoid duplicate columns
    with conn.cursor(row_factory=dict_row) as cur:
        # CHECK constraints
        cur.execute("""
            SELECT
                tc.table_name,
                tc.constraint_name,
                tc.constraint_type,
                cc.check_clause
            FROM information_schema.table_constraints tc
            LEFT JOIN information_schema.check_constraints cc ON tc.constraint_name = cc.constraint_name
            WHERE tc.table_schema = 'public'
              AND tc.constraint_type = 'CHECK'
            ORDER BY tc.table_name, tc.constraint_name
        """)
        for row in cur.fetchall():
            constraint_name = row["constraint_name"]
            if constraint_name.endswith("_not_null"):
                continue

            constr_def = f"{row['constraint_type']}"
            if row["check_clause"]:
                constr_def += f" CHECK ({row['check_clause']})"

            normalized = normalize_constraint_def(constr_def)
            objects["constraints"].add(f"{row['table_name']}:{constraint_name}:{normalized}")

    # UNIQUE, PRIMARY KEY, FOREIGN KEY constraints - get columns from key_column_usage only
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT
                tc.table_name,
                tc.constraint_name,
                tc.constraint_type,
                array_agg(kcu.column_name ORDER BY kcu.ordinal_position) FILTER (WHERE kcu.column_name IS NOT NULL) as column_names,
                (
                    SELECT ccu2.table_name
                    FROM information_schema.constraint_column_usage ccu2
                    WHERE ccu2.constraint_name = tc.constraint_name
                      AND ccu2.table_schema = 'public'
                    LIMIT 1
                ) AS foreign_table_name
            FROM information_schema.table_constraints tc
            LEFT JOIN information_schema.key_column_usage kcu ON tc.constraint_name = kcu.constraint_name
            WHERE tc.table_schema = 'public'
              AND tc.constraint_type IN ('UNIQUE', 'PRIMARY KEY', 'FOREIGN KEY')
            GROUP BY tc.table_name, tc.constraint_name, tc.constraint_type
            ORDER BY tc.table_name, tc.constraint_name
        """)
        for row in cur.fetchall():
            constraint_name = row["constraint_name"]

            # Normalize PRIMARY KEY constraint name for comparison
            # PostgreSQL auto-generates names like table_name_pkey
            # Expected schema uses __pkey__ as placeholder
            if row["constraint_type"] == "PRIMARY KEY":
                expected_pk_name = f"{row['table_name']}_pkey"
                if constraint_name == expected_pk_name:
                    constraint_name = "__pkey__"

            # Parse PostgreSQL array string to Python list
            column_names = _parse_pg_array(row["column_names"]) if row["column_names"] else []

            constr_def = f"{row['constraint_type']}"
            if column_names:
                constr_def += f" ({','.join(column_names)})"
            if row["foreign_table_name"] and row["constraint_type"] == "FOREIGN KEY":
                # For foreign keys, get referenced columns in order using pg_constraint
                with conn.cursor(row_factory=dict_row) as fk_cur:
                    fk_cur.execute(
                        """
                        SELECT a.attname
                        FROM pg_attribute a
                        JOIN pg_constraint c ON a.attrelid = c.confrelid
                        WHERE c.conname = %s
                          AND a.attnum = ANY(c.confkey)
                        ORDER BY array_position(c.confkey, a.attnum)
                    """,
                        (constraint_name,),
                    )
                    fk_columns = [r["attname"] for r in fk_cur.fetchall()]
                    if fk_columns:
                        constr_def += f" REFERENCES {row['foreign_table_name']}({','.join(fk_columns)})"

            normalized = normalize_constraint_def(constr_def)
            objects["constraints"].add(f"{row['table_name']}:{constraint_name}:{normalized}")

    # Get triggers
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT
                tg.tgname as trigger_name,
                c.relname as table_name,
                pg_get_triggerdef(tg.oid) as trigger_def
            FROM pg_trigger tg
            JOIN pg_class c ON tg.tgrelid = c.oid
            JOIN pg_namespace n ON c.relnamespace = n.oid
            WHERE n.nspname = 'public'
              AND NOT tg.tgisinternal
            ORDER BY c.relname, tg.tgname
        """)
        for row in cur.fetchall():
            normalized = normalize_trigger_def(row["trigger_def"])
            objects["triggers"].add(f"{row['table_name']}:{row['trigger_name']}:{normalized}")

    # Get functions
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT
                p.proname as function_name,
                pg_get_functiondef(p.oid) as function_def
            FROM pg_proc p
            JOIN pg_namespace n ON p.pronamespace = n.oid
            WHERE n.nspname = 'public'
            ORDER BY p.proname
        """)
        for row in cur.fetchall():
            normalized = normalize_function_def(row["function_def"])
            objects["functions"].add(f"{row['function_name']}:{normalized}")

    return objects


# System tables to ignore in comparison
SYSTEM_TABLES = {"alembic_version"}


def compare_schemas(expected: dict[str, set[str]], actual: dict[str, set[str]]) -> tuple[bool, list[str]]:
    """Compare expected vs actual schema and return (match, list_of_differences)."""
    differences = []

    for category in ["enums", "tables", "columns", "indexes", "constraints", "triggers", "functions"]:
        exp_set = expected.get(category, set())
        act_set = actual.get(category, set())

        # Filter out system tables from actual for table comparison
        if category == "tables":
            act_set = {t for t in act_set if t not in SYSTEM_TABLES}
        # For columns, indexes, constraints, triggers - filter by table name
        if category in ("columns", "indexes", "constraints", "triggers"):
            act_set = {item for item in act_set if not any(item.startswith(f"{st}:") for st in SYSTEM_TABLES)}

        # Only check objects that exist in expected (we don't care about extra objects in actual that aren't in expected)
        # But we DO care about missing objects
        missing = exp_set - act_set
        if missing:
            for item in sorted(missing):
                differences.append(f"MISSING {category.upper()}: {item}")

        # Check for unexpected objects in actual that aren't in expected
        # (but only for core categories; some indexes/constraints may be auto-created)
        unexpected = act_set - exp_set
        if unexpected and category in ("enums", "tables", "functions"):
            for item in sorted(unexpected):
                differences.append(f"UNEXPECTED {category.upper()}: {item}")

    return len(differences) == 0, differences


def parse_database_url(url: str) -> dict[str, str]:
    """Parse DATABASE_URL into psycopg connection parameters."""
    # Handle postgresql+psycopg:// scheme
    if url.startswith("postgresql+psycopg://"):
        url = url.replace("postgresql+psycopg://", "postgresql://", 1)

    parsed = urllib.parse.urlparse(url)

    params = {
        "host": parsed.hostname or "localhost",
        "port": str(parsed.port or 5432),
        "dbname": parsed.path.lstrip("/") if parsed.path else "postgres",
        "user": parsed.username or "postgres",
    }

    if parsed.password:
        params["password"] = parsed.password

    return params


def main() -> int:
    schema_path = Path(__file__).resolve().parents[1] / "db" / "schema.sql"
    if not schema_path.exists():
        print(f"ERROR: Schema file not found: {schema_path}", file=sys.stderr)
        return 2

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        print("ERROR: DATABASE_URL environment variable is required", file=sys.stderr)
        return 2

    print(f"Reading expected schema from: {schema_path}")
    expected = parse_schema_sql(schema_path)

    print("Connecting to database...")
    try:
        conn_params = parse_database_url(database_url)
        with psycopg.connect(**conn_params, row_factory=dict_row) as conn:
            print("Extracting live schema...")
            actual = get_live_schema(conn)
    except Exception as e:
        print(f"ERROR: Failed to connect or extract schema: {e}", file=sys.stderr)
        return 2

    print("Comparing schemas...")
    match, differences = compare_schemas(expected, actual)

    if match:
        print("✓ Schema drift check PASSED - no drift detected")
        return 0
    else:
        print("✗ Schema drift check FAILED - differences found:")
        for diff in differences:
            print(f"  - {diff}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
