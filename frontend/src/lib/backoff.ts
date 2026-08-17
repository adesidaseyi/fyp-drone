/**
 * Exponential backoff delay for reconnection loops (guide §5 resilience — the
 * frontend must ride out a cellular dropout without a page reload). Used by
 * both the WebSocket and WebRTC reconnect paths.
 *
 * attempt 0 -> base, then doubling, capped at `max`.
 */
export function backoffDelay(attempt: number, base = 1000, max = 10000): number {
  return Math.min(base * 2 ** attempt, max);
}
