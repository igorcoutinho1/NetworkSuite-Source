#!/usr/bin/env bash
# Este script é executado exclusivamente em um contêiner efêmero da validação.
set -euo pipefail
test -f /pacote/NetworkDiagnosticSuite-Linux-x86_64.tar.gz
if command -v apt-get >/dev/null; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install --no-install-recommends -y \
      libgl1 libegl1 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0 libxcb-icccm4 \
      libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0 libxcb-render-util0 libxrender1 \
      libfontconfig1 libglib2.0-0t64 fonts-dejavu-core iputils-ping traceroute \
      network-manager xvfb xauth tar gzip
else
    dnf install -y --setopt=install_weak_deps=False \
      libglvnd-glx libglvnd-egl libxkbcommon-x11 libxcb xcb-util-cursor xcb-util-keysyms \
      xcb-util-renderutil xcb-util-wm xcb-util-image libXrender fontconfig glib2 dbus-libs \
      dejavu-sans-fonts iputils traceroute NetworkManager xorg-x11-server-Xvfb xorg-x11-xauth tar gzip
fi
cd "$(mktemp -d)"
tar -xzf /pacote/NetworkDiagnosticSuite-Linux-x86_64.tar.gz
sha256sum -c SHA256SUMS
nmcli --version
export QT_QPA_PLATFORM=xcb
export DISPLAY=:91
Xvfb "$DISPLAY" -nolisten tcp -screen 0 1280x800x24 &
xpid=$!
trap 'kill "$xpid" 2>/dev/null || true' EXIT
for attempt in {1..40}; do
    if [[ -S /tmp/.X11-unix/X91 ]]; then break; fi
    sleep .2
done
args=(--verificar-loopback)
if [[ -n "${NDS_PIN:-}" ]]; then
    args+=(--sha256-chave "$NDS_PIN")
fi
timeout 50 ./NetworkDiagnosticSuite "${args[@]}"
