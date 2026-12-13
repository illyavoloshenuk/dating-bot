FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot ./bot

# Запускаем не от root: если бота взломают, у взломщика будет минимум прав
RUN useradd --create-home --uid 10001 botuser
USER botuser

CMD ["python", "-m", "bot"]
