PYTHON ?= python3

.PHONY: demo test
demo:
	$(PYTHON) -m crew demo
test:
	$(PYTHON) -m pytest
