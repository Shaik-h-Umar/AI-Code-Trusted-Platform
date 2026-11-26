-- =====================================================================================
-- CodeTrust MVP schema — PostgreSQL 16
-- =====================================================================================
SET client_min_messages = warning;

-- ---------- helper functions -------------------------------------------------------
CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END $$;

CREATE FUNCTION audit_logs_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('codetrust.allow_audit_purge', true) = 'on' AND TG_OP = 'DELETE' THEN
        RETURN OLD;                                                   -- retention job only (sets the GUC locally)
    END IF;
    RAISE EXCEPTION 'audit_logs is append-only' USING ERRCODE = 'insufficient_privilege';
END $$;

-- ---------- enums ------------------------------------------------------------------
CREATE TYPE account_type        AS ENUM ('USER', 'ORGANIZATION');
CREATE TYPE org_role            AS ENUM ('OWNER', 'ADMIN', 'MEMBER');
CREATE TYPE repository_selection AS ENUM ('ALL', 'SELECTED');
CREATE TYPE gate_mode           AS ENUM ('POINT', 'LOWER_BOUND');
CREATE TYPE pr_state            AS ENUM ('OPEN', 'CLOSED', 'MERGED');
CREATE TYPE trigger_type        AS ENUM ('WEBHOOK_OPENED', 'WEBHOOK_SYNCHRONIZE', 'WEBHOOK_REOPENED',
                                         'WEBHOOK_READY', 'MANUAL_RERUN', 'CHECK_RERUN');
CREATE TYPE analysis_status     AS ENUM ('QUEUED', 'CLONING', 'TRIAGING', 'STATIC_SCANNING', 'GENERATING_TESTS',
                                         'MUTATION_TESTING', 'SANDBOX_EXECUTING', 'SCORING', 'REPORTING',
                                         'COMPLETED', 'PARTIAL_COMPLETED', 'FAILED', 'TIMED_OUT', 'CANCELLED');
CREATE TYPE risk_tier           AS ENUM ('SKIP', 'LOW', 'MEDIUM', 'HIGH');
CREATE TYPE dynamic_mode        AS ENUM ('NONE_LOW_RISK', 'NONE_FORK_POLICY', 'NONE_UNSUPPORTED', 'NONE_DISABLED',
                                         'TESTS_AND_MUTATION', 'FULL_EVIDENCE');
CREATE TYPE dimension_state     AS ENUM ('EVALUATED', 'NOT_APPLICABLE', 'UNAVAILABLE');
CREATE TYPE check_conclusion    AS ENUM ('SUCCESS', 'FAILURE', 'NEUTRAL');
CREATE TYPE report_status       AS ENUM ('PENDING', 'POSTED', 'FAILED', 'SKIPPED');
CREATE TYPE severity            AS ENUM ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO');
CREATE TYPE confidence_tier     AS ENUM ('LOW', 'MEDIUM', 'HIGH', 'VERIFIED');
CREATE TYPE finding_source      AS ENUM ('SEMGREP', 'BANDIT', 'LLM', 'SANDBOX', 'DEPENDENCY', 'DUPLICATION');
CREATE TYPE detection_mode      AS ENUM ('TAINT', 'PATTERN', 'API_MISUSE', 'EXECUTION');
CREATE TYPE finding_category    AS ENUM ('INJECTION', 'AUTHN_AUTHZ', 'CRYPTO', 'FILE_IO', 'DESERIALIZATION',
                                         'SSRF', 'SECRETS', 'DEPENDENCY', 'LICENSE', 'LOGIC', 'RESOURCE',
                                         'CI_CONFIG', 'QUALITY', 'DUPLICATION', 'OTHER');
CREATE TYPE finding_status      AS ENUM ('OPEN', 'SUPPRESSED_LLM', 'FALSE_POSITIVE', 'ACCEPTED_RISK',
                                         'RESOLVED', 'NOT_REPRODUCED');
CREATE TYPE llm_verdict         AS ENUM ('TRUE_POSITIVE', 'FALSE_POSITIVE', 'UNCERTAIN');
CREATE TYPE artifact_type       AS ENUM ('GENERATED_TEST', 'EXPLOIT_PROBE', 'SANDBOX_EXECUTION', 'CONTROL_EXECUTION',
                                         'COVERAGE_REPORT', 'MUTATION_REPORT', 'STATIC_RAW_OUTPUT');
CREATE TYPE execution_outcome   AS ENUM ('PASSED', 'FAILED_ASSERTION', 'FAILED_EXCEPTION', 'ERROR_COLLECTION',
                                         'ERROR_ENVIRONMENT', 'TIMEOUT', 'OOM_KILLED', 'OUTPUT_TRUNCATED',
                                         'SANDBOX_ERROR');
CREATE TYPE mutation_run_status AS ENUM ('COMPLETED', 'TIMED_OUT', 'SKIPPED', 'FAILED');
CREATE TYPE mutant_status       AS ENUM ('KILLED', 'SURVIVED', 'TIMEOUT', 'INVALID', 'NOT_RUN');
CREATE TYPE webhook_status      AS ENUM ('RECEIVED', 'ENQUEUED', 'IGNORED', 'FAILED');
CREATE TYPE audit_actor_type    AS ENUM ('USER', 'SYSTEM', 'GITHUB', 'WORKER');
CREATE TYPE llm_purpose         AS ENUM ('TRIAGE', 'TEST_GEN', 'PROBE_GEN', 'PATCH_GEN');
CREATE TYPE llm_call_status     AS ENUM ('OK', 'SCHEMA_INVALID', 'REFUSED', 'ERROR', 'TIMEOUT', 'BUDGET_EXCEEDED');

-- ---------- organizations / users --------------------------------------------------
CREATE TABLE organizations (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    provider            text        NOT NULL DEFAULT 'github' CHECK (provider IN ('github')),   -- 'gitlab' added in V1
    external_id         bigint      NOT NULL,                      -- GitHub account id
    login               text        NOT NULL CHECK (length(login) BETWEEN 1 AND 100),
    account_type        account_type NOT NULL,
    avatar_url          text,
    data_retention_days integer     NOT NULL DEFAULT 90 CHECK (data_retention_days BETWEEN 7 AND 3650),
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    deleted_at          timestamptz,
    CONSTRAINT uq_org_provider_external UNIQUE (provider, external_id)
);
CREATE INDEX ix_org_login ON organizations (lower(login));
CREATE TRIGGER trg_org_updated BEFORE UPDATE ON organizations FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE users (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    github_user_id      bigint      NOT NULL UNIQUE,
    login               text        NOT NULL CHECK (length(login) BETWEEN 1 AND 100),
    display_name        text,
    avatar_url          text,
    email_ciphertext    bytea,                                      -- AES-256-GCM(key_id || nonce || ct); optional, never logged
    email_key_id        smallint,
    last_login_at       timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    deleted_at          timestamptz,
    CONSTRAINT ck_user_email_key CHECK ((email_ciphertext IS NULL) = (email_key_id IS NULL))
);
CREATE INDEX ix_users_login ON users (lower(login));
CREATE TRIGGER trg_users_updated BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE org_memberships (
    org_id      uuid     NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     uuid     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        org_role NOT NULL DEFAULT 'MEMBER',
    verified_at timestamptz NOT NULL DEFAULT now(),             -- last time GitHub confirmed access
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, user_id)
);
CREATE INDEX ix_memberships_user ON org_memberships (user_id);

CREATE TABLE user_sessions (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash   bytea       NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),  -- sha256 of 32-byte random cookie value
    csrf_hash    bytea       NOT NULL CHECK (octet_length(csrf_hash) = 32),
    oauth_state_used boolean NOT NULL DEFAULT true,
    user_agent   text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL,
    revoked_at   timestamptz,
    CONSTRAINT ck_session_expiry CHECK (expires_at > created_at)
);
CREATE INDEX ix_sessions_user ON user_sessions (user_id);
CREATE INDEX ix_sessions_expiry ON user_sessions (expires_at) WHERE revoked_at IS NULL;

-- ---------- GitHub installations / repositories ------------------------------------
CREATE TABLE github_installations (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                  uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    github_installation_id  bigint      NOT NULL UNIQUE,
    target_type             account_type NOT NULL,
    repository_selection    repository_selection NOT NULL DEFAULT 'SELECTED',
    permissions             jsonb       NOT NULL DEFAULT '{}'::jsonb,   -- {"contents":"read","pull_requests":"write",...}
    subscribed_events       jsonb       NOT NULL DEFAULT '[]'::jsonb,
    suspended_at            timestamptz,
    uninstalled_at          timestamptz,
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_inst_permissions_obj CHECK (jsonb_typeof(permissions) = 'object'),
    CONSTRAINT ck_inst_events_arr CHECK (jsonb_typeof(subscribed_events) = 'array')
);
CREATE INDEX ix_installations_org ON github_installations (org_id);
CREATE TRIGGER trg_inst_updated BEFORE UPDATE ON github_installations FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE repositories (
    id                          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id                      uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    installation_id             uuid        NOT NULL REFERENCES github_installations(id) ON DELETE CASCADE,
    github_repo_id              bigint      NOT NULL UNIQUE,
    full_name                   text        NOT NULL CHECK (full_name ~ '^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$'),
    default_branch              text        NOT NULL DEFAULT 'main',
    is_private                  boolean     NOT NULL DEFAULT true,
    primary_language            text,
    -- ---- enablement & policy (configurable Trust Score thresholds & branch rules) ----
    is_enabled                  boolean     NOT NULL DEFAULT false,
    trust_threshold             smallint    NOT NULL DEFAULT 80 CHECK (trust_threshold BETWEEN 0 AND 100),
    gate_mode                   gate_mode   NOT NULL DEFAULT 'POINT',
    enforce_threshold           boolean     NOT NULL DEFAULT false,   -- failing Check Run when below threshold
    block_on_verified           boolean     NOT NULL DEFAULT true,
    target_branch_patterns      text[]      NOT NULL DEFAULT ARRAY['*']::text[],   -- fnmatch globs on PR base ref
    branch_threshold_overrides  jsonb       NOT NULL DEFAULT '[]'::jsonb,          -- [{"pattern":"release/*","threshold":90}]
    risk_path_overrides         jsonb       NOT NULL DEFAULT '[]'::jsonb,          -- [{"glob":"src/billing/**","floor":60}]
    ignore_globs                text[]      NOT NULL DEFAULT ARRAY[]::text[],
    license_denylist            text[]      NOT NULL DEFAULT ARRAY['GPL-2.0','GPL-3.0','AGPL-3.0','SSPL-1.0']::text[],
    analyze_drafts              boolean     NOT NULL DEFAULT false,
    dynamic_verification_enabled boolean    NOT NULL DEFAULT true,
    execute_fork_prs            boolean     NOT NULL DEFAULT false,
    llm_enabled                 boolean     NOT NULL DEFAULT true,
    show_medium_inline          boolean     NOT NULL DEFAULT false,
    show_low_confidence         boolean     NOT NULL DEFAULT false,
    max_runs_per_day            integer     NOT NULL DEFAULT 50 CHECK (max_runs_per_day BETWEEN 1 AND 1000),
    max_llm_cost_usd_per_run    numeric(6,2) NOT NULL DEFAULT 0.75 CHECK (max_llm_cost_usd_per_run >= 0),
    created_at                  timestamptz NOT NULL DEFAULT now(),
    updated_at                  timestamptz NOT NULL DEFAULT now(),
    removed_at                  timestamptz,
    CONSTRAINT ck_repo_branch_overrides CHECK (jsonb_typeof(branch_threshold_overrides) = 'array'),
    CONSTRAINT ck_repo_risk_overrides   CHECK (jsonb_typeof(risk_path_overrides) = 'array'),
    CONSTRAINT ck_repo_branch_patterns  CHECK (cardinality(target_branch_patterns) BETWEEN 1 AND 20)
);
CREATE INDEX ix_repos_org ON repositories (org_id) WHERE removed_at IS NULL;
CREATE INDEX ix_repos_installation ON repositories (installation_id);
CREATE UNIQUE INDEX ux_repos_fullname_active ON repositories (lower(full_name)) WHERE removed_at IS NULL;
CREATE TRIGGER trg_repos_updated BEFORE UPDATE ON repositories FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ---------- pull requests ----------------------------------------------------------
CREATE TABLE pull_requests (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    repository_id       uuid        NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    github_pr_id        bigint      NOT NULL,
    number              integer     NOT NULL CHECK (number > 0),
    title               text        NOT NULL DEFAULT '',            -- display only; NEVER sent to the LLM
    author_login        text        NOT NULL,
    author_association  text        NOT NULL DEFAULT 'NONE'
        CHECK (author_association IN ('OWNER','MEMBER','COLLABORATOR','CONTRIBUTOR','FIRST_TIME_CONTRIBUTOR','FIRST_TIMER','MANNEQUIN','NONE')),
    state               pr_state    NOT NULL DEFAULT 'OPEN',
    is_draft            boolean     NOT NULL DEFAULT false,
    base_ref            text        NOT NULL,
    head_ref            text        NOT NULL,
    head_repo_full_name text,
    is_fork             boolean     NOT NULL DEFAULT false,
    latest_head_sha     text        NOT NULL CHECK (latest_head_sha ~ '^[0-9a-f]{40}$'),
    latest_run_id       uuid,                                        -- FK added after analysis_runs (circular)
    opened_at           timestamptz,
    closed_at           timestamptz,
    merged_at           timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_pr_repo_number UNIQUE (repository_id, number),
    CONSTRAINT uq_pr_github_id UNIQUE (github_pr_id),
    CONSTRAINT ck_pr_closed CHECK (state = 'OPEN' OR closed_at IS NOT NULL)
);
CREATE INDEX ix_pr_repo_state ON pull_requests (repository_id, state, updated_at DESC);
CREATE INDEX ix_pr_org ON pull_requests (org_id);
CREATE TRIGGER trg_pr_updated BEFORE UPDATE ON pull_requests FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ---------- analysis runs (also the job queue) -------------------------------------
CREATE TABLE analysis_runs (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    repository_id       uuid        NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    pull_request_id     uuid        NOT NULL REFERENCES pull_requests(id) ON DELETE CASCADE,
    run_number          integer     NOT NULL CHECK (run_number > 0),
    trigger_type        trigger_type NOT NULL,
    triggered_by_user_id uuid       REFERENCES users(id) ON DELETE SET NULL,
    head_sha            text        NOT NULL CHECK (head_sha ~ '^[0-9a-f]{40}$'),
    base_sha            text        CHECK (base_sha IS NULL OR base_sha ~ '^[0-9a-f]{40}$'),
    -- ---- queue / lifecycle ----
    status              analysis_status NOT NULL DEFAULT 'QUEUED',
    status_reason       text,
    failed_phase        text,
    error_code          text,
    error_detail        text,                                        -- redacted, ≤ 4 KB
    attempt             integer     NOT NULL DEFAULT 0 CHECK (attempt >= 0),
    max_attempts        integer     NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
    next_attempt_at     timestamptz NOT NULL DEFAULT now(),
    locked_by           text,
    locked_at           timestamptz,
    heartbeat_at        timestamptz,
    deadline_at         timestamptz,
    queued_at           timestamptz NOT NULL DEFAULT now(),
    started_at          timestamptz,
    finished_at         timestamptz,
    duration_ms         integer     CHECK (duration_ms IS NULL OR duration_ms >= 0),
    -- ---- versions & reproducibility ----
    engine_version      text        NOT NULL,
    rubric_version      text        NOT NULL,
    scoring_version     text        NOT NULL,
    sandbox_image_digest text,
    config_snapshot     jsonb       NOT NULL DEFAULT '{}'::jsonb,     -- repository policy at run time
    -- ---- risk profile ----
    risk_score          smallint    CHECK (risk_score BETWEEN 0 AND 100),
    risk_tier           risk_tier,
    dynamic_mode        dynamic_mode,
    risk_profile        jsonb       NOT NULL DEFAULT '{}'::jsonb,
    files_changed       integer     CHECK (files_changed >= 0),
    lines_added         integer     CHECK (lines_added >= 0),
    lines_removed       integer     CHECK (lines_removed >= 0),
    -- ---- LLM usage ----
    llm_calls           integer     NOT NULL DEFAULT 0 CHECK (llm_calls >= 0),
    llm_input_tokens    bigint      NOT NULL DEFAULT 0 CHECK (llm_input_tokens >= 0),
    llm_output_tokens   bigint      NOT NULL DEFAULT 0 CHECK (llm_output_tokens >= 0),
    llm_cost_usd        numeric(10,4) NOT NULL DEFAULT 0 CHECK (llm_cost_usd >= 0),
    -- ---- Trust Score ----
    trust_score         smallint    CHECK (trust_score BETWEEN 0 AND 100),
    confidence_margin   smallint    CHECK (confidence_margin BETWEEN 0 AND 100),     -- Δ in "82 ± Δ"
    score_lower         smallint    CHECK (score_lower BETWEEN 0 AND 100),
    score_upper         smallint    CHECK (score_upper BETWEEN 0 AND 100),
    e_score             numeric(5,2) CHECK (e_score BETWEEN 0 AND 100),
    e_state             dimension_state,
    e_coverage          numeric(4,3) CHECK (e_coverage BETWEEN 0 AND 1),
    m_score             numeric(5,2) CHECK (m_score BETWEEN 0 AND 100),
    m_state             dimension_state,
    m_coverage          numeric(4,3) CHECK (m_coverage BETWEEN 0 AND 1),
    s_score             numeric(5,2) CHECK (s_score BETWEEN 0 AND 100),
    s_state             dimension_state,
    s_coverage          numeric(4,3) CHECK (s_coverage BETWEEN 0 AND 1),
    c_score             numeric(5,2) CHECK (c_score BETWEEN 0 AND 100),
    c_state             dimension_state,
    c_coverage          numeric(4,3) CHECK (c_coverage BETWEEN 0 AND 1),
    d_score             numeric(5,2) CHECK (d_score BETWEEN 0 AND 100),
    d_state             dimension_state,
    d_coverage          numeric(4,3) CHECK (d_coverage BETWEEN 0 AND 1),
    score_breakdown     jsonb       NOT NULL DEFAULT '{}'::jsonb,     -- weights, s_eff, sigma, cap flags (schema in 5.3)
    verified_count      integer     NOT NULL DEFAULT 0 CHECK (verified_count >= 0),
    high_count          integer     NOT NULL DEFAULT 0 CHECK (high_count >= 0),
    medium_count        integer     NOT NULL DEFAULT 0 CHECK (medium_count >= 0),
    low_count           integer     NOT NULL DEFAULT 0 CHECK (low_count >= 0),
    -- ---- gate & reporting ----
    gate_threshold      smallint    CHECK (gate_threshold BETWEEN 0 AND 100),
    gate_value          smallint    CHECK (gate_value BETWEEN 0 AND 100),
    conclusion          check_conclusion,
    check_run_id        bigint,
    review_id           bigint,
    report_status       report_status NOT NULL DEFAULT 'PENDING',
    reported_at         timestamptz,
    checkpoint          jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_run_pr_number UNIQUE (pull_request_id, run_number),
    CONSTRAINT ck_run_terminal_finished CHECK (
        status NOT IN ('COMPLETED','PARTIAL_COMPLETED','FAILED','TIMED_OUT','CANCELLED') OR finished_at IS NOT NULL),
    CONSTRAINT ck_run_interval CHECK (
        (trust_score IS NULL AND score_lower IS NULL AND score_upper IS NULL AND confidence_margin IS NULL)
        OR (trust_score IS NOT NULL AND score_lower IS NOT NULL AND score_upper IS NOT NULL AND confidence_margin IS NOT NULL
            AND score_lower <= trust_score AND trust_score <= score_upper)),
    CONSTRAINT ck_run_lock_pair CHECK ((locked_by IS NULL) = (locked_at IS NULL)),
    CONSTRAINT ck_run_jsonb_obj CHECK (jsonb_typeof(risk_profile) = 'object' AND jsonb_typeof(score_breakdown) = 'object'
                                       AND jsonb_typeof(checkpoint) = 'object' AND jsonb_typeof(config_snapshot) = 'object')
);
-- queue claim
CREATE INDEX ix_runs_queue ON analysis_runs (next_attempt_at, queued_at) WHERE status = 'QUEUED';
-- reaper
CREATE INDEX ix_runs_active_heartbeat ON analysis_runs (heartbeat_at)
    WHERE status IN ('CLONING','TRIAGING','STATIC_SCANNING','GENERATING_TESTS','MUTATION_TESTING','SANDBOX_EXECUTING','SCORING','REPORTING');
-- supersede lookup
CREATE INDEX ix_runs_pr_active ON analysis_runs (pull_request_id)
    WHERE status IN ('QUEUED','CLONING','TRIAGING','STATIC_SCANNING','GENERATING_TESTS','MUTATION_TESTING','SANDBOX_EXECUTING');
CREATE INDEX ix_runs_pr ON analysis_runs (pull_request_id, run_number DESC);
CREATE INDEX ix_runs_repo_trend ON analysis_runs (repository_id, finished_at DESC) WHERE trust_score IS NOT NULL;
CREATE INDEX ix_runs_org_queued ON analysis_runs (org_id, queued_at DESC);
CREATE INDEX ix_runs_daily_cap ON analysis_runs (repository_id, queued_at);
-- one automatic run per (PR, head SHA); manual/check re-runs are unconstrained
CREATE UNIQUE INDEX ux_runs_auto_per_sha ON analysis_runs (pull_request_id, head_sha)
    WHERE trigger_type IN ('WEBHOOK_OPENED','WEBHOOK_SYNCHRONIZE','WEBHOOK_REOPENED','WEBHOOK_READY');
CREATE INDEX ix_runs_risk_profile ON analysis_runs USING gin (risk_profile jsonb_path_ops);
CREATE TRIGGER trg_runs_updated BEFORE UPDATE ON analysis_runs FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE pull_requests
    ADD CONSTRAINT fk_pr_latest_run FOREIGN KEY (latest_run_id) REFERENCES analysis_runs(id) ON DELETE SET NULL;

CREATE TABLE analysis_run_events (                                    -- state-transition timeline (replaces Kafka topics)
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    analysis_run_id uuid        NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    occurred_at     timestamptz NOT NULL DEFAULT now(),
    from_status     analysis_status,
    to_status       analysis_status NOT NULL,
    worker_id       text,
    detail          jsonb       NOT NULL DEFAULT '{}'::jsonb,
    CONSTRAINT ck_event_detail_obj CHECK (jsonb_typeof(detail) = 'object')
);
CREATE INDEX ix_events_run ON analysis_run_events (analysis_run_id, id);

-- ---------- LLM call ledger --------------------------------------------------------
CREATE TABLE llm_calls (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    analysis_run_id     uuid        NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    purpose             llm_purpose NOT NULL,
    provider            text        NOT NULL,
    model               text        NOT NULL,
    prompt_template_id  text        NOT NULL,                        -- e.g. "triage.v1"
    prompt_sha256       char(64)    NOT NULL,                        -- prompt text itself is NOT stored (privacy)
    input_tokens        integer     NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens       integer     NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    cost_usd            numeric(10,5) NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
    latency_ms          integer     CHECK (latency_ms IS NULL OR latency_ms >= 0),
    status              llm_call_status NOT NULL,
    retry_index         smallint    NOT NULL DEFAULT 0 CHECK (retry_index >= 0),
    error               text,
    created_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_llm_calls_run ON llm_calls (analysis_run_id, created_at);

-- ---------- findings ---------------------------------------------------------------
CREATE TABLE findings (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    repository_id       uuid        NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    pull_request_id     uuid        NOT NULL REFERENCES pull_requests(id) ON DELETE CASCADE,
    analysis_run_id     uuid        NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    fingerprint         char(64)    NOT NULL,
    source              finding_source NOT NULL,
    detection_mode      detection_mode NOT NULL,
    rule_id             text        NOT NULL,
    cwe_ids             text[]      NOT NULL DEFAULT ARRAY[]::text[],
    category            finding_category NOT NULL,
    severity            severity    NOT NULL,
    initial_confidence_tier confidence_tier NOT NULL,                -- deterministic, pre-execution
    confidence_tier     confidence_tier NOT NULL,                    -- after execution evidence
    status              finding_status NOT NULL DEFAULT 'OPEN',
    is_in_diff          boolean     NOT NULL DEFAULT true,
    file_path           text        NOT NULL,
    line_start          integer     NOT NULL CHECK (line_start >= 1),
    line_end            integer     NOT NULL,
    function_qualname   text,
    title               text        NOT NULL CHECK (length(title) <= 300),
    description         text        NOT NULL,                        -- sanitized (§4.1.6)
    snippet             text        CHECK (snippet IS NULL OR length(snippet) <= 4096),
    remediation_explanation text,
    remediation_patch   text        CHECK (remediation_patch IS NULL OR length(remediation_patch) <= 20000),  -- unified diff, never auto-applied
    llm_verdict         llm_verdict,
    llm_confidence      numeric(3,2) CHECK (llm_confidence IS NULL OR llm_confidence BETWEEN 0 AND 1),
    llm_rationale       text        CHECK (llm_rationale IS NULL OR length(llm_rationale) <= 600),
    score_impact        numeric(6,3) NOT NULL DEFAULT 0 CHECK (score_impact >= 0),   -- sev_w × tier_w (TrustScoreImpact)
    primary_evidence_id uuid,                                        -- FK added below (deferrable, circular)
    status_changed_by   uuid        REFERENCES users(id) ON DELETE SET NULL,
    status_changed_at   timestamptz,
    status_note         text        CHECK (status_note IS NULL OR length(status_note) <= 1000),
    github_review_comment_id bigint,
    reported_at         timestamptz,
    raw                 jsonb       NOT NULL DEFAULT '{}'::jsonb,    -- original tool output (≤ 16 KB)
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_finding_run_fp UNIQUE (analysis_run_id, fingerprint),
    CONSTRAINT ck_finding_lines CHECK (line_end >= line_start),
    CONSTRAINT ck_finding_tier_order CHECK (confidence_tier >= initial_confidence_tier OR status = 'SUPPRESSED_LLM'),
    CONSTRAINT ck_finding_evidence_required CHECK (confidence_tier NOT IN ('HIGH','VERIFIED') OR primary_evidence_id IS NOT NULL
                                                    OR source IN ('DEPENDENCY','DUPLICATION')),
    CONSTRAINT ck_finding_out_of_diff_low CHECK (is_in_diff OR confidence_tier = 'LOW'),
    CONSTRAINT ck_finding_raw_obj CHECK (jsonb_typeof(raw) = 'object')
);
CREATE INDEX ix_findings_run_tier ON findings (analysis_run_id, confidence_tier DESC, severity);
CREATE INDEX ix_findings_repo_fp ON findings (repository_id, fingerprint);
CREATE INDEX ix_findings_pr ON findings (pull_request_id, created_at DESC);
CREATE INDEX ix_findings_open_verified ON findings (repository_id, created_at DESC)
    WHERE confidence_tier IN ('HIGH','VERIFIED') AND status = 'OPEN';
CREATE INDEX ix_findings_cwe ON findings USING gin (cwe_ids);
CREATE INDEX ix_findings_raw ON findings USING gin (raw jsonb_path_ops);
CREATE TRIGGER trg_findings_updated BEFORE UPDATE ON findings FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE finding_dispositions (                                   -- persistent human decisions, keyed by fingerprint
    repository_id   uuid        NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    fingerprint     char(64)    NOT NULL,
    status          finding_status NOT NULL CHECK (status IN ('FALSE_POSITIVE','ACCEPTED_RISK')),
    note            text        CHECK (note IS NULL OR length(note) <= 1000),
    set_by          uuid        REFERENCES users(id) ON DELETE SET NULL,
    set_at          timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz,
    PRIMARY KEY (repository_id, fingerprint)
);

-- ---------- evidence ---------------------------------------------------------------
CREATE TABLE evidence_artifacts (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    analysis_run_id     uuid        NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    finding_id          uuid        REFERENCES findings(id) ON DELETE CASCADE,
    llm_call_id         uuid        REFERENCES llm_calls(id) ON DELETE SET NULL,
    artifact_type       artifact_type NOT NULL,
    target_file         text,
    target_function     text,
    -- generated test / probe
    test_code           text        CHECK (test_code IS NULL OR length(test_code) <= 20000),
    test_code_sha256    char(64),
    exploit_payload     text        CHECK (exploit_payload IS NULL OR length(exploit_payload) <= 2000),
    security_property   text        CHECK (security_property IS NULL OR length(security_property) <= 500),
    expected_failure    text        CHECK (expected_failure IS NULL OR expected_failure IN ('ASSERTION','EXPECTED_EXCEPTION')),
    -- sandbox execution
    sandbox_op          text,
    sandbox_image_digest text,
    exit_code           integer,
    outcome             execution_outcome,
    duration_ms         integer     CHECK (duration_ms IS NULL OR duration_ms >= 0),
    stdout              text        CHECK (stdout IS NULL OR octet_length(stdout) <= 70000),   -- redacted, truncated to 64 KiB
    stderr              text        CHECK (stderr IS NULL OR octet_length(stderr) <= 70000),
    stack_trace         text        CHECK (stack_trace IS NULL OR octet_length(stack_trace) <= 70000),
    failure_signature   text,                                         -- "AssertionError@app/db.py:build_query"
    repro_runs          smallint    CHECK (repro_runs IS NULL OR repro_runs BETWEEN 1 AND 10),
    repro_failures      smallint    CHECK (repro_failures IS NULL OR repro_failures >= 0),
    control_outcome     execution_outcome,                            -- run against suggested patch
    control_patch       text        CHECK (control_patch IS NULL OR length(control_patch) <= 20000),
    -- tautology filter / mutation attribution
    kept                boolean,                                      -- GENERATED_TEST only
    discard_reason      text,
    kill_stats          jsonb       NOT NULL DEFAULT '{}'::jsonb,     -- {"killed_mutants":3,"killed_ids":[...],"covered_lines":[...]}
    coverage_summary    jsonb       NOT NULL DEFAULT '{}'::jsonb,
    junit_summary       jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at          timestamptz NOT NULL DEFAULT now(),
    purged_at           timestamptz,                                  -- set by retention job after payload columns nulled
    CONSTRAINT ck_art_code_required CHECK (artifact_type NOT IN ('GENERATED_TEST','EXPLOIT_PROBE') OR test_code IS NOT NULL OR purged_at IS NOT NULL),
    CONSTRAINT ck_art_kept_scope CHECK (kept IS NULL OR artifact_type = 'GENERATED_TEST'),
    CONSTRAINT ck_art_repro CHECK (repro_failures IS NULL OR (repro_runs IS NOT NULL AND repro_failures <= repro_runs)),
    CONSTRAINT ck_art_json_obj CHECK (jsonb_typeof(kill_stats) = 'object' AND jsonb_typeof(coverage_summary) = 'object'
                                      AND jsonb_typeof(junit_summary) = 'object')
);
CREATE INDEX ix_evidence_run_type ON evidence_artifacts (analysis_run_id, artifact_type);
CREATE INDEX ix_evidence_finding ON evidence_artifacts (finding_id) WHERE finding_id IS NOT NULL;
CREATE INDEX ix_evidence_retention ON evidence_artifacts (created_at) WHERE purged_at IS NULL;
CREATE INDEX ix_evidence_kill_stats ON evidence_artifacts USING gin (kill_stats jsonb_path_ops);

ALTER TABLE findings
    ADD CONSTRAINT fk_finding_primary_evidence FOREIGN KEY (primary_evidence_id)
    REFERENCES evidence_artifacts(id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED;

-- ---------- mutation testing -------------------------------------------------------
CREATE TABLE mutation_runs (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id              uuid        NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    analysis_run_id     uuid        NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    target_file         text        NOT NULL,
    target_function     text,
    status              mutation_run_status NOT NULL,
    skip_reason         text,
    total_mutants       integer     NOT NULL DEFAULT 0 CHECK (total_mutants >= 0),
    killed              integer     NOT NULL DEFAULT 0 CHECK (killed >= 0),
    survived            integer     NOT NULL DEFAULT 0 CHECK (survived >= 0),
    timeout             integer     NOT NULL DEFAULT 0 CHECK (timeout >= 0),
    errored             integer     NOT NULL DEFAULT 0 CHECK (errored >= 0),            -- INVALID mutants
    not_run             integer     NOT NULL DEFAULT 0 CHECK (not_run >= 0),
    valid_mutants       integer     GENERATED ALWAYS AS (killed + survived) STORED,
    mutation_score      numeric(5,2) GENERATED ALWAYS AS (
                            CASE WHEN killed + survived = 0 THEN NULL
                                 ELSE round(100.0 * killed / (killed + survived), 2) END) STORED,
    wilson_low          numeric(5,2) CHECK (wilson_low BETWEEN 0 AND 100),
    wilson_high         numeric(5,2) CHECK (wilson_high BETWEEN 0 AND 100),
    tests_considered    integer     NOT NULL DEFAULT 0 CHECK (tests_considered >= 0),
    duration_ms         integer     CHECK (duration_ms IS NULL OR duration_ms >= 0),
    started_at          timestamptz,
    finished_at         timestamptz,
    CONSTRAINT ck_mut_counts CHECK (killed + survived + timeout + errored + not_run = total_mutants),
    CONSTRAINT ck_mut_skip CHECK (status <> 'SKIPPED' OR skip_reason IS NOT NULL),
    CONSTRAINT ck_mut_wilson CHECK (wilson_low IS NULL OR wilson_high IS NULL OR wilson_low <= wilson_high),
    CONSTRAINT uq_mut_run_target UNIQUE (analysis_run_id, target_file, target_function)
);
CREATE INDEX ix_mutation_runs_run ON mutation_runs (analysis_run_id);

CREATE TABLE mutants (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mutation_run_id     uuid        NOT NULL REFERENCES mutation_runs(id) ON DELETE CASCADE,
    file_path           text        NOT NULL,
    line                integer     NOT NULL CHECK (line >= 1),
    col                 integer     NOT NULL DEFAULT 0 CHECK (col >= 0),
    operator            text        NOT NULL,                         -- ROR, LCR, SEC_GUARD, ...
    original_snippet    text        NOT NULL CHECK (length(original_snippet) <= 500),
    mutated_snippet     text        NOT NULL CHECK (length(mutated_snippet) <= 500),
    status              mutant_status NOT NULL,
    killed_by_test      text,                                         -- first failing test id (all ids in junit_summary)
    duration_ms         integer     CHECK (duration_ms IS NULL OR duration_ms >= 0),
    is_equivalent_suspect boolean   NOT NULL DEFAULT false,
    CONSTRAINT ck_mutant_killed_by CHECK (status <> 'KILLED' OR killed_by_test IS NOT NULL)
);
CREATE INDEX ix_mutants_run_status ON mutants (mutation_run_id, status);

-- ---------- webhooks, audit, workers ----------------------------------------------
CREATE TABLE webhook_deliveries (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    delivery_id             uuid        NOT NULL UNIQUE,              -- X-GitHub-Delivery (idempotency key)
    event                   text        NOT NULL,
    action                  text,
    github_installation_id  bigint,
    github_repo_id          bigint,
    status                  webhook_status NOT NULL DEFAULT 'RECEIVED',
    ignore_reason           text,
    analysis_run_id         uuid        REFERENCES analysis_runs(id) ON DELETE SET NULL,
    payload_sha256          char(64)    NOT NULL,
    summary                 jsonb       NOT NULL DEFAULT '{}'::jsonb, -- extracted fields only; full payload is NOT stored
    received_at             timestamptz NOT NULL DEFAULT now(),
    processed_at            timestamptz,
    CONSTRAINT ck_wh_summary_obj CHECK (jsonb_typeof(summary) = 'object')
);
CREATE INDEX ix_wh_received ON webhook_deliveries (received_at);
CREATE INDEX ix_wh_status ON webhook_deliveries (status, received_at DESC);
CREATE INDEX ix_wh_repo ON webhook_deliveries (github_repo_id, received_at DESC);

CREATE TABLE audit_logs (                                             -- append-only, hash-chained; no FKs (survives deletions)
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    org_id      uuid,
    actor_type  audit_actor_type NOT NULL,
    actor_user_id uuid,
    action      text        NOT NULL CHECK (action ~ '^[a-z_]+(\.[a-z_]+)+$'),   -- e.g. 'repo.settings_update'
    target_type text,
    target_id   text,
    ip_hash     bytea       CHECK (ip_hash IS NULL OR octet_length(ip_hash) = 32),   -- HMAC-SHA256(ip, rotating key)
    user_agent  text,
    details     jsonb       NOT NULL DEFAULT '{}'::jsonb,
    prev_hash   bytea       CHECK (prev_hash IS NULL OR octet_length(prev_hash) = 32),
    row_hash    bytea       NOT NULL CHECK (octet_length(row_hash) = 32),       -- sha256(prev_hash || canonical_json(row))
    CONSTRAINT ck_audit_details_obj CHECK (jsonb_typeof(details) = 'object')
);
CREATE INDEX ix_audit_time ON audit_logs (occurred_at DESC);
CREATE INDEX ix_audit_org_time ON audit_logs (org_id, occurred_at DESC);
CREATE INDEX ix_audit_action ON audit_logs (action, occurred_at DESC);
CREATE INDEX ix_audit_details ON audit_logs USING gin (details jsonb_path_ops);

CREATE FUNCTION audit_logs_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('codetrust.allow_audit_purge', true) = 'on' AND TG_OP = 'DELETE' THEN
        RETURN OLD;                                                   -- retention job only (sets the GUC locally)
    END IF;
    RAISE EXCEPTION 'audit_logs is append-only' USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER trg_audit_no_update BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION audit_logs_immutable();
CREATE TRIGGER trg_audit_no_truncate BEFORE TRUNCATE ON audit_logs
    FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_immutable();

CREATE TABLE worker_heartbeats (
    worker_id       text PRIMARY KEY,
    version         text        NOT NULL,
    started_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at    timestamptz NOT NULL DEFAULT now(),
    current_run_id  uuid        REFERENCES analysis_runs(id) ON DELETE SET NULL,
    sandbox_ok      boolean     NOT NULL DEFAULT false,
    sandbox_runtime text
);
CREATE INDEX ix_workers_seen ON worker_heartbeats (last_seen_at DESC);