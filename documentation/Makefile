# Makefile for building documentation

.PHONY: help pydoc sphinx-detailed sphinx-high-level markdown test-docs all clean

help:
	@echo "Available targets:"
	@echo "  pydoc          - Generate pydoc HTML documentation"
	@echo "  sphinx-detailed - Build detailed Sphinx documentation"
	@echo "  sphinx-high-level - Build high-level Sphinx documentation"
	@echo "  markdown       - Update markdown documentation"
	@echo "  test-docs      - Update test documentation"
	@echo "  all            - Build all documentation"
	@echo "  clean          - Clean build directories"

pydoc:
	@echo "Generating pydoc documentation..."
	python3 generate_pydoc_docs.py

sphinx-detailed:
	@echo "Building detailed Sphinx documentation..."
	cd docs && sphinx-build -b html . _build/html
	@echo "Detailed documentation built: docs/_build/html/index.html"

sphinx-high-level:
	@echo "Building high-level Sphinx documentation..."
	cd docs_high_level && sphinx-build -b html . _build/html
	@echo "High-level documentation built: docs_high_level/_build/html/index.html"

markdown:
	@echo "Markdown documentation is manually maintained in PIPELINE_DOCUMENTATION.md"
	@echo "Markdown documentation ready"

test-docs:
	@echo "Updating test documentation..."
	python3 update_test_docs.py

all: pydoc sphinx-detailed sphinx-high-level test-docs
	@echo ""
	@echo "All documentation generated successfully!"
	@echo ""
	@echo "Documentation locations:"
	@echo "  Pydoc:        PIPELINES_PYDOC_COMBINED_DOCUMENTATION.html"
	@echo "  Sphinx Det:   docs/_build/html/index.html"
	@echo "  Sphinx HL:    docs_high_level/_build/html/index.html"
	@echo "  Markdown:     PIPELINE_DOCUMENTATION.md"
	@echo "  Test Docs:    TEST_PIPELINES_README.md"

clean:
	@echo "Cleaning build directories..."
	rm -rf docs/_build
	rm -rf docs_high_level/_build
	@echo "Clean complete"

