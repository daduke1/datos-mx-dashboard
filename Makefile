.PHONY: instalar demo todo historia contratos denue test lint formato dashboard airflow limpiar

instalar:  ## Crea el entorno e instala todo
	uv sync --all-extras

demo:  ## Corre el pipeline con datos de ejemplo, sin token
	uv run datos-mx demo

todo:  ## Corre el pipeline con datos reales (necesita BANXICO_TOKEN e INEGI_TOKEN en .env)
	uv run --env-file .env datos-mx todo

historia:  ## Carga toda la historia desde 1969
	uv run --env-file .env datos-mx todo --desde 1969-01-01

contratos:  ## Baja los contratos de ComprasMX (640 MB) y reconstruye todo
	uv run datos-mx comprasmx
	uv run datos-mx transformar
	uv run datos-mx exportar

denue:  ## Baja los establecimientos del DENUE (610 MB), reconstruye y exporta
	uv run datos-mx denue
	uv run datos-mx transformar
	uv run datos-mx exportar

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
	rm -rf data dashboard/data
