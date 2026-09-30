#!/bin/sh
# Generates a self-signed dev certificate on first boot so the stack comes
# up anywhere. Devops: mount real certs at /etc/nginx/certs/ and this is skipped.
set -e

CERT_DIR=/etc/nginx/certs
mkdir -p "$CERT_DIR"

if [ ! -f "$CERT_DIR/tls.crt" ] || [ ! -f "$CERT_DIR/tls.key" ]; then
  echo "Generating self-signed dev certificate..."
  openssl req -x509 -newkey rsa:2048 -nodes \
    -keyout "$CERT_DIR/tls.key" -out "$CERT_DIR/tls.crt" -days 365 \
    -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
fi

exec nginx -g "daemon off;"
