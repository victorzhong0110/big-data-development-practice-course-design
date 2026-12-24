#!/bin/bash
set -eu
export SPARK_LOCAL_IP=127.0.0.1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
jars="${SPARK_HOME:?set SPARK_HOME to Spark 4.3.0}/jars/*"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
java -cp "$jars" scala.tools.nsc.Main -classpath "$jars" -d "$out" research/ImplicitStudy.scala
java -XX:ActiveProcessorCount=5 -Xmx5g -Dspark.ui.enabled=false -Dspark.master='local[4]' \
  -Dspark.sql.shuffle.partitions=48 -cp "$out:$jars" movies.ImplicitStudy "$@"
