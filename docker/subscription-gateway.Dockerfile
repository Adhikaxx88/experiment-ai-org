# Default image: a Go server plus the pinned official Codex CLI.
FROM golang:1.26-bookworm AS build
WORKDIR /src
COPY services/go.mod services/go.sum ./
RUN go mod download
COPY services/cmd/subscription-gateway ./cmd/subscription-gateway
COPY services/cmd/broker ./cmd/broker
COPY services/cmd/domain-guest ./cmd/domain-guest
COPY services/internal ./internal
RUN CGO_ENABLED=0 go build -buildvcs=false -mod=readonly -trimpath -o /service ./cmd/subscription-gateway

FROM node:22-bookworm-slim
ARG CODEX_CLI_VERSION=0.172.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && npm install --global --no-audit --no-fund "@openai/codex@${CODEX_CLI_VERSION}" \
    && install -d -m 0700 -o 65532 -g 65532 /gateway-private /gateway-private/codex-home /gateway-private/jobs
COPY --from=build /service /service
ENV HOME=/tmp CODEX_HOME=/gateway-private/codex-home
WORKDIR /tmp
USER 65532:65532
EXPOSE 1589
ENTRYPOINT ["/service"]
