#!/bin/bash
set -eu
source "$(dirname "$0")/env.sh"
main=$1; shift
base=${DATA_URI:-hdfs://127.0.0.1:19000/movies}
if [[ "${MASTER:-local[2]}" != local* ]]; then unset SPARK_LOCAL_IP; fi
opts=()
if [[ "$main" == movies.Publish ]]; then
  opts=(--driver-class-path "$LAB_ROOT/dist/sqlite.jar")
fi
exec spark-submit ${opts[@]+"${opts[@]}"} --master "${MASTER:-local[2]}" --driver-memory "${HEAP:-4g}" \
  --conf spark.ui.enabled=false \
  --conf spark.eventLog.enabled=true --conf "spark.eventLog.dir=$base/events" \
  --conf "spark.sql.shuffle.partitions=${PARTITIONS:-8}" --conf spark.sql.session.timeZone=UTC \
  --class "$main" target/movies.jar "$base" "$@"
