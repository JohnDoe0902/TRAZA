#!/usr/bin/env bash
# Prepara una máquina Ubuntu nueva para TRAZA. Se corre una sola vez.
# Probado en Azure con Ubuntu 24.04. Sirve en cualquier Ubuntu 22.04 o 24.04.
#
# Uso: bash scripts/servidor/preparar.sh
#
# Instala Docker y abre los puertos 80 y 443 en el firewall de la máquina.
# Si hay poca memoria agrega 2 GB de swap para que la imagen se pueda construir.

set -euo pipefail

if [[ $EUID -eq 0 ]]; then
    echo "Córrelo con tu usuario normal. El script pide sudo cuando lo necesita."
    exit 1
fi

echo "[1/4] Instalando Docker"
if ! command -v docker >/dev/null 2>&1; then
    sudo apt-get update -y
    sudo apt-get install -y ca-certificates curl git
    sudo install -m 0755 -d /etc/apt/keyrings
    sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    sudo chmod a+r /etc/apt/keyrings/docker.asc
    # shellcheck source=/dev/null
    codename="$(. /etc/os-release && echo "${VERSION_CODENAME}")"
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${codename} stable" \
        | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
    sudo apt-get update -y
    sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
else
    echo "    Docker ya estaba instalado"
fi
sudo usermod -aG docker "$USER"
sudo systemctl enable --now docker

echo "[2/4] Abriendo los puertos 80 y 443"
# Algunas nubes como Oracle traen iptables que rechaza todo salvo SSH. En Azure no cambia nada
if command -v iptables >/dev/null 2>&1; then
    for rule in "tcp 80" "tcp 443" "udp 443"; do
        read -r proto port <<<"$rule"
        if ! sudo iptables -C INPUT -p "$proto" --dport "$port" -j ACCEPT 2>/dev/null; then
            sudo iptables -I INPUT 1 -p "$proto" --dport "$port" -j ACCEPT
        fi
    done
    if command -v netfilter-persistent >/dev/null 2>&1; then
        sudo netfilter-persistent save
    fi
fi
if command -v ufw >/dev/null 2>&1 && grep -q "Status: active" <<<"$(sudo ufw status)"; then
    sudo ufw allow 80/tcp
    sudo ufw allow 443
fi

echo "[3/4] Revisando la memoria"
mem_mb=$(awk '/MemTotal/ {print int($2 / 1024)}' /proc/meminfo)
if [[ $mem_mb -lt 2048 && -z "$(swapon --show)" ]]; then
    sudo fallocate -l 2G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
    sudo swapon /swapfile
    echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab >/dev/null
    echo "    Swap de 2 GB creado (la máquina tiene ${mem_mb} MB)"
else
    echo "    Memoria suficiente (${mem_mb} MB)"
fi

echo "[4/4] Listo"
echo
echo "Ahora:"
echo "  1. Cierra la sesión SSH y vuelve a entrar para usar docker sin sudo."
echo "  2. Crea el .env del servidor (ver docs/servidor.md)."
echo "  3. Corre: bash scripts/servidor/desplegar.sh"
echo
echo "Abre también 80 y 443 en el firewall de la nube. En Azure es el grupo de seguridad de red (ver docs/servidor.md)."
