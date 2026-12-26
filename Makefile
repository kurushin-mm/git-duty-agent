.PHONY: run

run:
	python -m venv .venv
	.venv/bin/python -m pip install -r requirements.txt
	docker compose up -d github-mcp
	docker compose build sandbox
	.venv/bin/python agent.py $(ARGS)