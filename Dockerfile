FROM python:3.12-slim
WORKDIR /app
COPY server.py ./
COPY agent ./agent
COPY static ./static
ENV HOST=0.0.0.0 PORT=8080 DATABASE_PATH=/app/data/samepage.sqlite3 PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "server.py"]
