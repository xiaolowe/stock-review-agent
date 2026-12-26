FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY agent ./agent
COPY core ./core
COPY fetch ./fetch
COPY analysis ./analysis

RUN mkdir -p data

EXPOSE 8012

CMD ["uvicorn", "agent.api:app", "--host", "0.0.0.0", "--port", "8012"]
