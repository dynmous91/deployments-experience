# Read by the scripts beside it, not run by itself: finds the code and the description of everything
# that runs, and continues in the folder of this project.
project=$(cd "$(dirname "$0")/.." && pwd)
APP_DIR=$(cd "${APP_DIR:-$project/../../ai-food-creative}" && pwd)
export APP_DIR COMPOSE_FILE="${COMPOSE_FILE:-$project/../compose.yaml}"
cd "$project"
if [ -z "${DEPLOYMENT_ENVIRONMENT:-}" ] && [ -f .env ]; then
  DEPLOYMENT_ENVIRONMENT=$(sed -n 's/^DEPLOYMENT_ENVIRONMENT=//p' .env)
fi
export DEPLOYMENT_ENVIRONMENT="${DEPLOYMENT_ENVIRONMENT:-local}"
mkdir -p data/logs data/metrics
