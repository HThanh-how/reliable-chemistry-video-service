.PHONY: install run test lint demo clean
install:
	python -m pip install -e ".[dev]"
run:
	uvicorn chemistry_video.main:app --reload
test:
	pytest
lint:
	ruff check .
demo:
	python scripts/demo.py
clean:
	python -c "import shutil; shutil.rmtree('artifacts/tmp', ignore_errors=True)"

