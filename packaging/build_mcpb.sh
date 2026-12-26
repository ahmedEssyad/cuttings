#!/bin/sh
# Builds dist/cuttings-mcp.mcpb, the one-file package of a release (needs npx), and prints its SHA-256 for server.json.
set -eu
cd "$(dirname "$0")/.."
folder="$(mktemp -d)"
trap 'rm -rf "$folder"' EXIT
git archive HEAD cuttings pyproject.toml README.md Licence.txt | tar -x -C "$folder"
cp packaging/manifest.json "$folder/manifest.json"
mkdir -p dist
npx --yes @anthropic-ai/mcpb@2.1.2 pack "$folder" dist/cuttings-mcp.mcpb
shasum -a 256 dist/cuttings-mcp.mcpb
