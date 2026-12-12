FROM golang:1.26-alpine AS build
WORKDIR /src
COPY services/go.mod services/go.sum ./
RUN go mod download
COPY services/cmd ./cmd
COPY services/internal ./internal
ARG SERVICE
RUN CGO_ENABLED=0 go build -buildvcs=false -mod=readonly -trimpath -o /service "./cmd/${SERVICE}"

FROM scratch
WORKDIR /app
COPY --from=build /service /service
COPY backend/schema_ready.sql ./backend/schema_ready.sql
USER 65532:65532
ENTRYPOINT ["/service"]
