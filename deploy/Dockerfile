FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd -u 10001 app
USER 10001
ENV DB_PATH=/data/pendler.db PYTHONUNBUFFERED=1
CMD ["python", "-m", "pendler.main"]
