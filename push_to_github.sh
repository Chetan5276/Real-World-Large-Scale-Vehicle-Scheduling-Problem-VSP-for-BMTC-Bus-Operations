#!/bin/bash
# Complete script to push ts-vsp repository to GitHub

set -e

cd "$(dirname "$0")"

echo "=========================================="
echo "GitHub Push Script for ts-vsp"
echo "=========================================="
echo ""

# Check if git is initialized
if [ ! -d .git ]; then
    echo "  Git repository not initialized"
    echo "Running prepare_for_github.sh..."
    bash prepare_for_github.sh
fi

# Show current status
echo "Current repository status:"
echo "========================="
git status --short | head -20
echo ""

# Check if there are changes to commit
if [ -z "$(git status --porcelain)" ]; then
    echo " No changes to commit"
    echo ""
    echo "Checking remote configuration..."
    REMOTE_URL=$(git remote get-url origin 2>/dev/null || echo "")
    if [ -z "$REMOTE_URL" ]; then
        echo "  No remote repository configured"
        echo ""
        echo "To add a remote repository:"
        echo "  git remote add origin https://github.com/YOUR_USERNAME/ts-vsp.git"
        echo ""
        exit 1
    else
        echo " Remote: $REMOTE_URL"
        echo ""
        echo "Repository is ready to push!"
        echo "Run: git push -u origin main"
        exit 0
    fi
fi

# Ask for commit message
echo "Files ready to commit:"
git status --short
echo ""
read -p "Enter commit message (or press Enter for default): " COMMIT_MSG
if [ -z "$COMMIT_MSG" ]; then
    COMMIT_MSG="Initial commit: Transport Stack Data Pipelines with GTFS support"
fi

# Add all files
echo ""
echo "Adding files to git..."
git add .

# Commit
echo "Committing changes..."
git commit -m "$COMMIT_MSG"

# Check remote
REMOTE_URL=$(git remote get-url origin 2>/dev/null || echo "")
if [ -z "$REMOTE_URL" ]; then
    echo ""
    echo "  No remote repository configured"
    echo ""
    echo "To add a remote repository, run:"
    echo "  git remote add origin https://github.com/YOUR_USERNAME/ts-vsp.git"
    echo ""
    echo "Then push with:"
    echo "  git push -u origin main"
else
    echo ""
    echo " Remote repository: $REMOTE_URL"
    echo ""
    read -p "Push to GitHub? (y/n): " PUSH_YES
    if [ "$PUSH_YES" = "y" ] || [ "$PUSH_YES" = "Y" ]; then
        echo "Pushing to GitHub..."
        git push -u origin main || git push -u origin master
        echo ""
        echo " Successfully pushed to GitHub!"
    else
        echo ""
        echo "To push later, run:"
        echo "  git push -u origin main"
    fi
fi

echo ""
echo "Done!"

