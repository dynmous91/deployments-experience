# Read by the scripts beside it, not run by itself: finds the code of vehicle analytics and the
# description of everything that runs, and continues in the folder of this project.
project=$(cd "$(dirname "$0")/.." && pwd)
# Found before the folder changes, so that a relative VEHICLE_APP_DIR means what it means to the caller.
VEHICLE_APP_DIR=$(cd "${VEHICLE_APP_DIR:-$project/../../vehicle-analytics}" && pwd)
export VEHICLE_APP_DIR COMPOSE_FILE="${COMPOSE_FILE:-$project/../compose.yaml}"
cd "$project"
