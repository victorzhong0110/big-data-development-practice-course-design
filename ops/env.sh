#!/bin/bash
# Source before starting the toolchain. Keep all mutable state on the lab volume.
set -eu
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
: "${LAB_ROOT:=/Volumes/MovieLab}"
[[ -d "$LAB_ROOT" && "$ROOT" == "$LAB_ROOT/"* ]] || { echo 'Mount the lab volume and use its checkout' >&2; exit 1; }
export LAB_ROOT ROOT
export HOME="$LAB_ROOT/home" TMPDIR="$LAB_ROOT/tmp" XDG_CACHE_HOME="$LAB_ROOT/home/.cache"
export JAVA_HOME="${LAB_JAVA_HOME:-$(/usr/libexec/java_home -v 17)}"
export SPARK_HOME="$LAB_ROOT/dist/spark-4.3.0-bin-hadoop3" HADOOP_HOME="$LAB_ROOT/dist/hadoop-3.5.0"
export HADOOP_CONF_DIR="$LAB_ROOT/conf" SPARK_LOCAL_DIRS="$LAB_ROOT/tmp/shuffle"
export HADOOP_LOG_DIR="$LAB_ROOT/logs" HADOOP_PID_DIR="$LAB_ROOT/pids"
export SPARK_LOCAL_IP=127.0.0.1 SPARK_LOG_DIR="$LAB_ROOT/logs"
export JAVA_TOOL_OPTIONS="-Duser.home=$HOME -Djava.io.tmpdir=$TMPDIR -XX:-UsePerfData -Djava.net.preferIPv4Stack=true"
export PATH="$JAVA_HOME/bin:$SPARK_HOME/bin:$HADOOP_HOME/bin:$PATH"
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
export HADOOP_HEAPSIZE_MAX=1024
mkdir -p "$TMPDIR" "$HOME" "$HADOOP_CONF_DIR" "$SPARK_LOCAL_DIRS" "$HADOOP_LOG_DIR" "$HADOOP_PID_DIR"
cd "$ROOT"
