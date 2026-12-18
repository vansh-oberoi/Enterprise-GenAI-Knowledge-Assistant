# Local governed demonstration image (no external model or credentials required).
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
WORKDIR /opt/assistant
COPY requirements-runtime.txt ./
RUN pip install --no-cache-dir -r requirements-runtime.txt \
    && pip check \
    && useradd --uid 10001 --create-home pilot
COPY app ./app
COPY demo ./demo
COPY data/sample_policy.txt ./data/sample_policy.txt
USER 10001
EXPOSE 8000 8501
CMD ["python","-m","uvicorn","app.api:app","--host","0.0.0.0","--port","8000","--workers","1","--no-access-log"]
