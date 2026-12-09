.PHONY: install dev build serve test docker

install:            ## install the server and the web interface
	pip install -e "./backend[dev]"
	cd frontend && npm install

build:              ## build the web interface into frontend/dist
	cd frontend && npm run build

serve: build        ## run GeneJar on http://localhost:8000
	cd backend && uvicorn genejar.app:app --port 8000

dev:                ## hot-reload: API on :8000, UI on :5173
	(cd backend && uvicorn genejar.app:app --reload --port 8000) & (cd frontend && npm run dev)

test:
	cd backend && python -m pytest -q tests

docker:
	docker compose up -d --build
