#!/bin/bash
set -eu
source "$(dirname "$0")/env.sh"
source_dir=${1:-$LAB_ROOT/dist/ml-32m}
base=${DATA_URI:-hdfs://127.0.0.1:19000/movies}
dest="$base/raw/ml-32m"
verify() {
  local actual
  actual=$(md5 -q "$source_dir/$1.csv")
  [[ "$actual" == "$2" ]] || { echo "Invalid $1"; exit 1; }
  echo "$1 $actual"
}
verify links 8f033867bcb4e6be8792b21468b4fa6e
verify movies 0df90835c19151f9d819d0822e190797
verify ratings cf12b74f9ad4b94a011f079e26d4270a
verify tags 963bf4fa4de6b8901868fddd3eb54567
shasum -a 256 "$source_dir"/*.csv
hdfs dfs -mkdir -p "$base/raw"
if ! hdfs dfs -test -e "$dest"; then
  staging="$base/raw/.import-$$"
  hdfs dfs -mkdir "$staging"
  hdfs dfs -put "$source_dir"/{links,movies,ratings,tags}.csv "$staging/"
  hdfs dfs -mv "$staging" "$dest"
fi
for file in links movies ratings tags; do
  test "$(hdfs dfs -cat "$dest/$file.csv" | md5 -q)" = "$(md5 -q "$source_dir/$file.csv")"
done
hdfs dfs -ls "$dest"
echo VERIFIED
