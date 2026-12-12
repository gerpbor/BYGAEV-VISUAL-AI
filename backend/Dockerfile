FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001 /data
COPY gateway.py .
ENV DB_PATH=/data/quota.db
USER 10001
EXPOSE 8000
CMD ["gunicorn","--no-control-socket","--bind","0.0.0.0:8000","--workers","2","--timeout","55","gateway:application"]
