#!/usr/bin/env bash
#
# Starts the GCS video chain. RUN IN WSL2 — the receiver must bind
# 10.66.66.4, which Windows cannot host (drone repo GCS_INTEGRATION.md §8.3).
#
#   drone --RTP/5000--> screamrx + rtpbin --RTSP--> MediaMTX --WHEP--> browser
#                    <--RTCP/5001-- (feedback; without it the drone sits at
#                                    its 200 kbit/s floor and it looks like a
#                                    video quality bug, not a missing feature)
#
# Requires: wg0 up, MediaMTX at ~/mediamtx/mediamtx, gstreamer1.0-rtsp
# installed (for rtspclientsink), and screamrx built (scripts/build-scream.sh
# in the drone repo).
#
# Usage:  ./video/start-receiver.sh          start
#         ./video/start-receiver.sh stop     stop everything

set -uo pipefail

GCS_IP=10.66.66.4
DRONE_IP=10.66.66.2
RTP_PORT=5000
RTCP_PORT=5001
MEDIAMTX_DIR="$HOME/mediamtx"
HERE="$(cd "$(dirname "$0")" && pwd)"

stop_all() {
    pkill -9 -f "gst-launch-1.0 .*screamrx" 2>/dev/null
    pkill -9 -f "mediamtx gcs.yml" 2>/dev/null
    echo "stopped."
}

if [ "${1:-}" = "stop" ]; then
    stop_all
    exit 0
fi

# --- preconditions -------------------------------------------------------
if ! ip -4 addr show wg0 2>/dev/null | grep -q "$GCS_IP"; then
    echo "error: wg0 is not up with $GCS_IP — run: sudo wg-quick up wg0" >&2
    exit 1
fi

ARCH="$(dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || echo x86_64-linux-gnu)"
export GST_PLUGIN_PATH="/usr/local/lib/${ARCH}/gstreamer-1.0:${GST_PLUGIN_PATH:-}"

if ! gst-inspect-1.0 screamrx >/dev/null 2>&1; then
    echo "error: screamrx not registered. Build it with the drone repo's scripts/build-scream.sh" >&2
    exit 1
fi
if ! gst-inspect-1.0 rtspclientsink >/dev/null 2>&1; then
    echo "error: rtspclientsink missing. Install with: sudo apt install -y gstreamer1.0-rtsp" >&2
    exit 1
fi
if [ ! -x "$MEDIAMTX_DIR/mediamtx" ]; then
    echo "error: MediaMTX not found at $MEDIAMTX_DIR/mediamtx" >&2
    exit 1
fi

stop_all
sleep 1

# --- MediaMTX ------------------------------------------------------------
WSL_IP="$(hostname -I | awk '{print $1}')"
sed "s/WSL_IP_PLACEHOLDER/${WSL_IP}/" "$HERE/mediamtx.yml" > "$MEDIAMTX_DIR/gcs.yml"
echo "MediaMTX advertising ICE host: $WSL_IP"

cd "$MEDIAMTX_DIR"
setsid ./mediamtx gcs.yml </dev/null >/tmp/mediamtx.log 2>&1 &
sleep 3

if ! ss -tlnp 2>/dev/null | grep -q ":8889"; then
    echo "error: MediaMTX failed to start — see /tmp/mediamtx.log" >&2
    tail -10 /tmp/mediamtx.log >&2
    exit 1
fi

# --- receiver pipeline ---------------------------------------------------
# Shape mirrors the drone team's validated scripts/gcs-receiver.sh. Three
# load-bearing details, all easy to get wrong and silent when you do:
#   * rtpbin is required — screamrx alone is not a real RTP session.
#   * screamrx's own RTCP (rtcp_src) must be funnel-merged with rtpbin's
#     before transmission, or congestion control never closes.
#   * feedback goes to the DRONE (10.66.66.2:5001), not the relay.
# No avdec_h264 anywhere: H.264 passes through to WebRTC untouched.
setsid gst-launch-1.0 \
    rtpbin latency=100 name=r \
    udpsrc address="$GCS_IP" port="$RTP_PORT" \
      ! queue ! screamrx name=srx srx.src \
      ! "application/x-rtp,media=(string)video,encoding-name=(string)H264,clock-rate=(int)90000" \
      ! r.recv_rtp_sink_0 \
    r. ! rtph264depay ! h264parse config-interval=-1 \
      ! rtspclientsink location=rtsp://127.0.0.1:8554/drone protocols=tcp \
    r.send_rtcp_src_0 ! funnel name=f0 ! queue \
      ! udpsink host="$DRONE_IP" port="$RTCP_PORT" sync=false async=false \
    srx.rtcp_src ! f0. \
    udpsrc address="$GCS_IP" port="$RTCP_PORT" ! r.recv_rtcp_sink_0 \
    </dev/null >/tmp/receiver.log 2>&1 &

sleep 6

if grep -q "is publishing to path 'drone'" /tmp/mediamtx.log; then
    echo
    echo "video chain up:"
    echo "  receiving : ${GCS_IP}:${RTP_PORT}"
    echo "  feedback  : -> ${DRONE_IP}:${RTCP_PORT}"
    echo "  WHEP      : http://localhost:8889/drone/whep  (dashboard reads this)"
    echo "  preview   : http://localhost:8889/drone       (MediaMTX's own player)"
    echo
    echo "logs: /tmp/mediamtx.log  /tmp/receiver.log"
else
    echo "warning: MediaMTX has not reported a publisher yet." >&2
    echo "Is the drone actually streaming? Check /tmp/receiver.log:" >&2
    tail -15 /tmp/receiver.log >&2
fi
