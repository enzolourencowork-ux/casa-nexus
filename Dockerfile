# Para Railway, Fly.io ou qualquer serviço que rode containers.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY lourenco ./lourenco
ENV LOURENCO_DB=/data/lourenco.db \
    LOURENCO_PRODUCAO=1 \
    PORT=8080
VOLUME /data
EXPOSE 8080
CMD gunicorn -w 1 --threads 8 -t 300 -b 0.0.0.0:$PORT lourenco.app:app
