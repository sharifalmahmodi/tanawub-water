FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir .
RUN mkdir -p /data
EXPOSE 8766
CMD ["tanawub", "serve", "--db", "/data/tanawub.db", "--host", "0.0.0.0", "--port", "8766"]
