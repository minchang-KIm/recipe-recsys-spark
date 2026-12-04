# HW2 Hadoop 노드 이미지 (hw2-hadoop:3.5.0)
# 실험에 쓴 이미지의 빌드 기록(image_history.txt, docker history 출력)을 그대로 옮겨 적은 파일이다.
# 이 파일로 이미지를 다시 빌드해 보지는 않았다.
# 준비: 같은 폴더에 hadoop-3.5.0.tar.gz (https://hadoop.apache.org/releases.html), entrypoint.sh, config/
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive TZ=Asia/Seoul
RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-25-jdk-headless openssh-server openssh-client sudo nano \
        net-tools iputils-ping rsync procps less tzdata ca-certificates \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*
RUN echo 'ubuntu ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/ubuntu && chmod 440 /etc/sudoers.d/ubuntu \
    && mkdir -p /run/sshd
ARG HADOOP_VERSION=3.5.0
COPY hadoop-3.5.0.tar.gz /tmp/
RUN tar -xzf /tmp/hadoop-${HADOOP_VERSION}.tar.gz -C /opt \
    && rm /tmp/hadoop-${HADOOP_VERSION}.tar.gz \
    && ln -sfn /opt/hadoop-${HADOOP_VERSION} /opt/hadoop \
    && rm -rf /opt/hadoop/share/doc \
    && mkdir -p /data/HDFS \
    && chown -R ubuntu:ubuntu /opt/hadoop-${HADOOP_VERSION} /opt/hadoop /data
COPY --chown=ubuntu:ubuntu config/ /opt/hadoop/etc/hadoop/
USER ubuntu
# 모든 노드가 같은 키를 갖도록 이미지 안에서 키를 만들어 노드 간 비밀번호 없는 SSH를 연다
RUN { echo ''; \
      echo '### HW2 Hadoop env'; \
      echo 'export JAVA_HOME=/usr/lib/jvm/java-25-openjdk-amd64'; \
      echo 'export HADOOP_HOME=/opt/hadoop'; \
      echo 'export HADOOP_CONF_DIR=$HADOOP_HOME/etc/hadoop'; \
      echo 'export HADOOP_MAPRED_HOME=$HADOOP_HOME'; \
      echo 'export HADOOP_HDFS_HOME=$HADOOP_HOME'; \
      echo 'export YARN_HOME=$HADOOP_HOME'; \
      echo 'export PATH=$HADOOP_HOME/bin:$HADOOP_HOME/sbin:$PATH'; \
    } >> /home/ubuntu/.bashrc \
    && mkdir -p /home/ubuntu/.ssh && chmod 700 /home/ubuntu/.ssh \
    && ssh-keygen -t ed25519 -N '' -f /home/ubuntu/.ssh/id_ed25519 -q \
    && cp /home/ubuntu/.ssh/id_ed25519.pub /home/ubuntu/.ssh/authorized_keys \
    && chmod 600 /home/ubuntu/.ssh/authorized_keys
USER root
RUN sed -n '/### HW2 Hadoop env/,$p' /home/ubuntu/.bashrc > /etc/profile.d/hadoop.sh
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
WORKDIR /home/ubuntu
EXPOSE 22 8042 8088 9864 9870
ENTRYPOINT ["/entrypoint.sh"]
