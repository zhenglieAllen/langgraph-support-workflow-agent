FROM python:3.12-slim

WORKDIR /app
COPY requirements-lock.txt ./
RUN pip install --no-cache-dir -r requirements-lock.txt
COPY pyproject.toml README.md ./
COPY src ./src
COPY eval ./eval
RUN mkdir -p /app/data
ENV PYTHONPATH=/app/src
ENV WORKFLOW_DB_PATH=/app/data/workflows.db
EXPOSE 8000
CMD ["uvicorn", "support_workflow.api:app", "--host", "0.0.0.0", "--port", "8000"]
