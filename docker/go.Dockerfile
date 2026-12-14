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

FROM alpine:3.23 AS crm-modules
RUN apk add --no-cache git python3
COPY benchmarks/crm_source.py /stage.py
RUN git init --bare /upstream && git -C /upstream fetch --depth=1 --no-recurse-submodules https://github.com/salesforce-misc/crm-agent-bench.git cdf4f2083b89acbe692a0a8fbf9fb840d5328029 && python3 /stage.py /upstream /native

FROM sandbox-broker AS crm-broker
USER root
RUN apk add --no-cache python3 py3-pydantic
COPY --from=crm-modules /native /opt/crm/native
COPY benchmarks/crm_native.py /opt/crm/runner.py
ENV NUSA_CRM_PYTHON=/usr/bin/python3 NUSA_CRM_RUNNER=/opt/crm/runner.py NUSA_CRM_MODULES=/opt/crm/native
USER 65532:65532

FROM alpine:3.23 AS office-modules
RUN apk add --no-cache git python3
COPY benchmarks/handbook/materialize.py /stage.py
RUN git init --bare /upstream && git -C /upstream fetch --depth=1 --no-recurse-submodules https://github.com/surge-ai/handbook.git 374bc876ba008169e0dc30c1a751859d525cedc4 && python3 /stage.py /upstream /native

FROM crm-broker AS office-broker
USER root
RUN apk add --no-cache py3-email-validator tzdata
COPY --from=office-modules /native /opt/office/native
COPY benchmarks/handbook/broker_runner.py benchmarks/handbook/calendar_native.py benchmarks/handbook/office_pack.py /opt/office/benchmarks/handbook/
ENV NUSA_OFFICE_PYTHON=/usr/bin/python3 NUSA_OFFICE_RUNNER=/opt/office/benchmarks/handbook/broker_runner.py NUSA_OFFICE_MODULES=/opt/office/native
USER 65532:65532

FROM alpine:3.23 AS kb-embedding-adapter
RUN apk add --no-cache ca-certificates && install -d -m 0700 -o 65532 -g 65532 /kb-socket
COPY --from=build /service /service
USER 65532:65532
ENTRYPOINT ["/service"]

FROM scratch
WORKDIR /app
COPY --from=build /service /service
COPY --from=build --chown=65532:65532 /evidence/ /evidence/
COPY backend/schema_ready.sql ./backend/schema_ready.sql
USER 65532:65532
ENTRYPOINT ["/service"]
