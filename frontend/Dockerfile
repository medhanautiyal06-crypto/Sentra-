FROM node:22-slim
WORKDIR /srv/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
EXPOSE 5173
# The Vite dev server is enough for a demo; BACKEND_URL points its proxy at the API container.
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
