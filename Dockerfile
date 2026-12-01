FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /app
COPY server/ server/
COPY static/ static/
COPY data/haunts.db data/numbers.json data/sources.json data/
EXPOSE 8080
CMD ["python3", "server/server.py"]
