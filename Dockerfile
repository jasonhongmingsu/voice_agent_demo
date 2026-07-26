FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libportaudio2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY web ./web
COPY prompts/company_agent.example.txt ./prompts/company_agent.txt
COPY data/mock_menu.example.json ./data/mock_menu.example.json

RUN pip install --no-cache-dir -e . \
    && mkdir -p /var/data /app/data /app/logs

EXPOSE 10000

CMD ["sh", "-c", "voice-agent-web --host 0.0.0.0 --port ${PORT:-10000}"]
