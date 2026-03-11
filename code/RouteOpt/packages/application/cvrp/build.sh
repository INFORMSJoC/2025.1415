#!/bin/bash

rm -rf build bin

mkdir build

cd build

cmake -DCMAKE_BUILD_TYPE=Release ..

if command -v nproc >/dev/null 2>&1; then
    JOBS=$(nproc)
elif command -v sysctl >/dev/null 2>&1; then
    JOBS=$(sysctl -n hw.ncpu)
else
    JOBS=4
fi

make -j"${JOBS}"

cd ..

PROJECT_NAME=$(grep -E "^[[:space:]]*project\\(" CMakeLists.txt | head -1 | sed -E 's/^[[:space:]]*project\(([^)]+)\).*/\1/')
if [ -z "$PROJECT_NAME" ]; then
    PROJECT_NAME="cvrp"
fi

if [ -x "./bin/${PROJECT_NAME}" ]; then
    BIN_PATH="./bin/${PROJECT_NAME}"
elif [ -x "./bin/cvrp" ]; then
    BIN_PATH="./bin/cvrp"
else
    echo "No solver binary found under ./bin" >&2
    exit 1
fi

if printf '%s' "$PROJECT_NAME" | grep -qi "tw"; then
    echo "Skipping smoke run for VRPTW templates."
    exit 0
fi

${BIN_PATH} instance/P-n20-k2.vrp -u 217
