.PHONY: help up down test test-pg experiments figures check

help:
	@echo "make up          start the Docker stack"
	@echo "make down        stop the Docker stack (keeps data)"
	@echo "make test        pytest on SQLite"
	@echo "make experiments run H1-H5 and the reproducibility check"
	@echo "make figures     regenerate the README figures"
	@echo "make check       tests + experiments --check + figures --check"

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
