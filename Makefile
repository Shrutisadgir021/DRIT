.PHONY: help up down test test-pg experiments figures check install examples demo

help:
	@echo "make install     check Docker, start the stack and wait until the API is healthy"
	@echo "make examples    run examples/quickstart.py against the running stack (read-only)"
	@echo "make up          start the Docker stack"
	@echo "make down        stop the Docker stack (keeps data)"
	@echo "make test        pytest on SQLite"
	@echo "make experiments run H1-H5 and the reproducibility check"
	@echo "make figures     regenerate the README figures"
	@echo "make check       tests + experiments --check + figures --check"
	@echo "make demo        record a read-only snapshot of the running stack and build docs/demo/"

up:
	docker compose up -d --build

down:
	docker compose stop

test:
	cd backend && python -m pytest -q -p no:cacheprovider

experiments:
	python scripts/run_experiments.py --check

figures:
	python tools/make_figures.py

check: test experiments
	python tools/make_figures.py --check

install:
	sh ./install.sh

examples:
	python examples/quickstart.py

demo:
	python tools/record_demo.py
	cd frontend && npm ci && npm run build:demo
