.DEFAULT_GOAL := help
UV ?= uv
COMPOSE ?= podman-compose
CONTAINER_BIN ?= podman

help:            ## list targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "%-20s %s\n",$$1,$$2}'

bootstrap:       ## install deps (Python 3.12), create env + secrets dir, build sandbox image, seccomp profile
	$(UV) python install 3.12
	$(UV) sync --all-packages --python 3.12
	cp -n .env.example .env || true
	mkdir -p secrets && chmod 700 secrets
	chcon -t container_file_t secrets/* 2>/dev/null || true
	$(MAKE) seccomp sandbox-image

seccomp:         ## generate sandbox seccomp profile from vendored moby default
	$(UV) run python sandbox/tools/gen_seccomp.py sandbox/seccomp/moby-default.json /etc/codetrust/seccomp-sandbox.json

sandbox-image:   ## build the untrusted-execution image (run as the ct-sandbox user's podman)
	DOCKER_HOST=$${SANDBOX_DOCKER_HOST:-unix:///run/user/$$(id -u ct-sandbox)/podman/podman.sock} \
	  $(CONTAINER_BIN) build -f sandbox/Dockerfile -t codetrust-sandbox:dev .

dev:             ## run API + worker + postgres + proxy with reload (Podman Compose)
	$(COMPOSE) -f docker-compose.yml -f docker-compose.dev.yml up --build

tunnel:          ## expose local API for GitHub webhooks
	$(COMPOSE) --profile tunnel up tunnel

migrate:         ## apply migrations
	$(UV) run alembic upgrade head

seed:            ## seed dev database with sample data (idempotent)
	$(UV) run python scripts/seed_dev_data.py

lint:            ## ruff + mypy + import-linter
	$(UV) run ruff check . && $(UV) run ruff format --check . && $(UV) run mypy && $(UV) run lint-imports

test:            ## unit + integration (needs Postgres)
	$(UV) run pytest -m "not sandbox and not e2e"

test-sandbox:    ## isolation tests (needs rootless runtime)
	$(UV) run pytest -m sandbox

verify-sandbox:  ## pre-launch gate: isolation + security suites
	$(UV) run pytest tests/sandbox tests/security -q

audit:           ## dependency vulnerability scan
	$(UV) run pip-audit

deploy:          ## make deploy HOST=user@vm
	./deploy/scripts/deploy.sh $(HOST)