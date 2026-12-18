#!/bin/sh
# Starts a throwaway WordPress, runs the integration tests inside it, throws everything away.
#
#   tests/integration/run.sh                                   all the tests
#   tests/integration/run.sh BrokenUpdates.test_blank_page     just one
#   WP_CLI=cli-2.12 tests/integration/run.sh                   with an older WP-CLI
set -eu
cd "$(dirname "$0")"

compose() { docker compose --project-name "careful-update-$$" "$@"; }
trap 'compose down --volumes --rmi local >/dev/null 2>&1' EXIT

compose up --build --wait --quiet-pull
compose exec -T --user www-data --workdir /tool site \
    python3 -u -B -m tests.integration.test_updates --verbose "$@"
