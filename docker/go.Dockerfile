FROM golang:1.26-alpine AS modules
WORKDIR /src
COPY services/go.mod services/go.sum ./
RUN go mod download
ARG SERVICE
ENV CGO_ENABLED=0
COPY services/cmd/${SERVICE}/ ./cmd/${SERVICE}/
COPY services/internal ./internal

RUN mkdir -p /evidence/data && chmod 0700 /evidence/data && chown 65532:65532 /evidence/data

FROM modules AS dev
ENV HOME=/tmp GOPROXY=off GOTOOLCHAIN=local GOCACHE=/tmp/go-cache GOMAXPROCS=2 SERVICE=${SERVICE}
COPY backend/schema_ready.sql ./backend/schema_ready.sql
COPY docker/dev-watch.sh /dev-watch.sh
USER 65532:65532
ENTRYPOINT ["/bin/sh", "-c", "exec /bin/sh /dev-watch.sh \"$SERVICE\""]

FROM modules AS build
RUN go build -buildvcs=false -mod=readonly -trimpath -o /service "./cmd/${SERVICE}"

FROM build AS sandbox-build
COPY services/cmd/domain-guest ./cmd/domain-guest
RUN GOOS=wasip1 GOARCH=wasm go build -buildvcs=false -mod=readonly -trimpath -o /domain-guest.wasm ./cmd/domain-guest

FROM alpine:3.23 AS sandbox-broker
RUN apk add --no-cache git
WORKDIR /app
COPY --from=sandbox-build /service /service
COPY --from=sandbox-build /domain-guest.wasm /app/domain-guest.wasm
COPY --from=build --chown=65532:65532 /evidence/ /evidence/
COPY backend/schema_ready.sql ./backend/schema_ready.sql
COPY docker/broker-sandbox.sh /app/broker-sandbox.sh
USER 65532:65532
ENTRYPOINT ["/bin/sh","/app/broker-sandbox.sh"]

FROM scratch
WORKDIR /app
COPY --from=build /service /service
COPY --from=build --chown=65532:65532 /evidence/ /evidence/
COPY backend/schema_ready.sql ./backend/schema_ready.sql
USER 65532:65532
ENTRYPOINT ["/service"]
