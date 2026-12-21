#!/bin/sh
# Prepares what the monitoring of this project needs. ../scripts/monitoring.sh runs it at every start; safe to repeat.
set -eu
. "$(dirname "$0")/common.sh"
touch data/deployments.jsonl
