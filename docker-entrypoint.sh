#!/bin/sh
set -eu
BGUTIL_PROVIDER_URL="${BGUTIL_PROVIDER_URL:-http://127.0.0.1:4416}"

case "$BGUTIL_PROVIDER_URL" in
    http://127.0.0.1*|http://localhost*)
        if [ -d /opt/bgutil ]; then
            cd /opt/bgutil
            deno run --allow-env --allow-net \
                --allow-ffi=/opt/bgutil/node_modules \
                --allow-read=/opt/bgutil/node_modules \
                src/main.ts &
            cd /app
        fi
        ;;
esac

mkdir -p /etc/yt-dlp
cat > /etc/yt-dlp/config <<EOF
--js-runtimes deno:/usr/local/bin/deno
--extractor-args youtube:player-client=mweb,tv,web_safari
--extractor-args youtubepot-bgutilhttp:base_url=${BGUTIL_PROVIDER_URL}
EOF

exec "$@"
