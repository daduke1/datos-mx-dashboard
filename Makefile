.PHONY: instalar demo todo historia test lint formato dashboard airflow limpiar

instalar:  ## Crea el entorno e instala todo
	uv sync --all-extras

demo:  ## Corre el pipeline con datos de ejemplo, sin token
	uv run datos-mx demo

todo:  ## Corre el pipeline con datos reales (necesita BANXICO_TOKEN en .env)
	uv run --env-file .env datos-mx todo

historia:  ## Carga toda la historia desde 1990
	uv run --env-file .env datos-mx todo --desde 1990-01-01

test:  ## Tests de Python
	uv run pytest

lint:  ## Revisa estilo y formato
	uv run ruff check .
	uv run ruff format --check .

formato:  ## Corrige el formato
	uv run ruff check --fix .
	uv run ruff format .

dashboard:  ## Sirve el dashboard en http://localhost:8000
	uv run python -m http.server 8000 --directory dashboard

airflow:  ## Levanta Airflow en http://localhost:8080
	docker compose up --build

limpiar:  ## Borra los datos generados
	rm -rf data dashboard/data dbt/target dbt/logs
