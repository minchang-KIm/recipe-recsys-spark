#!/bin/bash
# 각 노드에 PySpark 실행용 파이썬 환경 설치 (root로 실행). 모든 노드의 패키지 버전을 같게 맞춘다.
#   사용법: 02_install_python.sh [master]   master를 주면 드라이버에 필요한 pyspark, matplotlib, seaborn, 한글 글꼴까지 설치
# archive.ubuntu.com 접속이 불안정해 국내 미러(mirror.kakao.com)로 바꾼다. 원본은 .bak으로 보관.
export DEBIAN_FRONTEND=noninteractive
SRC=/etc/apt/sources.list.d/ubuntu.sources
[ -f $SRC.bak ] || cp $SRC $SRC.bak
sed -i 's|http://archive.ubuntu.com/ubuntu/|http://mirror.kakao.com/ubuntu/|; s|http://security.ubuntu.com/ubuntu/|http://mirror.kakao.com/ubuntu/|' $SRC
PIP="pip3 install -q --break-system-packages --ignore-installed -i https://mirror.kakao.com/pypi/simple"
rc=1
for i in 1 2 3; do
  apt-get update -qq >/tmp/apt_up.log 2>&1
  apt-get install -y -qq --no-install-recommends python3 python3-pip openjdk-21-jre-headless >/tmp/apt_py.log 2>&1 && { rc=0; break; }
done
$PIP numpy==2.5.5 pandas==3.1.1 pyarrow==26.0.1 scipy==1.18.1 >/tmp/pip_py.log 2>&1; rc2=$?
if [ "$1" = "master" ]; then
  apt-get install -y -qq --no-install-recommends fonts-nanum >>/tmp/apt_py.log 2>&1
  pip3 install -q --break-system-packages -i https://mirror.kakao.com/pypi/simple pyspark==4.1.1 matplotlib seaborn >>/tmp/pip_py.log 2>&1
fi
echo "$(hostname) apt=$rc pip=$rc2 $(python3 -c 'import sys,numpy,pandas,pyarrow,scipy;print("python",sys.version.split()[0],"numpy",numpy.__version__,"pandas",pandas.__version__,"pyarrow",pyarrow.__version__,"scipy",scipy.__version__)' 2>&1 | tail -1)"
