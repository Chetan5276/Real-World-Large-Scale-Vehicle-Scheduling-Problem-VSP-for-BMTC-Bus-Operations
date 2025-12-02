#!/bin/bash
# Script to prepare ts-vsp repository for GitHub push

echo "=========================================="
echo "Preparing ts-vsp repository for GitHub"
echo "=========================================="

cd "$(dirname "$0")"

# Check if git is initialized
if [ ! -d .git ]; then
    echo "Initializing git repository..."
    git init
    echo " Git repository initialized"
else
    echo " Git repository already exists"
fi

# Check for remote
REMOTE_URL=$(git remote get-url origin 2>/dev/null)
if [ -z "$REMOTE_URL" ]; then
    echo ""
    echo "  No remote repository configured"
    echo "To add a remote repository, run:"
    echo "  git remote add origin <your-github-repo-url>"
    echo ""
else
    echo " Remote repository: $REMOTE_URL"
fi

# Show current status
echo ""
echo "Repository status:"
echo "=================="
git status --short | head -20

echo ""
echo "Files ready to commit:"
echo "======================"
echo "- Pipeline modules in pipelines/"
echo "- Test suite in tests/"
echo "- Documentation in documentation/"
echo "- Configuration files (.gitignore, requirements.txt, README.md)"

echo ""
echo "Next steps:"
echo "==========="
echo "1. Review files: git status"
echo "2. Add files: git add ."
echo "3. Commit: git commit -m 'Initial commit: Transport Stack Data Pipelines'"
echo "4. Add remote (if not done): git remote add origin <your-repo-url>"
echo "5. Push: git push -u origin main"
echo ""

