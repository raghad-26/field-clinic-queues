FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY clinic_service ./clinic_service

EXPOSE 8002

CMD ["uvicorn", "clinic_service.main:app", "--host", "0.0.0.0", "--port", "8002"]
