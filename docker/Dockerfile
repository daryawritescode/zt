FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS build
RUN pip install --no-cache-dir uv==0.13.10
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src

FROM build AS cli-build
RUN uv sync --locked --no-dev --no-editable

FROM build AS service-build
RUN uv sync --locked --no-dev --no-editable --extra service

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
USER 10001:10001

FROM runtime AS cli
COPY --from=cli-build /app/.venv /app/.venv
ENTRYPOINT ["zt"]

FROM runtime AS service
COPY --from=service-build /app/.venv /app/.venv
EXPOSE 8000
CMD ["uvicorn", "zt_service.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-access-log"]
