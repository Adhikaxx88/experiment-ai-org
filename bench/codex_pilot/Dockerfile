FROM python:3.12-slim-bookworm AS runner
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir datasets==4.8.0 \
    && useradd --uid 10001 --create-home pilot \
    && install -d -o pilot -g pilot /outputs /workspaces
WORKDIR /app
COPY run.py /app/run.py
ENV HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1
USER 10001:10001
ENTRYPOINT ["python", "/app/run.py"]

FROM python:3.12-slim-bookworm AS evaluator
RUN python -m pip install --no-cache-dir swebench==5.0.2
WORKDIR /outputs
ENV HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1
ENTRYPOINT ["python", "-m", "swebench.harness.run_evaluation"]
