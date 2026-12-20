# Shortcuts. Each target is one or two plain commands; run them by hand if you have no `make`.

.PHONY: install test lint types check sim local-api local-site crew build deploy

install:
	pip install -r backend/requirements-dev.txt

test:
	python -m pytest

lint:
	ruff check backend scripts
	ruff format --check backend scripts
	cfn-lint infra/template.yaml

types:
	mypy

check: lint types test

sim:
	cd backend && PYTHONPATH=src:. python -m sim

# The whole app on your laptop, no AWS: run these three in separate terminals.
local-api:
	cd backend && PYTHONPATH=src:. python -m devserver --fast

local-site:
	cd frontend && npm install && npm run dev

crew:
	python scripts/demo_crew.py --api http://localhost:8787 --join-code warm-hands --vanish-one

build:
	sam build -t infra/template.yaml

deploy: build
	sam deploy
