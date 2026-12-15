FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY povpilot ./povpilot
RUN pip install --no-cache-dir ".[mcp]"
COPY voice.md ./
ENV POVPILOT_DATA_DIR=/data
VOLUME /data
EXPOSE 8765
CMD ["sh", "-c", "povpilot serve --host 0.0.0.0 --port ${PORT:-8765}"]
