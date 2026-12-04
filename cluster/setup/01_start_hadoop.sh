#!/bin/bash
# HW2 클러스터의 HDFS, YARN을 다시 띄우고 상태를 확인한다 (포맷 없음, 기존 데이터 유지)
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64
export HADOOP_HOME=/opt/hadoop
export PATH=$HADOOP_HOME/bin:$HADOOP_HOME/sbin:$PATH
echo "== yarn/hdfs 설정"
grep -E -A1 "memory-mb|vcores|replication|\.dir<|pmem|vmem" $HADOOP_HOME/etc/hadoop/yarn-site.xml $HADOOP_HOME/etc/hadoop/hdfs-site.xml $HADOOP_HOME/etc/hadoop/mapred-site.xml | grep -E "name|value" | sed 's/^.*xml[:-]\s*//'
echo "== start"
start-dfs.sh 2>&1 | tail -5
start-yarn.sh 2>&1 | tail -5
sleep 15
jps
hdfs dfsadmin -safemode get
hdfs dfsadmin -report 2>/dev/null | grep -E "Live datanodes|DFS Remaining:|DFS Used:" | head -4
yarn node -list 2>/dev/null | tail -5
hdfs dfs -ls / 2>/dev/null
hdfs dfs -du -s -h / 2>/dev/null
