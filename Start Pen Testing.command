#!/usr/bin/env bash
# Double-click to start the pen-testing umbrella and open it in the browser.
# Link: http://127.0.0.1:9130  (loopback only — never port-forward it)
set -eu
cd "$(dirname "$0")/outputs/pentest-research-engine"
./scripts/start-umbrella.sh
open "http://127.0.0.1:9130"
