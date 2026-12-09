.PHONY: install lint typecheck test js-test browser check serve sample

install:
	python -m pip install -e ".[dev]"

lint:
	ruff check .
	ruff format --check .

typecheck:
	mypy

test:
	coverage run -m unittest discover -v
	coverage report

js-test:
	node --test tests/js/format.test.mjs tests/js/chart.test.mjs

browser:
	python -m unittest tests.e2e.test_dashboard -v

check: lint typecheck test js-test

serve:
	python -m medsupply

sample:
	python -m medsupply sample medsupply/sample_data
