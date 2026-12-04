#!/bin/bash
# 컨테이너 시작 시 SSH 서버를 띄우고, 컨테이너가 종료되지 않도록 대기한다.
service ssh start
exec sleep infinity
