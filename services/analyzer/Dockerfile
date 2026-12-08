# TempoLab analyzer: FastAPI + Stockfish. Build from services/analyzer.
FROM python:3.13-slim

# Debian's Stockfish build lands in /usr/games/stockfish.
RUN apt-get update \
    && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# engine.py looks three folders up for the repository root, so keep the
# repo layout inside the image.
WORKDIR /repo/services/analyzer
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    STOCKFISH_PATH=/usr/games/stockfish \
    PATH="/repo/services/analyzer/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# Includes the master game and puzzle indexes from data/raw if they are built.
COPY . .

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
