#!/bin/bash
set -eu
source "$(dirname "$0")/env.sh"
mkdir -p target
out=$(mktemp -d "$TMPDIR/build.XXXXXX")
trap 'rm -rf "$out"' EXIT
mkdir "$out/shared" "$out/batch"
compiler() { java -cp "$SPARK_HOME/jars/*" scala.tools.nsc.Main "$@"; }
lib=$(ls "$SPARK_HOME"/jars/scala-library-2.13.*.jar)
compiler -classpath "$lib" -d "$out/shared" shared/*.scala
compiler -classpath "$out/shared:$SPARK_HOME/jars/*" -d "$out/batch" batch/*.scala
jar cf target/movies.jar -C "$out/shared" . -C "$out/batch" .
