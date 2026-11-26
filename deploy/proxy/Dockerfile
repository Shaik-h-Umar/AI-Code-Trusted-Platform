# syntax=docker/dockerfile:1.7
# Egress proxy (tinyproxy) image for CodeTrust
# Runs as non-root user 'nobody'

FROM docker.io/library/alpine:3.20

# Install tinyproxy
RUN apk add --no-cache tinyproxy

# Create config directory
RUN mkdir -p /etc/tinyproxy

# Copy configuration files
COPY tinyproxy.conf /etc/tinyproxy/tinyproxy.conf
COPY tinyproxy.allowlist /etc/tinyproxy/allowlist

# tinyproxy runs as nobody:nobody by default (configured in tinyproxy.conf)
# No need to create user, nobody exists in alpine

# Expose proxy port
EXPOSE 8888

# Run tinyproxy in foreground
CMD ["tinyproxy", "-d", "-c", "/etc/tinyproxy/tinyproxy.conf"]