import { useEffect, useRef } from "react";
import type { ControlMessage } from "../types/contracts";

const SEND_INTERVAL_MS = 50; // ~20 Hz, within the guide's 20-50 Hz range
const DEADZONE = 0.12;

type Axes = ControlMessage["axes"];

function applyDeadzone(value: number): number {
  return Math.abs(value) < DEADZONE ? 0 : value;
}

/**
 * Mode-2 RC convention (the common one for drones): left stick = throttle
 * (z) + yaw (r), right stick = pitch (y) + roll (x). Gamepad axes[0..3]
 * follow the "standard" gamepad mapping (left stick X/Y, right stick X/Y).
 */
function readGamepadAxes(gamepad: Gamepad): Axes {
  return {
    x: applyDeadzone(gamepad.axes[2] ?? 0),
    y: applyDeadzone(-(gamepad.axes[3] ?? 0)),
    z: applyDeadzone(-(gamepad.axes[1] ?? 0)),
    r: applyDeadzone(gamepad.axes[0] ?? 0),
  };
}

/** Keyboard fallback when no gamepad is connected: WASD = roll/pitch, arrow keys = yaw/throttle. */
function readKeyboardAxes(heldKeys: Set<string>): Axes {
  const axes: Axes = { x: 0, y: 0, z: 0, r: 0 };
  if (heldKeys.has("KeyA")) axes.x -= 1;
  if (heldKeys.has("KeyD")) axes.x += 1;
  if (heldKeys.has("KeyS")) axes.y -= 1;
  if (heldKeys.has("KeyW")) axes.y += 1;
  if (heldKeys.has("ArrowDown")) axes.z -= 1;
  if (heldKeys.has("ArrowUp")) axes.z += 1;
  if (heldKeys.has("ArrowLeft")) axes.r -= 1;
  if (heldKeys.has("ArrowRight")) axes.r += 1;
  return axes;
}

function readButtons(gamepad: Gamepad | null): number {
  if (!gamepad) return 0;
  return gamepad.buttons.reduce((mask, button, index) => (button.pressed ? mask | (1 << index) : mask), 0);
}

/**
 * Polls the Gamepad API (falling back to WASD/arrow keys when no gamepad is
 * connected) and calls `sendControl` at a throttled ~20 Hz. Only CommandView
 * mounts this — ObserverView never sends control input.
 */
export function useControlInput(
  sendControl: (axes: Axes, buttons: number) => void,
  enabled: boolean,
): void {
  const heldKeys = useRef<Set<string>>(new Set());

  useEffect(() => {
    if (!enabled) return;

    const onKeyDown = (event: KeyboardEvent) => heldKeys.current.add(event.code);
    const onKeyUp = (event: KeyboardEvent) => heldKeys.current.delete(event.code);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);

    let rafId: number;
    let lastSent = 0;

    const tick = (now: number) => {
      if (now - lastSent >= SEND_INTERVAL_MS) {
        lastSent = now;
        const gamepads = navigator.getGamepads ? navigator.getGamepads() : [];
        const gamepad = gamepads[0] ?? null;
        const axes = gamepad ? readGamepadAxes(gamepad) : readKeyboardAxes(heldKeys.current);
        sendControl(axes, readButtons(gamepad));
      }
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);

    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      cancelAnimationFrame(rafId);
    };
  }, [enabled, sendControl]);
}
