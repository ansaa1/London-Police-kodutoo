FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes do not reinstall them
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml .
COPY src ./src
COPY sql ./sql
RUN pip install --no-cache-dir --no-deps .

RUN useradd --create-home app
USER app

ENTRYPOINT ["crime-pipeline"]
CMD ["--help"]
