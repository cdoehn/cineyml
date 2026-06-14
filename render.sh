#!/usr/bin/env bash

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="$SCRIPT_DIR/cineyml.py"

if [ $# -eq 0 ]; then
    echo "CineYML Renderer"
    echo
    echo "Usage:"
    echo "  ./render.sh <file.yml>"
    echo
    echo "Example:"
    echo "  ./render.sh example/demo.yml"
    exit 0
fi

if [ $# -ne 1 ]; then
    echo "ERROR: Please provide exactly 1 argument."
    echo
    echo "Usage:"
    echo "  ./render.sh <file.yml>"
    exit 1
fi

YML_PATH="$1"

if [ ! -f "$YML_PATH" ]; then
    echo "ERROR: YAML file not found:"
    echo "  $YML_PATH"
    exit 1
fi

case "$YML_PATH" in
    *.yml|*.yaml)
        ;;
    *)
        echo "ERROR: File must have .yml or .yaml extension."
        exit 1
        ;;
esac

python "$SCRIPT" "$YML_PATH"