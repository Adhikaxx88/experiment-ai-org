FROM node:22-bookworm-slim
ARG CODEX_CLI_VERSION=0.172.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/* \
    && npm install --global --no-audit --no-fund "@openai/codex@${CODEX_CLI_VERSION}" \
    && install -d -o node -g node /codex-home \
    && install -d -m 0755 -o 10001 -g 10001 /workspaces
VOLUME ["/workspaces"]
ENV CODEX_HOME=/codex-home PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY server.py .
USER node
EXPOSE 8788
CMD ["python3", "/app/server.py"]
