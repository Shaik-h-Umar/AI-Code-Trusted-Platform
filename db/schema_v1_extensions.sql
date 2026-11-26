-- [V1] extensions (NOT applied in MVP; applied by a future migration when RLS + caching + formal verification are needed)

-- Row-Level Security: tenant isolation. App sets `SET LOCAL app.current_org_id = '<uuid>'` per request/run.
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['repositories','pull_requests','analysis_runs','findings','evidence_artifacts','mutation_runs','llm_calls']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format($p$CREATE POLICY tenant_isolation ON %I
            USING (org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
            WITH CHECK (org_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)$p$, t);
    END LOOP;
END $$;
CREATE POLICY mutants_isolation ON mutants USING (EXISTS (
    SELECT 1 FROM mutation_runs m WHERE m.id = mutants.mutation_run_id));       -- enforced transitively via mutation_runs RLS
ALTER TABLE mutants ENABLE ROW LEVEL SECURITY;

-- LLM response cache (keyed by template + content hash)
CREATE TABLE llm_cache (
    cache_key     char(64) PRIMARY KEY,                              -- sha256(template_id || model || canonical_input)
    org_id        uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    purpose       llm_purpose NOT NULL,
    response      jsonb NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    expires_at    timestamptz NOT NULL
);
CREATE INDEX ix_llm_cache_exp ON llm_cache (expires_at);

-- Formal verification runs (V2: ESBMC for C/C++)
CREATE TYPE fv_result AS ENUM ('PROVED_SAFE', 'COUNTEREXAMPLE', 'UNKNOWN', 'TIMEOUT', 'ERROR');
CREATE TABLE formal_verification_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    analysis_run_id uuid NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    target_file text NOT NULL, target_function text, tool text NOT NULL DEFAULT 'esbmc', tool_version text,
    unwind_bound integer CHECK (unwind_bound > 0), result fv_result NOT NULL,
    properties jsonb NOT NULL DEFAULT '[]'::jsonb, counterexample text, llm_invariants jsonb NOT NULL DEFAULT '[]'::jsonb,
    duration_ms integer, created_at timestamptz NOT NULL DEFAULT now()
);

-- Graph-RAG store (V2)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE code_embeddings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    repository_id uuid NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    commit_sha text NOT NULL, file_path text NOT NULL, symbol text NOT NULL,
    ast_hash char(40) NOT NULL, embedding vector(1024) NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (repository_id, commit_sha, file_path, symbol)
);
CREATE INDEX ix_code_embeddings_hnsw ON code_embeddings USING hnsw (embedding vector_cosine_ops);