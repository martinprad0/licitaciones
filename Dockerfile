FROM python:3.12-slim
WORKDIR /app
COPY db.py ingest.py server.py ./
COPY web ./web
ENV LICITACIONES_DB=/data/licitaciones.db
VOLUME /data
EXPOSE 8787
# Serve; run the sync with: docker run --rm -v lic:/data IMAGE python ingest.py --dias 90
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8787"]
