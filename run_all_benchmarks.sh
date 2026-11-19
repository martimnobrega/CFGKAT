#!/usr/bin/env bash
set -e
echo "=== [1/3] Running cURL Verification ==="
python3 test_transformation.py /workspace/curl/lib /workspace/curl/build

echo "=== [2/3] Running SQLite Verification ==="
python3 test_transformation.py /workspace/sqlite/src /workspace/sqlite

echo "=== [3/3] Running Linux VFS Verification ==="
python3 test_transformation.py /workspace/linux/fs /workspace/linux

echo "=== All CAV Artifact Benchmarks Completed Successfully ==="
