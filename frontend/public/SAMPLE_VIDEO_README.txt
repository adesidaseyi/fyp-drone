Superseded in Phase 3, step 2.

Video no longer comes from a local sample.mp4. The frontend (src/components/
VideoStage.tsx) is now a real WebRTC client: it negotiates with the backend
(POST /api/webrtc/offer) and plays whatever the backend republishes over
WebRTC. For now that's a synthetic animated test pattern (backend/app/
webrtc_video.py) standing in for the drone's H.264 feed; the real feed
(screamrx -> WebRTC) drops in behind the same signaling contract with no
frontend change.

Nothing needs to be dropped in this folder anymore. Vite still serves anything
here at the site root if you need static assets for other purposes.
