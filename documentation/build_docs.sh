#!/bin/bash
# Build script for Sphinx documentation

echo "Building Sphinx documentation..."

# Build detailed documentation
cd docs
if [ ! -d "_build" ]; then
    mkdir _build
fi

sphinx-build -b html . _build/html 2>&1 | grep -v "WARNING:"

if [ $? -eq 0 ]; then
    echo "Detailed documentation built successfully!"
    echo "Output: docs/_build/html/index.html"
else
    echo "Detailed documentation build failed"
fi

cd ..

# Build high-level documentation
cd docs_high_level
if [ ! -d "_build" ]; then
    mkdir _build
fi

sphinx-build -b html . _build/html 2>&1 | grep -v "WARNING:"

if [ $? -eq 0 ]; then
    echo "High-level documentation built successfully!"
    echo "Output: docs_high_level/_build/html/index.html"
else
    echo "High-level documentation build failed"
fi

cd ..

echo ""
echo "Documentation build complete!"
echo ""
echo "To view documentation:"
echo "  Detailed:   open docs/_build/html/index.html"
echo "  High-level: open docs_high_level/_build/html/index.html"

