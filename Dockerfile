FROM python:3.14-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/app/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir -p /app/data && chown 10001:10001 /app/data
COPY caspi ./caspi
USER 10001:10001
ENTRYPOINT ["python", "-m", "caspi"]
