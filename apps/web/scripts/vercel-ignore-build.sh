#!/bin/sh
# Vercel Ignored Build Step for apps/web.
# Exit 0 -> skip build; Exit 1 -> proceed with build.
# Always clamp git errors to exit 1 so Vercel builds rather than failing the step.

set -u

branch="${VERCEL_GIT_COMMIT_REF:-}"
case "${branch}" in
  paper-state|paper-market-data)
    echo "Skipping Vercel build for orphan PAPER data branch: ${branch}"
    exit 0
    ;;
esac

if [ "${VERCEL_ENV:-}" = "production" ]; then
  echo "Proceeding with Vercel build for production environment."
  exit 1
fi

prev="${VERCEL_GIT_PREVIOUS_SHA:-}"
if [ -z "${prev}" ]; then
  echo "No VERCEL_GIT_PREVIOUS_SHA provided; proceeding with build."
  exit 1
fi

if ! git rev-parse --verify "${prev}^{commit}" >/dev/null 2>&1; then
  echo "Previous commit ${prev} not available in checkout; proceeding with build."
  exit 1
fi

git diff --quiet "${prev}" HEAD -- .
status=$?
if [ "${status}" -eq 0 ]; then
  echo "No changes under apps/web since ${prev}; skipping Vercel build."
  exit 0
fi

echo "Changes detected under apps/web (or git diff returned ${status}); proceeding with build."
exit 1
