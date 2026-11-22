FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Render makes Secret Files readable by group 1000.
RUN groupadd --gid 1000 recall && useradd --uid 1000 --gid 1000 --create-home recall \
    && mkdir -p uploads && chown recall:recall uploads
USER recall

EXPOSE 8000
CMD ["python", "-m", "app.start"]
