# Contributing to Transport Stack Data Pipelines

Thank you for your interest in contributing to the Transport Stack Data Pipelines project!

## Getting Started

1. Fork the repository
2. Clone your fork:
   ```bash
   git clone https://github.com/YOUR_USERNAME/ts-vsp.git
   cd ts-vsp
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Development Setup

1. Create a virtual environment (recommended):
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

2. Install development dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Ensure data files are in the `data/` directory:
   - `data/Active Form IV (3).xlsx`
   - `data/GTFS/` (with GTFS files)

## Making Changes

1. Create a feature branch:
   ```bash
   git checkout -b feature/your-feature-name
   ```

2. Make your changes following the coding standards:
   - Use type hints for function parameters and return types
   - Write docstrings for all functions and classes
   - Follow PEP 8 style guidelines
   - Add tests for new functionality

3. Test your changes:
   ```bash
   python tests/test_pipelines.py
   ```

4. Build documentation (if you changed any docstrings):
   ```bash
   cd documentation
   make all
   ```

5. Commit your changes:
   ```bash
   git add .
   git commit -m "Description of your changes"
   ```

6. Push to your fork:
   ```bash
   git push origin feature/your-feature-name
   ```

7. Create a Pull Request on GitHub

## Code Style

- Follow PEP 8 Python style guide
- Use type hints (`from typing import ...`)
- Write descriptive docstrings (Google style or NumPy style)
- Keep functions focused and single-purpose
- Add comments for complex logic

## Testing

- All new features should include tests
- Run tests before submitting PR:
  ```bash
  python tests/test_pipelines.py
  ```

## Documentation

- Update docstrings if you modify functions
- Update README.md if you add new features
- Rebuild documentation:
  ```bash
  cd documentation && make all
  ```

## Reporting Issues

When reporting issues, please include:
- Python version
- Operating system
- Steps to reproduce
- Expected vs actual behavior
- Error messages (if any)

## Questions?

Feel free to open an issue for questions or discussions.

Thank you for contributing!

