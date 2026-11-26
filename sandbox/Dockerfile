# syntax=docker/dockerfile:1.7
FROM docker.io/library/python:3.12-slim-bookworm
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1 \
    SEMGREP_SEND_METRICS=off SEMGREP_ENABLE_VERSION_CHECK=0 SEMGREP_SKIP_UNKNOWN_EXTENSIONS=1
RUN useradd --uid 10001 --create-home --home-dir /home/sandbox --shell /usr/sbin/nologin sandbox
COPY sandbox/requirements.lock /tmp/requirements.lock
# hash-pinned: pytest, pytest-timeout, hypothesis, coverage, semgrep, bandit, tree-sitter, tree-sitter-python, defusedxml
RUN pip install --require-hashes -r /tmp/requirements.lock && rm /tmp/requirements.lock
COPY packages/ct-agent /opt/ct-agent
COPY sandbox/ct_fixtures /opt/ct_fixtures
RUN pip install --no-deps /opt/ct-agent /opt/ct_fixtures
COPY sandbox/rules /opt/ct-rules
RUN chmod -R a=rX /opt/ct-rules /opt/ct-agent /opt/ct_fixtures
USER 10001:10001
WORKDIR /work
ENTRYPOINT ["ct-agent"]