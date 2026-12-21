#!/bin/sh
# Runs the program as process 1, so it receives the stop signal itself, and copies its output to a file
# for Alloy, which reads files and needs no access to Docker. LOG_FILE names the file.
# The file is moved aside once it passes 20 MB, at start; the copy before that is deleted.
set -eu
file=${LOG_FILE:-/app/logs/out.log}
if [ -f "$file" ] && [ "$(wc -c < "$file")" -gt 20000000 ]; then mv "$file" "$file.1"; fi
pipe=/tmp/output
rm -f "$pipe"; mkfifo "$pipe"
tee -a "$file" < "$pipe" &
exec "$@" > "$pipe" 2>&1
