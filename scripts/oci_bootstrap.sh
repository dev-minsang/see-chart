#!/usr/bin/env bash
# Oracle Cloud 상시 무료 ARM VM(VM.Standard.A1.Flex, Ubuntu 24.04) 최초 1회 설정.
# 사용: ssh ubuntu@<VM_IP> 'bash -s' < scripts/oci_bootstrap.sh
set -euo pipefail

sudo timedatectl set-timezone Asia/Seoul

# make: 저장소 Makefile(make env/up 등), git: 저장소 받기
sudo apt-get update && sudo apt-get install -y make git python3

# Docker Engine + compose 플러그인 (공식 apt 저장소)
if ! command -v docker >/dev/null; then
  sudo apt-get update
  sudo apt-get install -y ca-certificates curl
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
  sudo apt-get update
  sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  sudo usermod -aG docker "$USER"
fi

# 컨테이너 로그가 디스크를 채우지 않게
sudo tee /etc/docker/daemon.json >/dev/null <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "20m", "max-file": "3" } }
JSON
sudo systemctl restart docker

# 보안: 외부에 여는 포트는 SSH(22)뿐. Airflow UI·MariaDB는 127.0.0.1 바인딩 + SSH 터널로 접속.
# (OCI 보안 목록/NSG에서도 22만 열어 둔다)

# 자동 보안 업데이트
sudo apt-get install -y unattended-upgrades
echo "완료. 다시 로그인한 뒤 README의 '최초 기동' 순서를 따르세요."
