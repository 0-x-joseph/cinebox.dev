#!/bin/sh

set -e

CERT_DIR=/etc/nginx/certs
mkdir -p "$CERT_DIR"

if [ ! -f "$CERT_DIR/tls.crt" ] || [ ! -f "$CERT_DIR/tls.key" ]; then
  echo "Generating self-signed dev certificate..."
  subject_alt_names="DNS:localhost,IP:127.0.0.1${LAN_IP:+,IP:$LAN_IP}"
  openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$CERT_DIR/tls.key" -out "$CERT_DIR/tls.crt" -days 365 \
    -subj "/CN=localhost" -addext "subjectAltName=$subject_alt_names"
fi

exec nginx -g "daemon off;"
