"""add_missing_indexes_constraints_triggers

Revision ID: b501cc4b007b
Revises: 0001
Create Date: 2026-11-26 21:42:23.835661

"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "b501cc4b007b"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---------- Missing Indexes (use IF NOT EXISTS) ----------
    # analysis_runs
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_queue ON analysis_runs (next_attempt_at, queued_at)
        WHERE status = 'QUEUED';
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_active_heartbeat ON analysis_runs (heartbeat_at)
        WHERE status IN ('CLONING','TRIAGING','STATIC_SCANNING','GENERATING_TESTS','MUTATION_TESTING','SANDBOX_EXECUTING','SCORING','REPORTING');
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_pr_active ON analysis_runs (pull_request_id)
        WHERE status IN ('QUEUED','CLONING','TRIAGING','STATIC_SCANNING','GENERATING_TESTS','MUTATION_TESTING','SANDBOX_EXECUTING');
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_pr ON analysis_runs (pull_request_id, run_number DESC);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_repo_trend ON analysis_runs (repository_id, finished_at DESC)
        WHERE trust_score IS NOT NULL;
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_org_queued ON analysis_runs (org_id, queued_at DESC);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_daily_cap ON analysis_runs (repository_id, queued_at);
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ux_runs_auto_per_sha ON analysis_runs (pull_request_id, head_sha)
        WHERE trigger_type IN ('WEBHOOK_OPENED','WEBHOOK_SYNCHRONIZE','WEBHOOK_REOPENED','WEBHOOK_READY');
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_runs_risk_profile ON analysis_runs USING gin (risk_profile jsonb_path_ops);
    """)

    # repositories
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_repos_org ON repositories (org_id) WHERE removed_at IS NULL;
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_repos_installation ON repositories (installation_id);
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS ux_repos_fullname_active ON repositories (lower(full_name)) WHERE removed_at IS NULL;
    """)

    # user_sessions
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_sessions_expiry ON user_sessions (expires_at) WHERE revoked_at IS NULL;
    """)

    # evidence_artifacts
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_evidence_finding ON evidence_artifacts (finding_id) WHERE finding_id IS NOT NULL;
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_evidence_retention ON evidence_artifacts (created_at) WHERE purged_at IS NULL;
    """)

    # findings
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_findings_open_verified ON findings (repository_id, created_at DESC)
        WHERE confidence_tier IN ('HIGH','VERIFIED') AND status = 'OPEN';
    """)

    # ---------- Missing Constraints (use DO blocks for IF NOT EXISTS) ----------
    constraints = [
        # analysis_runs
        ("analysis_runs", "uq_run_pr_number", "UNIQUE (pull_request_id, run_number)"),
        (
            "analysis_runs",
            "ck_run_terminal_finished",
            """CHECK (
            status NOT IN ('COMPLETED','PARTIAL_COMPLETED','FAILED','TIMED_OUT','CANCELLED') OR finished_at IS NOT NULL
        )""",
        ),
        (
            "analysis_runs",
            "ck_run_interval",
            """CHECK (
            (trust_score IS NULL AND score_lower IS NULL AND score_upper IS NULL AND confidence_margin IS NULL)
            OR (trust_score IS NOT NULL AND score_lower IS NOT NULL AND score_upper IS NOT NULL AND confidence_margin IS NOT NULL
                AND score_lower <= trust_score AND trust_score <= score_upper)
        )""",
        ),
        ("analysis_runs", "ck_run_lock_pair", "CHECK ((locked_by IS NULL) = (locked_at IS NULL))"),
        (
            "analysis_runs",
            "ck_run_jsonb_obj",
            """CHECK (
            jsonb_typeof(risk_profile) = 'object' AND jsonb_typeof(score_breakdown) = 'object'
            AND jsonb_typeof(checkpoint) = 'object' AND jsonb_typeof(config_snapshot) = 'object'
        )""",
        ),
        # analysis_run_events
        ("analysis_run_events", "ck_event_detail_obj", "CHECK (jsonb_typeof(detail) = 'object')"),
        # audit_logs
        ("audit_logs", "ck_audit_details_obj", "CHECK (jsonb_typeof(details) = 'object')"),
        # evidence_artifacts
        (
            "evidence_artifacts",
            "ck_art_code_required",
            """CHECK (
            artifact_type NOT IN ('GENERATED_TEST','EXPLOIT_PROBE') OR test_code IS NOT NULL OR purged_at IS NOT NULL
        )""",
        ),
        (
            "evidence_artifacts",
            "ck_art_kept_scope",
            "CHECK (kept IS NULL OR artifact_type = 'GENERATED_TEST')",
        ),
        (
            "evidence_artifacts",
            "ck_art_repro",
            """CHECK (
            repro_failures IS NULL OR (repro_runs IS NOT NULL AND repro_failures <= repro_runs)
        )""",
        ),
        (
            "evidence_artifacts",
            "ck_art_json_obj",
            """CHECK (
            jsonb_typeof(kill_stats) = 'object' AND jsonb_typeof(coverage_summary) = 'object'
            AND jsonb_typeof(junit_summary) = 'object'
        )""",
        ),
        # findings
        ("findings", "uq_finding_run_fp", "UNIQUE (analysis_run_id, fingerprint)"),
        ("findings", "ck_finding_lines", "CHECK (line_end >= line_start)"),
        (
            "findings",
            "ck_finding_tier_order",
            "CHECK (confidence_tier >= initial_confidence_tier OR status = 'SUPPRESSED_LLM')",
        ),
        (
            "findings",
            "ck_finding_evidence_required",
            """CHECK (
            confidence_tier NOT IN ('HIGH','VERIFIED') OR primary_evidence_id IS NOT NULL
            OR source IN ('DEPENDENCY','DUPLICATION')
        )""",
        ),
        ("findings", "ck_finding_out_of_diff_low", "CHECK (is_in_diff OR confidence_tier = 'LOW')"),
        ("findings", "ck_finding_raw_obj", "CHECK (jsonb_typeof(raw) = 'object')"),
        # github_installations
        ("github_installations", "ck_inst_permissions_obj", "CHECK (jsonb_typeof(permissions) = 'object')"),
        ("github_installations", "ck_inst_events_arr", "CHECK (jsonb_typeof(subscribed_events) = 'array')"),
        # mutants
        ("mutants", "ck_mutant_killed_by", "CHECK (status <> 'KILLED' OR killed_by_test IS NOT NULL)"),
        # mutation_runs
        (
            "mutation_runs",
            "ck_mut_counts",
            "CHECK (killed + survived + timeout + errored + not_run = total_mutants)",
        ),
        ("mutation_runs", "ck_mut_skip", "CHECK (status <> 'SKIPPED' OR skip_reason IS NOT NULL)"),
        (
            "mutation_runs",
            "ck_mut_wilson",
            "CHECK (wilson_low IS NULL OR wilson_high IS NULL OR wilson_low <= wilson_high)",
        ),
        ("mutation_runs", "uq_mut_run_target", "UNIQUE (analysis_run_id, target_file, target_function)"),
        # organizations
        ("organizations", "uq_org_provider_external", "UNIQUE (provider, external_id)"),
        # pull_requests
        ("pull_requests", "uq_pr_repo_number", "UNIQUE (repository_id, number)"),
        ("pull_requests", "uq_pr_github_id", "UNIQUE (github_pr_id)"),
        ("pull_requests", "ck_pr_closed", "CHECK (state = 'OPEN' OR closed_at IS NOT NULL)"),
        # repositories
        (
            "repositories",
            "ck_repo_branch_overrides",
            "CHECK (jsonb_typeof(branch_threshold_overrides) = 'array')",
        ),
        ("repositories", "ck_repo_risk_overrides", "CHECK (jsonb_typeof(risk_path_overrides) = 'array')"),
        (
            "repositories",
            "ck_repo_branch_patterns",
            "CHECK (cardinality(target_branch_patterns) BETWEEN 1 AND 20)",
        ),
        # user_sessions
        ("user_sessions", "ck_session_expiry", "CHECK (expires_at > created_at)"),
        # users
        ("users", "ck_user_email_key", "CHECK ((email_ciphertext IS NULL) = (email_key_id IS NULL))"),
        # webhook_deliveries
        ("webhook_deliveries", "ck_wh_summary_obj", "CHECK (jsonb_typeof(summary) = 'object')"),
    ]

    for table, name, definition in constraints:
        op.execute(f"""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = '{name}' AND conrelid = '{table}'::regclass
                ) THEN
                    ALTER TABLE {table} ADD CONSTRAINT {name} {definition};
                END IF;
            END $$;
        """)

    # ---------- Missing Foreign Keys ----------
    # findings -> evidence_artifacts (deferrable)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'fk_finding_primary_evidence' AND conrelid = 'findings'::regclass
            ) THEN
                ALTER TABLE findings
                ADD CONSTRAINT fk_finding_primary_evidence FOREIGN KEY (primary_evidence_id)
                REFERENCES evidence_artifacts(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED;
            END IF;
        END $$;
    """)

    # pull_requests -> analysis_runs (latest_run_id)
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'fk_pr_latest_run' AND conrelid = 'pull_requests'::regclass
            ) THEN
                ALTER TABLE pull_requests
                ADD CONSTRAINT fk_pr_latest_run FOREIGN KEY (latest_run_id) REFERENCES analysis_runs(id) ON DELETE SET NULL;
            END IF;
        END $$;
    """)

    # ---------- Missing Triggers ----------
    triggers = [
        (
            "organizations",
            "trg_org_updated",
            "BEFORE UPDATE ON organizations FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
        ),
        (
            "users",
            "trg_users_updated",
            "BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
        ),
        (
            "github_installations",
            "trg_inst_updated",
            "BEFORE UPDATE ON github_installations FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
        ),
        (
            "repositories",
            "trg_repos_updated",
            "BEFORE UPDATE ON repositories FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
        ),
        (
            "pull_requests",
            "trg_pr_updated",
            "BEFORE UPDATE ON pull_requests FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
        ),
        (
            "analysis_runs",
            "trg_runs_updated",
            "BEFORE UPDATE ON analysis_runs FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
        ),
        (
            "findings",
            "trg_findings_updated",
            "BEFORE UPDATE ON findings FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
        ),
        (
            "audit_logs",
            "trg_audit_no_update",
            "BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION audit_logs_immutable()",
        ),
        (
            "audit_logs",
            "trg_audit_no_truncate",
            "BEFORE TRUNCATE ON audit_logs FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_immutable()",
        ),
    ]

    for table, name, definition in triggers:
        op.execute(f"""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_trigger
                    WHERE tgname = '{name}' AND tgrelid = '{table}'::regclass
                ) THEN
                    CREATE TRIGGER {name} {definition};
                END IF;
            END $$;
        """)


def downgrade() -> None:
    # Drop triggers
    triggers = [
        "trg_audit_no_truncate",
        "trg_audit_no_update",
        "trg_findings_updated",
        "trg_runs_updated",
        "trg_pr_updated",
        "trg_repos_updated",
        "trg_inst_updated",
        "trg_users_updated",
        "trg_org_updated",
    ]
    for name in triggers:
        op.execute(
            f"DROP TRIGGER IF EXISTS {name} ON audit_logs;"
            if name.startswith("trg_audit")
            else f"DROP TRIGGER IF EXISTS {name} ON findings;"
            if name == "trg_findings_updated"
            else f"DROP TRIGGER IF EXISTS {name} ON analysis_runs;"
            if name == "trg_runs_updated"
            else f"DROP TRIGGER IF EXISTS {name} ON pull_requests;"
            if name == "trg_pr_updated"
            else f"DROP TRIGGER IF EXISTS {name} ON repositories;"
            if name == "trg_repos_updated"
            else f"DROP TRIGGER IF EXISTS {name} ON github_installations;"
            if name == "trg_inst_updated"
            else f"DROP TRIGGER IF EXISTS {name} ON users;"
            if name == "trg_users_updated"
            else f"DROP TRIGGER IF EXISTS {name} ON organizations;"
        )

    # Drop constraints
    constraints = [
        "fk_finding_primary_evidence",
        "fk_pr_latest_run",
        "ck_wh_summary_obj",
        "ck_user_email_key",
        "ck_session_expiry",
        "ck_repo_branch_patterns",
        "ck_repo_risk_overrides",
        "ck_repo_branch_overrides",
        "ck_pr_closed",
        "uq_pr_github_id",
        "uq_pr_repo_number",
        "uq_org_provider_external",
        "uq_mut_run_target",
        "ck_mut_wilson",
        "ck_mut_skip",
        "ck_mut_counts",
        "ck_mutant_killed_by",
        "ck_inst_events_arr",
        "ck_inst_permissions_obj",
        "ck_finding_raw_obj",
        "ck_finding_out_of_diff_low",
        "ck_finding_evidence_required",
        "ck_finding_tier_order",
        "ck_finding_lines",
        "uq_finding_run_fp",
        "ck_art_json_obj",
        "ck_art_repro",
        "ck_art_kept_scope",
        "ck_art_code_required",
        "ck_audit_details_obj",
        "ck_event_detail_obj",
        "ck_run_jsonb_obj",
        "ck_run_lock_pair",
        "ck_run_interval",
        "ck_run_terminal_finished",
        "uq_run_pr_number",
    ]
    for name in constraints:
        op.execute(
            f"ALTER TABLE findings DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_finding")
            or name.startswith("uq_finding")
            or name == "fk_finding_primary_evidence"
            else f"ALTER TABLE evidence_artifacts DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_art")
            else f"ALTER TABLE audit_logs DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_audit")
            else f"ALTER TABLE analysis_run_events DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_event")
            else f"ALTER TABLE analysis_runs DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_run") or name.startswith("uq_run")
            else f"ALTER TABLE pull_requests DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_pr") or name.startswith("uq_pr") or name == "fk_pr_latest_run"
            else f"ALTER TABLE organizations DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("uq_org")
            else f"ALTER TABLE mutation_runs DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_mut") or name.startswith("uq_mut")
            else f"ALTER TABLE mutants DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_mutant")
            else f"ALTER TABLE github_installations DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_inst")
            else f"ALTER TABLE repositories DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_repo")
            else f"ALTER TABLE user_sessions DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_session")
            else f"ALTER TABLE users DROP CONSTRAINT IF EXISTS {name};"
            if name.startswith("ck_user")
            else f"ALTER TABLE webhook_deliveries DROP CONSTRAINT IF EXISTS {name};"
        )

    # Drop indexes
    indexes = [
        "ix_findings_open_verified",
        "ix_evidence_retention",
        "ix_evidence_finding",
        "ix_sessions_expiry",
        "ux_repos_fullname_active",
        "ix_repos_installation",
        "ix_repos_org",
        "ix_runs_risk_profile",
        "ux_runs_auto_per_sha",
        "ix_runs_daily_cap",
        "ix_runs_org_queued",
        "ix_runs_repo_trend",
        "ix_runs_pr",
        "ix_runs_pr_active",
        "ix_runs_active_heartbeat",
        "ix_runs_queue",
    ]
    for name in indexes:
        op.execute(f"DROP INDEX IF EXISTS {name};")
