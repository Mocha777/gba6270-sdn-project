#!/bin/bash
# rollback.sh (complete): go back to an earlier, tagged policy version.
#   ./rollback.sh policy-v1            (normal mode, through the controller)
#   ./rollback.sh policy-v1 --qos on   (extra options are passed to apply_policy.py)
# Steps: take policies/policy.json from the Git tag -> validate -> apply -> verify.
# In fallback (--direct) mode the script uses sudo for the apply step automatically.
set -e
cd "$(dirname "$0")"
TAG="$1"; shift || true
if [ -z "$TAG" ]; then echo "usage: ./rollback.sh <git-tag> [apply options]"; git tag -l 'policy-v*'; exit 2; fi
git rev-parse -q --verify "refs/tags/$TAG" >/dev/null || { echo "No Git tag '$TAG'. Tags: $(git tag -l 'policy-v*' | tr '\n' ' ')"; exit 2; }
mkdir -p logs
FILE="logs/rollback_${TAG}.json"

POLICY_PATH="policies/policy.json"
if ! git cat-file -e "$TAG:$POLICY_PATH" 2>/dev/null; then
  POLICY_PATH="policies/${TAG}.json"
fi

git cat-file -e "$TAG:$POLICY_PATH" 2>/dev/null || {
  echo "No policy file found in tag '$TAG'"
  exit 2
}

git show "$TAG:$POLICY_PATH" > "$FILE"
echo "== 1/3 validate $TAG"
python3 validate_policy.py "$FILE"
echo "== 2/3 apply $TAG"
MODE=$(python3 -c "import json;print(json.load(open('logs/lab_state.json'))['mode'])")
if [ "$MODE" = "direct" ]; then sudo python3 apply_policy.py --direct "$FILE" "$@"; else python3 apply_policy.py "$FILE" "$@"; fi
echo "== 3/3 verify $TAG"
python3 verify.py --label rollback
