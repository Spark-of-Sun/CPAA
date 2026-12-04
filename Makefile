.PHONY: frontend run redis redis-stop clean

frontend:
	cd frontend && npm run dev

redis:
	docker compose up -d redis

redis-stop:
	docker compose stop redis

run: redis
	. .venv/bin/activate && python run.py

clean:
	@echo "Removing all __pycache__ directories..."
	find . -type d -name "__pycache__" -exec rm -rf {} +
	@echo "Done."
