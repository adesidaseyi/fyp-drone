Phase 1 (guide §6) calls for the mock backend to "serve a looping sample
video" so the frontend has something to show in place of the real WebRTC
feed, which arrives in Phase 3.

No sample video ships with this repo. Drop a small looping MP4 here named
sample.mp4 and reference it from a <video> element (e.g. in CommandView)
once Phase 2 builds the real video element — Vite serves anything in
public/ at the site root, so it will be reachable at /sample.mp4.
