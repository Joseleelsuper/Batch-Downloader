#!/usr/bin/env bash
set -euo pipefail
runtime=services/download-worker/src/main/resources/linux-installer
mapfile -d '' scripts < <(find "$runtime" -name '*.sh' -print0)
shellcheck --external-sources --source-path=SCRIPTDIR "${scripts[@]}" "$runtime/bin/batch-linux-installer"
for script in "${scripts[@]}"; do bash -n "$script"; done
if [[ -n "${TEST_REPORT_DIR:-}" ]]; then
    python3 -B -m scripts.quality.collect_results scripts/linux-installer/tests
    bats --formatter junit scripts/linux-installer/tests/cli.bats | tee "$TEST_REPORT_DIR/junit.xml"
else
    python3 -B -m unittest discover -s scripts/linux-installer/tests -v
    bats scripts/linux-installer/tests/cli.bats
fi
