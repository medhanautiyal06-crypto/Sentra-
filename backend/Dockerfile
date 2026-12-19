FROM python:3.12-slim
WORKDIR /srv/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# config/ and data/ live at the repo root, so the build context is the root.
COPY config /srv/config
COPY data /srv/data
COPY scripts /srv/scripts
COPY backend /srv/backend
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
