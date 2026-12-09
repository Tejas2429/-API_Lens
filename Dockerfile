FROM python:3.12-slim
WORKDIR /opt/apilens
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY apilens apilens
COPY data data
USER 65534
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "apilens.app:app", "--host", "0.0.0.0", "--port", "8000"]
