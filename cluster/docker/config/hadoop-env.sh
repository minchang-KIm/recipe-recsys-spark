# HW2: SSH로 원격 기동되는 데몬도 같은 JAVA_HOME을 사용하도록 명시한다.
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64
export HADOOP_HOME=/opt/hadoop
export HADOOP_CONF_DIR=${HADOOP_HOME}/etc/hadoop
export HADOOP_LOG_DIR=${HADOOP_HOME}/logs
export HADOOP_SSH_OPTS="-o StrictHostKeyChecking=accept-new -o ConnectTimeout=10"
