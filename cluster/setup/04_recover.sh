#!/bin/bash
# 디스크 부족으로 멈춘 뒤 복구: Spark 작업이 남긴 임시 파일을 지우고 HDFS/YARN 상태를 점검한다. (ubuntu 사용자)
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64
export HADOOP_HOME=/opt/hadoop
export PATH=$HADOOP_HOME/bin:$HADOOP_HOME/sbin:$PATH
for h in ubuntu-s1 ubuntu-s2 ubuntu-s3; do
  ssh -o StrictHostKeyChecking=no $h 'd=$(ls -d /tmp/hadoop-*/nm-local-dir 2>/dev/null); echo "$(hostname) before: $(du -sh $d 2>/dev/null | cut -f1)"; rm -rf $d/usercache/*/appcache/* $d/usercache/*/filecache/* 2>/dev/null; echo "$(hostname) after: $(du -sh $d 2>/dev/null | cut -f1) / free $(df -h / | tail -1 | awk "{print \$4}")"'
done
rm -rf /tmp/spark-* /tmp/blockmgr-* 2>/dev/null
start-dfs.sh 2>&1 | tail -3
start-yarn.sh 2>&1 | tail -2
sleep 25
jps | sort -k2
hdfs dfsadmin -safemode get 2>/dev/null
hdfs dfsadmin -report 2>/dev/null | grep -E "Live datanodes|Missing blocks|Under replicated|corrupt" | head -6
yarn node -list 2>/dev/null | grep -E "Total Nodes|RUNNING"
hdfs fsck /project 2>/dev/null | grep -E "Status|Corrupt blocks|Missing blocks|Total size|Total files" | head -6
hdfs dfs -ls /project/recsys /project/recsys/parquet 2>/dev/null
