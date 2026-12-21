#!/bin/bash
set -eu
source "$(dirname "$0")/env.sh"
D="$LAB_ROOT/hdfs"
case "$1" in
init)
  mkdir -p "$D"
  cp "$HADOOP_HOME/etc/hadoop/log4j.properties" "$HADOOP_CONF_DIR/"
  cat > "$HADOOP_CONF_DIR/core-site.xml" <<EOF
<configuration>
<property><name>fs.defaultFS</name><value>hdfs://127.0.0.1:19000</value></property>
<property><name>hadoop.tmp.dir</name><value>$D/runtime</value></property>
</configuration>
EOF
  cat > "$HADOOP_CONF_DIR/hdfs-site.xml" <<EOF
<configuration>
<property><name>dfs.namenode.name.dir</name><value>file://$D/name</value></property>
<property><name>dfs.datanode.data.dir</name><value>file://$D/data</value></property>
<property><name>dfs.replication</name><value>1</value></property>
<property><name>dfs.namenode.http-address</name><value>127.0.0.1:19870</value></property>
<property><name>dfs.datanode.address</name><value>127.0.0.1:19866</value></property>
<property><name>dfs.datanode.ipc.address</name><value>127.0.0.1:19867</value></property>
<property><name>dfs.datanode.http.address</name><value>127.0.0.1:19864</value></property>
<property><name>dfs.namenode.datanode.registration.ip-hostname-check</name><value>false</value></property>
</configuration>
EOF
  if [[ ! -e "$D/name" && ! -e "$D/data" ]]; then
    hdfs namenode -format -nonInteractive
  else
    test -s "$D/name/current/VERSION" || { echo 'Unexpected existing HDFS state'; exit 1; }
  fi ;;
start)
  test -s "$D/name/current/VERSION"
  hdfs --daemon start namenode
  hdfs --daemon start datanode
  hdfs dfsadmin -safemode wait
  hdfs dfsadmin -report | grep 'Live datanodes (1)'
  hdfs dfs -mkdir -p /movies/events ;;
stop)
  hdfs --daemon stop datanode
  hdfs --daemon stop namenode ;;
*) echo 'init | start | stop'; exit 2 ;;
esac
