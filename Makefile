# Convenience wrappers. On Windows without make, run the commands directly.
.PHONY: install dev test build

install:
	pip install -r backend/requirements.txt
	npm --prefix frontend install

dev:
	python scripts/dev.py

test:
	cd backend && python -m pytest -q

build:
	npm --prefix frontend run build
