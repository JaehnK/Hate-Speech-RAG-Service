#!/usr/bin/env bash
# Deploy one Cloud Run service: start the new revision without traffic, check it, switch,
# check the live site, and go back to the previous revision if that check fails.
#   deploy_cloud_run.sh SERVICE IMAGE HEALTH_PATH      (needs PROJECT and REGION)
set -euo pipefail

service=$1 image=$2 path=$3
live="https://hatescope.jaehunk.com$path"
run=(--project "$PROJECT" --region "$REGION")

check() {
  curl --fail --silent --show-error --output /dev/null --max-time 60 --retry 5 --retry-delay 5 --retry-all-errors "$1"
}

previous=$(gcloud run services describe "$service" "${run[@]}" --format=json \
  | jq -r '[.status.traffic[] | select((.percent // 0) > 0)] | max_by(.percent).revisionName')
echo "live now: $previous"

gcloud run deploy "$service" --image "$image" --no-traffic --tag candidate "${run[@]}" --quiet
candidate=$(gcloud run services describe "$service" "${run[@]}" --format=json \
  | jq -r '.status.traffic[] | select(.tag == "candidate") | .url')
check "$candidate$path"
echo "candidate is healthy"

gcloud run services update-traffic "$service" --to-latest "${run[@]}" --quiet
if ! check "$live"; then
  echo "::error::$service failed on the live site, going back to $previous"
  gcloud run services update-traffic "$service" --to-revisions "$previous=100" "${run[@]}" --quiet
  exit 1
fi
echo "live: $image"
