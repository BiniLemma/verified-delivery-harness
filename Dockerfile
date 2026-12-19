# The harness as one container: the front door (MCP + webhooks) on port 8000.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8000 HARNESS_DATA=/app/data
EXPOSE 8000
CMD ["python", "-m", "harness.server"]
