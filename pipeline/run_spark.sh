#!/bin/bash
# 사용법: run_spark.sh <script.py> [인자...]   (hw2-master에서 ubuntu 사용자로 실행, YARN client 모드)
# Hadoop 데몬은 JDK 25로 그대로 돌고, Spark(드라이버·AM·실행기)만 JDK 21로 실행한다.
# Spark 4.1.1에 포함된 Hadoop 클라이언트가 JDK 25에서 Subject.getSubject 오류로 시작하지 못하기 때문이다.
# 환경 변수: NEXEC(실행기 수, 기본 3) ECORES(실행기당 코어, 2) EMEM(실행기 JVM 메모리, 2g) EOVER(JVM 밖 메모리, 512m) DMEM(드라이버, 4g)
#   pandas UDF를 쓰는 단계는 파이썬 작업 프로세스가 JVM 밖 메모리를 쓰므로 EMEM=1200m EOVER=1800m 로 실행한다(노드당 YARN 한도 4096MB).
J21=/usr/lib/jvm/java-21-openjdk-amd64
export JAVA_HOME=$J21
export HADOOP_HOME=/opt/hadoop
export HADOOP_CONF_DIR=$HADOOP_HOME/etc/hadoop
export SPARK_HOME=/usr/local/lib/python3.12/dist-packages/pyspark
export PYSPARK_PYTHON=/usr/bin/python3
export PATH=$J21/bin:$HADOOP_HOME/bin:$SPARK_HOME/bin:$PATH
S=$1; shift
exec spark-submit --master yarn --deploy-mode client \
  --num-executors ${NEXEC:-3} --executor-cores ${ECORES:-2} --executor-memory ${EMEM:-2g} \
  --driver-memory ${DMEM:-4g} --conf spark.driver.maxResultSize=2g \
  --conf spark.executor.memoryOverhead=${EOVER:-512m} --conf spark.yarn.am.memory=512m \
  --conf spark.executorEnv.JAVA_HOME=$J21 --conf spark.yarn.appMasterEnv.JAVA_HOME=$J21 \
  --conf spark.sql.adaptive.enabled=true --conf spark.ui.showConsoleProgress=false \
  --conf spark.yarn.archive=hdfs:///project/spark-jars.zip \
  "$S" "$@"
