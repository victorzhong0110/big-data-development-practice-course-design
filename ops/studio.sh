#!/bin/bash
set -eu
source "$(dirname "$0")/env.sh"
test -f "$LAB_ROOT/releases/$1.sqlite"
jar="$LAB_ROOT/dist/sqlite.jar"
echo "a3f53a2aa15ae9425a9e793bbe9c8e5288febeb4b65ef5c1a4e80d4c2045cf08  $jar" | shasum -a 256 -c -
mkdir -p target/view
javac --release 17 -d target/view service/Studio.java
exec java -Xmx512m -Dorg.sqlite.tmpdir="$TMPDIR" -cp "target/view:$jar" Studio "$LAB_ROOT/releases/$1.sqlite" "$LAB_ROOT/releases/${SESSION:-feedback}.db" "${PORT:-18766}"
