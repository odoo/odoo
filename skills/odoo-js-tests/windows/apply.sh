#!/usr/bin/env bash
# Prepares a community worktree for local JS unit test runs, as uncommitted changes: removes the
# suite's 15s per-test timeout and, before saas-20.2, backports the multi-window runner
# (odoo/odoo#298850).
#   apply.sh [--force] [<worktree>]           prepare
#   apply.sh --revert [--force] [<worktree>]  discard every uncommitted change in the files it
#                                             touches
# --force runs in a worktree on a branch not prefixed by `ag-`.
set -euo pipefail
here=$(dirname "$(readlink -f "$0")")
force= revert=
while [[ ${1:-} == --* ]]; do
    case $1 in
        --force) force=1 ;;
        --revert) revert=1 ;;
        *) echo "unknown option: $1" >&2; exit 1 ;;
    esac
    shift
done
cd "${1:-.}"
if [[ ! -f odoo/release.py ]]; then
    echo "$(pwd) is not the root of a community worktree" >&2
    exit 1
fi
git_dir=$(git rev-parse --path-format=absolute --git-dir)
if [[ $git_dir == "$(git rev-parse --path-format=absolute --git-common-dir)" ]]; then
    echo "$(pwd) is a main checkout: run from a separate worktree instead" >&2
    exit 1
fi
branch=$(git branch --show-current)
if [[ ! $force && $branch && $branch != ag-* && $branch != *[-/]ag-* ]]; then
    echo "branch $branch may be someone's work: run from a worktree of your own," \
        "or pass --force" >&2
    exit 1
fi

version=$(
    sed -nE "s/^version_info = \('?(saas~)?([0-9]+)'?, ([0-9]+),.*/\2 \3/p" odoo/release.py
)
if [[ ! $version ]]; then
    echo "cannot read the version from odoo/release.py" >&2
    exit 1
fi
read -r major minor <<< "$version"
# patches/<file>.<version>.patch: the changes to <file>, made on <version>, shared by every
# version using them
web19="hoot.19.0 network.19.0 module_set.19.0"
web20="runner.20.0 hoot.20.0 network.20.0 module_set.20.0"
case $major.$minor in
    18.0) patches="runner.18.0 hoot.19.0 network.19.0 module_set.18.0 test_js.18.0 common.18.0" ;;
    19.0) patches="bus.19.0 runner.19.0 $web19 test_js.19.0 common.19.0" ;;
    19.2) patches="bus.19.0 runner.19.0 $web19 test_js.saas-19.2 common.19.0" ;;
    19.3) patches="bus.20.0 runner.19.0 $web19 test_js.20.0 common.19.0" ;;
    19.4 | 20.0) patches="bus.20.0 $web20 test_js.20.0 common.19.0" ;;
    20.1) patches="bus.20.0 $web20 test_js.saas-20.1 common.saas-20.1" ;;
    *) patches= ;;
esac
if [[ ! $patches ]] && ((major < 20 || major == 20 && minor < 2)); then
    echo "no multi-window runner for version $major.$minor" \
        "(supported: 18.0, 19.0, saas-19.2 and later)" >&2
    exit 1
fi
patch_files=()
for patch in ${patches:+config.20.0 $patches}; do
    patch_files+=("$here/patches/$patch.patch")
done
files=(addons/web/tests/test_js.py)
if [[ $patches ]]; then
    files+=($(git apply --numstat "${patch_files[@]}" | cut -f3 | sort -u))
fi

if [[ $revert ]]; then
    git checkout HEAD -- "${files[@]}"
    exit
fi
if [[ $patches ]] && ! git apply -R --check --exclude=addons/web/tests/test_js.py \
    "${patch_files[@]}" 2> /dev/null; then
    if ! git diff --quiet HEAD -- "${files[@]}"; then
        echo "uncommitted changes in: ${files[*]} (a partial run? --revert first)" >&2
        exit 1
    fi
    # 3-way: the branch may have moved since the patch was made
    if ! git apply -3 "${patch_files[@]}"; then
        if [[ $(git ls-files -u) ]]; then
            echo "conflicts: resolve them keeping the patch's intent," \
                "unstage the files (git reset), then run again" >&2
        else
            echo "applying the multi-window runner failed (see above)" >&2
        fi
        exit 1
    fi
    git reset -q -- "${files[@]}"
    echo "applied the multi-window runner"
fi
sed -i 's/&timeout=15000//' addons/web/tests/test_js.py
echo "ready: run with --test-tags '/web:WebSuite.test_unit_desktop[windows=<n>,@<addon>]'," \
    "revert with --revert"
