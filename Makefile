.PHONY: help install dev-install mysql mysql-stop mysql-logs seed seed-large clear stats verify benchmark benchmark-quick benchmark-thorough benchmark-latency report clean lint format typecheck lint-fix check

# Default target
help:
	@echo "SQLAlchemy MySQL Driver Benchmark"
	@echo ""
	@echo "Setup:"
	@echo "  make install        Install dependencies"
	@echo "  make dev-install    Install with dev dependencies"
	@echo "  make mysql          Start MySQL container"
	@echo "  make mysql-stop     Stop MySQL container"
	@echo "  make mysql-logs     View MySQL logs"
	@echo ""
	@echo "Data:"
	@echo "  make seed           Seed database with test data (1K users)"
	@echo "  make seed-large     Seed with large dataset (10K users)"
	@echo "  make clear          Clear all test data"
	@echo "  make stats          Show database statistics"
	@echo ""
	@echo "Benchmark:"
	@echo "  make verify         Verify all driver connections"
	@echo "  make benchmark      Run standard benchmark"
	@echo "  make benchmark-quick    Run quick benchmark"
	@echo "  make benchmark-thorough Run thorough benchmark"
	@echo "  make benchmark-latency  Run latency/slow query benchmark"
	@echo "  make report         Generate benchmark report"
	@echo ""
	@echo "Cleanup:"
	@echo "  make clean          Remove results and cache files"

# Installation
install:
	uv sync

dev-install:
	uv sync --all-extras

# MySQL Docker
mysql:
	docker-compose up -d mysql
	@echo "Waiting for MySQL to be ready..."
	@sleep 10
	@docker-compose exec mysql mysqladmin ping -h localhost -u root -proot --silent && echo "MySQL is ready!"

mysql-stop:
	docker-compose down

mysql-logs:
	docker-compose logs -f mysql

mysql-shell:
	docker-compose exec mysql mysql -u root -proot benchmark

# Data management
seed:
	uv run python -m benchmark.seed seed --users 1000 --posts 5 --events 10000 --drop

seed-large:
	uv run python -m benchmark.seed seed --users 10000 --posts 10 --events 100000 --drop

clear:
	uv run python -m benchmark.seed clear --yes

stats:
	uv run python -m benchmark.seed stats

# Verification
verify:
	uv run python -m benchmark.run verify

list-drivers:
	uv run python -m benchmark.run list-drivers

# Benchmarks
benchmark:
	uv run python -m benchmark.run run --preset standard

benchmark-quick:
	uv run python -m benchmark.run run --preset quick

benchmark-thorough:
	uv run python -m benchmark.run run --preset thorough

benchmark-mysqlclient:
	uv run python -m benchmark.run run -d mysqlclient --include-executor

benchmark-async:
	uv run python -m benchmark.run run -d aiomysql -d asyncmy

benchmark-comparison:
	uv run python -m benchmark.run run -d mysqlclient -d aiomysql -d asyncmy --include-executor

benchmark-latency:
	uv run python -m benchmark.run latency

# Reports
report:
	uv run python -m benchmark.report analyze

report-md:
	uv run python -m benchmark.report analyze --output RESULTS.md

# Cleanup
clean:
	rm -rf results/*.json
	rm -rf __pycache__ src/**/__pycache__ src/**/**/__pycache__
	rm -rf .pytest_cache .mypy_cache .ruff_cache
	rm -rf *.egg-info dist build

# Full test cycle
full-test: mysql seed benchmark report
	@echo "Full test cycle complete!"

# Development
lint:
	uv run ruff check src
	uv run ruff format --check src

format:
	uv run ruff format src

typecheck:
	uv run pyright src

lint-fix:
	uv run ruff check --fix src
	uv run ruff format src

check: lint typecheck
	@echo "All checks passed!"
