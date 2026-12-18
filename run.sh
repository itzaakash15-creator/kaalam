#!/bin/sh
# Start Kaalam. Add --reset for fresh sample data (do this just before the demo).
cd "$(dirname "$0")" && exec python3 server.py "$@"
