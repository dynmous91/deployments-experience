# Read by the scripts beside it, not run by itself: finds the code of the service and the description
# of everything that runs, and continues in the folder of this project.
project=$(cd "$(dirname "$0")/.." && pwd)
# Found before the folder changes, so that a relative APP_DIR means what it means to the caller.
APP_DIR=$(cd "${APP_DIR:-$project/../../market-data}" && pwd)
export APP_DIR COMPOSE_FILE="${COMPOSE_FILE:-$project/../compose.yaml}"
cd "$project"
