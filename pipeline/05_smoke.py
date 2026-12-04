# -*- coding: utf-8 -*-
# Spark on YARN 동작 확인
#   (1) 3,000만 행을 1,000개 그룹으로 집계
#   (2) 모든 실행기에서 pandas UDF가 도는지, 파이썬 패키지 버전이 같은지, 공통 모듈(recsys_common.py)을 import할 수 있는지 확인
from pyspark.sql import functions as F
from recsys_common import get_spark
s = get_spark("recsys-05-smoke")
df = s.range(0, 30000000, 1, 12).withColumn("k", F.col("id") % 1000)
print("SMOKE groups=", df.groupBy("k").count().count(), "spark=", s.version,
      "executors=", s.sparkContext._jsc.sc().getExecutorMemoryStatus().size() - 1,
      "java=", s.sparkContext._jvm.System.getProperty("java.version"))

def probe(batches):
    import socket, sys, numpy, pandas, scipy, pyarrow
    import recsys_common                      # 드라이버가 addPyFile로 배포한 공통 모듈
    for pdf in batches:
        yield pandas.DataFrame({"host": [socket.gethostname()], "python": [sys.version.split()[0]], "numpy": [numpy.__version__],
                                "pandas": [pandas.__version__], "scipy": [scipy.__version__], "pyarrow": [pyarrow.__version__],
                                "common": ["ok(K=%d)" % recsys_common.K], "n": [len(pdf)]})
r = (s.range(0, 120000, 1, 12).mapInPandas(probe, "host string, python string, numpy string, pandas string, scipy string, pyarrow string, common string, n long")
     .groupBy("host", "python", "numpy", "pandas", "scipy", "pyarrow", "common").agg(F.sum("n").alias("rows")).orderBy("host").collect())
for x in r:
    print("SMOKE pandas UDF @%s python=%s numpy=%s pandas=%s scipy=%s pyarrow=%s recsys_common=%s rows=%d" % (
        x["host"], x["python"], x["numpy"], x["pandas"], x["scipy"], x["pyarrow"], x["common"], x["rows"]))
s.stop()
