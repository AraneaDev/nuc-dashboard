#!/usr/bin/env bash
# Issue the dashboard's HTTPS certificate from a small local CA, so phones that
# trust the CA can install the PWA.
#
#   scripts/make-certs.sh [LAN_IP]
#
# The CA is created once (10 years) and is name-constrained to this LAN's subnet
# and localhost, so trusting it on a phone can't be abused for other sites.
# The server certificate lasts 397 days (iOS rejects longer); re-run to renew,
# then restart the dashboard. Install ~/.nuc-dashboard/ca/ca.crt on each phone
# (the dashboard also serves it at /ca.crt).
set -euo pipefail

BASE="${NUCDASH_HOME:-$HOME/.nuc-dashboard}"
CA_DIR="$BASE/ca"
CERT_DIR="$BASE/certs"

# LAN address: argument, else the source address of the default route
IP="${1:-$(ip -4 route get 1.1.1.1 | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}')}"
PREFIX="$(ip -4 -o addr show | awk -v ip="$IP" '$4 ~ "^"ip"/" {split($4, a, "/"); print a[2]}')"
PREFIX="${PREFIX:-24}"
NETWORK="$(python3 -c "import ipaddress; n = ipaddress.ip_network('$IP/$PREFIX', strict=False); print(n.network_address, n.netmask)")"
read -r NET_ADDR NET_MASK <<< "$NETWORK"

mkdir -p "$CA_DIR" "$CERT_DIR"
chmod 700 "$CA_DIR"
umask 077

if [[ ! -f "$CA_DIR/ca.key" ]]; then
    echo "Creating the local CA for $NET_ADDR/$NET_MASK"
    openssl genrsa -out "$CA_DIR/ca.key" 3072 2>/dev/null
    openssl req -x509 -new -key "$CA_DIR/ca.key" -sha256 -days 3650 \
        -subj "/O=NUC Dashboard/CN=NUC Dashboard local CA" \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "subjectKeyIdentifier=hash" \
        -addext "nameConstraints=critical,permitted;IP:$NET_ADDR/$NET_MASK,permitted;IP:127.0.0.1/255.255.255.255,permitted;DNS:localhost" \
        -out "$CA_DIR/ca.crt"
    chmod 644 "$CA_DIR/ca.crt"
fi

# Keep whatever certificate was there before, once
if [[ -f "$CERT_DIR/cert.pem" && ! -f "$CERT_DIR/cert.pem.selfsigned" ]] \
    && openssl x509 -in "$CERT_DIR/cert.pem" -noout -issuer | grep -qv "local CA"; then
    cp "$CERT_DIR/cert.pem" "$CERT_DIR/cert.pem.selfsigned"
    cp "$CERT_DIR/key.pem" "$CERT_DIR/key.pem.selfsigned"
fi

echo "Issuing the dashboard certificate for $IP"
EXT="$(mktemp)"
trap 'rm -f "$EXT" "$CERT_DIR/server.csr"' EXIT
cat > "$EXT" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:$IP,IP:127.0.0.1,DNS:localhost
authorityKeyIdentifier=keyid
subjectKeyIdentifier=hash
EOF
openssl genrsa -out "$CERT_DIR/key.pem.new" 2048 2>/dev/null
openssl req -new -key "$CERT_DIR/key.pem.new" -subj "/O=NUC Dashboard/CN=$IP" -out "$CERT_DIR/server.csr"
openssl x509 -req -in "$CERT_DIR/server.csr" -CA "$CA_DIR/ca.crt" -CAkey "$CA_DIR/ca.key" \
    -CAcreateserial -CAserial "$CA_DIR/ca.srl" -days 397 -sha256 -extfile "$EXT" \
    -out "$CERT_DIR/cert.pem.new" 2>/dev/null
mv "$CERT_DIR/key.pem.new" "$CERT_DIR/key.pem"
mv "$CERT_DIR/cert.pem.new" "$CERT_DIR/cert.pem"

openssl verify -CAfile "$CA_DIR/ca.crt" "$CERT_DIR/cert.pem"
echo "Done. Restart the dashboard, then install $CA_DIR/ca.crt on your phone (or open https://$IP:8081/ca.crt)."
