#!/bin/bash
# Spark jar 묶음을 HDFS에 한 번 올려 두고(매 실행마다 업로드하지 않도록), YARN에서 간단한 작업으로 동작을 확인한다.
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64
export HADOOP_HOME=/opt/hadoop
export PATH=$HADOOP_HOME/bin:$PATH
SPARK_HOME=/usr/local/lib/python3.12/dist-packages/pyspark
hdfs dfsadmin -safemode get 2>/dev/null
hdfs dfs -mkdir -p /project/recsys/raw 2>/dev/null
if ! hdfs dfs -test -e /project/spark-jars.zip 2>/dev/null; then
  cd $SPARK_HOME/jars && python3 -c "import shutil;shutil.make_archive('/tmp/spark-jars','zip','.')" && hdfs dfs -put -f /tmp/spark-jars.zip /project/spark-jars.zip 2>/dev/null
fi
hdfs dfs -ls /project 2>/dev/null
cat > /tmp/smoke.py <<'EOF'
from pyspark.sql import SparkSession, functions as F
s = SparkSession.builder.appName("smoke").getOrCreate()
s.sparkContext.setLogLevel("WARN")
df = s.range(0, 30000000, 1, 12).withColumn("k", F.col("id") % 1000)
print("SMOKE groups=", df.groupBy("k").count().count(), "spark=", s.version,
      "executors=", s.sparkContext._jsc.sc().getExecutorMemoryStatus().size() - 1,
      "java=", s.sparkContext._jvm.System.getProperty("java.version"))
s.stop()
EOF
bash /tmp/run_spark.sh /tmp/smoke.py 2>&1 | grep -vE "WARNING: (A terminally|sun.misc|Please consider)" | tail -25
