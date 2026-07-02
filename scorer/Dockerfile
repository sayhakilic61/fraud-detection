FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY scorer/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scoring/ ./scoring/
COPY scorer/consumer.py ./consumer.py
CMD ["python", "consumer.py"]
