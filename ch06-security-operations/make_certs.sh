#!/bin/sh
# 사설 CA를 만들고, 그 CA로 서버 인증서에 서명한다 (09-1).
# CA(CA:TRUE)와 서버 인증서(CA:FALSE, serverAuth)를 나눠야 rustls 같은 엄격한 클라이언트도 받아 준다.
# 사용법: ./make_certs.sh <Gateway-서버-IP>
set -eu
IP="${1:?사용법: $0 <Gateway-서버-IP>}"
DIR="$(cd "$(dirname "$0")" && pwd)/certs"
mkdir -p "$DIR" && cd "$DIR"
umask 077

# 1) 사설 CA: 클라이언트가 신뢰할 대상. 서버에 두지 않아도 된다
openssl req -x509 -new -nodes -newkey rsa:3072 -sha256 -days 365 \
  -keyout ca.key -out ca.crt -subj "/CN=LiteLLM Lab CA" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign"

# 2) 서버 키와 서명 요청
openssl req -new -nodes -newkey rsa:2048 -sha256 \
  -keyout key.pem -out server.csr -subj "/CN=litellm-gateway"

# 3) CA로 서버 인증서 서명: CA:FALSE, 서버 인증 용도, 접속에 쓸 이름·IP
cat > server.ext <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:localhost,IP:127.0.0.1,IP:${IP}
EXT
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out cert.pem -days 90 -sha256 -extfile server.ext

rm -f server.csr server.ext ca.srl
chmod 644 ca.crt cert.pem
chmod 600 key.pem ca.key   # 개인 키는 소유자만 (09-2)
echo "만든 파일: certs/cert.pem, certs/key.pem (Caddy용), certs/ca.crt (클라이언트가 신뢰할 CA), certs/ca.key (보관)"
