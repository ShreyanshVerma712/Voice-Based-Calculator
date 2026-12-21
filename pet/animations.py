"""Smooth animation state machine with easing, blinking, breathing, and transitions."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import Enum


class PetState(str, Enum):
    IDLE = "idle"
    HOVER = "hover"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    HAPPY = "happy"
    ERROR = "error"
    SLEEPING = "sleeping"
    WAVING = "waving"


def _lerp(current: float, target: float, factor: float) -> float:
    return current + (target - current) * max(0.0, min(1.0, factor))


@dataclass
class AnimationSnapshot:
    state: PetState = PetState.IDLE
    time: float = 0.0
    bob_y: float = 0.0            # Normalized vertical offset (-1..1 scale of pet size)
    squash_x: float = 1.0         # Horizontal scale factor
    squash_y: float = 1.0         # Vertical scale factor
    tilt_deg: float = 0.0         # Body roll in degrees
    facing: float = 1.0           # -1 left, +1 right (subtle eye/tail shift)
    gaze_x: float = 0.0           # -1..1
    gaze_y: float = 0.0           # -1..1
    blink: float = 0.0            # 0 open, 1 closed
    ear_perk: float = 0.0         # 0 normal, 1 alert
    ear_wiggle: float = 0.0       # radians/degrees offset
    mouth_open: float = 0.0       # 0 closed, 1 wide open
    mouth_smile: float = 0.4      # -1 confused/sad, 0 neutral, 1 big grin
    blush: float = 0.55           # 0..1 cheek blush opacity
    wave_progress: float = 0.0    # 0 hidden, 1 waving arm raised
    wave_angle: float = 0.0       # degrees
    listen_pulse: float = 0.0     # 0..1 glowing ring & mic animation
    audio_level: float = 0.0      # 0..1 smoothed microphone loudness
    thought_phase: float = 0.0    # radians for orbiting dots
    confetti_progress: float = 0.0  # 0 hidden, 0..1 expanding burst
    zzz_phase: float = 0.0        # floating sleep Z cycle
    error_shake: float = 0.0      # horizontal shake offset
    shadow_scale: float = 1.0     # ground shadow multiplier
    tail_angle: float = 0.0       # tail sway degrees (Nova/Mochi)


class PetAnimator:
    """Drives smooth, expressive animations with low idle CPU overhead."""

    def __init__(self) -> None:
        self.state = PetState.IDLE
        self.state_time = 0.0
        self.total_time = 0.0

        # Smooth external inputs
        self._target_gaze_x = 0.0
        self._target_gaze_y = 0.0
        self._target_audio_level = 0.0
        self._dragging = False
        self._drag_vx = 0.0
        self._facing_target = 0.0

        # Random natural blinking
        self._blink_timer = random.uniform(2.0, 4.2)
        self._blink_duration = 0.14
        self._blink_elapsed = -1.0
        self._double_blink_queued = False

        # Idle look-around glance
        self._glance_timer = random.uniform(3.5, 6.5)
        self._glance_x = 0.0
        self._glance_y = 0.0

        # Celebration particle progress
        self._confetti = 0.0

        self.snapshot = AnimationSnapshot()

    def set_state(self, new_state: PetState) -> None:
        if new_state == self.state:
            return
        self.state = new_state
        self.state_time = 0.0
        if new_state == PetState.HAPPY:
            self._confetti = 0.001
        elif new_state == PetState.LISTENING:
            self._target_audio_level = 0.0
        elif new_state != PetState.HAPPY:
            self._confetti = 0.0

    def set_cursor_gaze(self, gx: float, gy: float) -> None:
        self._target_gaze_x = max(-1.0, min(1.0, gx))
        self._target_gaze_y = max(-1.0, min(1.0, gy))

    def set_audio_level(self, level: float) -> None:
        self._target_audio_level = max(0.0, min(1.0, level))

    def set_dragging(self, dragging: bool, vx: float = 0.0) -> None:
        self._dragging = dragging
        self._drag_vx = max(-1.0, min(1.0, vx))

    def set_facing(self, direction: float) -> None:
        self._facing_target = max(-1.0, min(1.0, direction))

    def recommended_fps(self) -> int:
        if self._dragging or self.state in (
            PetState.LISTENING,
            PetState.THINKING,
            PetState.SPEAKING,
            PetState.HAPPY,
            PetState.ERROR,
            PetState.WAVING,
            PetState.HOVER,
        ):
            return 50
        if self.state == PetState.SLEEPING:
            return 18
        return 30

    def _step_blink(self, dt: float) -> float:
        if self.state == PetState.SLEEPING:
            return 1.0
        if self.state == PetState.HAPPY:
            return 0.0  # Drawn as happy arcs ^ ^

        if self._blink_elapsed >= 0.0:
            self._blink_elapsed += dt
            if self._blink_elapsed >= self._blink_duration:
                self._blink_elapsed = -1.0
                if self._double_blink_queued:
                    self._double_blink_queued = False
                    self._blink_timer = 0.12
                else:
                    self._blink_timer = random.uniform(2.4, 5.2)
                    if random.random() < 0.22:
                        self._double_blink_queued = True
                return 0.0
            phase = self._blink_elapsed / self._blink_duration
            return math.sin(phase * math.pi)

        self._blink_timer -= dt
        if self._blink_timer <= 0.0:
            self._blink_elapsed = 0.0
        return 0.0

    def _step_glance(self, dt: float) -> None:
        self._glance_timer -= dt
        if self._glance_timer <= 0.0:
            if random.random() < 0.45:
                self._glance_x = 0.0
                self._glance_y = 0.0
                self._glance_timer = random.uniform(2.5, 4.5)
            else:
                self._glance_x = random.uniform(-0.75, 0.75)
                self._glance_y = random.uniform(-0.35, 0.25)
                self._glance_timer = random.uniform(1.4, 2.8)

    def update(self, dt: float) -> AnimationSnapshot:
        dt = max(0.001, min(0.1, dt))
        self.total_time += dt
        self.state_time += dt
        t = self.total_time
        st = self.state_time
        s = self.snapshot
        s.state = self.state
        s.time = t

        self._step_glance(dt)
        s.audio_level = _lerp(s.audio_level, self._target_audio_level, dt * 16.0)
        s.facing = _lerp(s.facing, self._facing_target, dt * 5.0)
        s.blink = self._step_blink(dt)
        s.thought_phase = (t * 2.8) % (math.tau)
        s.zzz_phase = (t * 0.55) % 1.0

        # Defaults per state
        target_bob = math.sin(t * 2.2) * 0.045
        breath = math.sin(t * 2.4) * 0.025
        target_sx = 1.0 + breath
        target_sy = 1.0 - breath * 0.85
        target_tilt = math.sin(t * 1.1) * 1.6
        target_gx = self._target_gaze_x if (abs(self._target_gaze_x) > 0.02 or abs(self._target_gaze_y) > 0.02) else self._glance_x
        target_gy = self._target_gaze_y if (abs(self._target_gaze_x) > 0.02 or abs(self._target_gaze_y) > 0.02) else self._glance_y
        target_ear_perk = 0.0
        target_ear_wiggle = math.sin(t * 1.8) * 1.8
        target_mouth_open = 0.0
        target_mouth_smile = 0.45
        target_blush = 0.5
        target_wave = 0.0
        target_wave_angle = 0.0
        target_listen = 0.0
        target_shake = 0.0
        tail_speed = 2.4
        tail_amp = 10.0

        if self.state == PetState.HOVER:
            target_bob = -0.05 + math.sin(t * 4.8) * 0.035
            target_ear_perk = 0.7
            target_mouth_smile = 0.8
            target_blush = 0.85
            target_tilt = self._target_gaze_x * 5.0
            tail_speed = 5.5
            tail_amp = 18.0

        elif self.state == PetState.LISTENING:
            pulse = 0.5 + 0.5 * math.sin(t * 5.6)
            target_bob = -0.03 + math.sin(t * 3.8) * 0.03 - s.audio_level * 0.04
            target_sx = 1.0 + s.audio_level * 0.06
            target_sy = 1.0 + s.audio_level * 0.08
            target_tilt = -5.0 + math.sin(t * 2.5) * 2.0
            target_ear_perk = 1.0
            target_ear_wiggle = math.sin(t * 9.0) * (2.5 + s.audio_level * 6.0)
            target_gx = 0.0
            target_gy = -0.1
            target_mouth_open = 0.18 + s.audio_level * 0.25
            target_mouth_smile = 0.25
            target_blush = 0.7 + pulse * 0.2
            target_listen = 0.7 + 0.3 * pulse
            tail_speed = 4.2
            tail_amp = 15.0

        elif self.state == PetState.THINKING:
            target_bob = math.sin(t * 3.0) * 0.05
            target_tilt = 7.0 + math.sin(t * 1.9) * 3.0
            target_gx = 0.35 * math.sin(t * 1.4) + 0.22
            target_gy = -0.58
            target_ear_perk = 0.4
            target_mouth_open = 0.08
            target_mouth_smile = 0.05
            target_blush = 0.4
            tail_speed = 1.6
            tail_amp = 7.0

        elif self.state == PetState.SPEAKING:
            # Cute rhythmic lip-sync + gentle joyful bobbing
            cadence = (
                0.55
                + 0.35 * math.sin(t * 15.5)
                + 0.22 * math.sin(t * 9.2 + 1.1)
            )
            target_mouth_open = max(0.08, min(0.95, cadence))
            target_mouth_smile = 0.78
            target_bob = -abs(math.sin(t * 5.2)) * 0.055
            target_sx = 1.0 + math.sin(t * 10.4) * 0.03
            target_sy = 1.0 - math.sin(t * 10.4) * 0.025
            target_tilt = math.sin(t * 3.2) * 4.5
            target_ear_perk = 0.65
            target_blush = 0.78
            target_gx = 0.0
            target_gy = 0.0
            tail_speed = 6.2
            tail_amp = 20.0

        elif self.state == PetState.HAPPY:
            # Bouncy celebration jump!
            hop = abs(math.sin(st * 6.8))
            target_bob = -hop * 0.13
            squash = math.cos(st * 13.6) * 0.075
            target_sx = 1.0 + squash
            target_sy = 1.0 - squash
            target_tilt = math.sin(st * 5.2) * 7.5
            target_ear_perk = 1.0
            target_ear_wiggle = math.sin(st * 12.0) * 6.0
            target_mouth_open = 0.55
            target_mouth_smile = 1.0
            target_blush = 0.95
            tail_speed = 9.0
            tail_amp = 26.0
            if self._confetti > 0.0:
                self._confetti = min(1.0, self._confetti + dt * 0.72)

        elif self.state == PetState.ERROR:
            decay = math.exp(-st * 2.4)
            target_shake = math.sin(st * 28.0) * 0.065 * decay
            target_tilt = -11.0 + math.sin(st * 10.0) * 3.5 * decay
            target_bob = 0.02 + math.sin(t * 2.6) * 0.02
            target_ear_perk = -0.35
            target_mouth_open = 0.15
            target_mouth_smile = -0.75
            target_blush = 0.25
            target_gx = -0.15
            target_gy = 0.12
            tail_speed = 0.9
            tail_amp = 4.0

        elif self.state == PetState.SLEEPING:
            sleep_breath = math.sin(t * 1.15) * 0.04
            target_bob = 0.04 + math.sin(t * 1.15) * 0.015
            target_sx = 1.05 + sleep_breath
            target_sy = 0.93 - sleep_breath * 0.8
            target_tilt = 5.0
            target_ear_perk = -0.45
            target_mouth_open = 0.1 + 0.08 * (0.5 + 0.5 * math.sin(t * 1.15))
            target_mouth_smile = 0.25
            target_blush = 0.65
            tail_speed = 0.6
            tail_amp = 3.0

        elif self.state == PetState.WAVING:
            target_bob = -abs(math.sin(t * 4.5)) * 0.05
            target_tilt = 4.0
            target_ear_perk = 0.75
            target_mouth_smile = 0.95
            target_mouth_open = 0.25
            target_blush = 0.85
            target_wave = 1.0
            target_wave_angle = math.sin(t * 11.5) * 26.0
            tail_speed = 6.0
            tail_amp = 20.0

        # Picked-up dangle reaction overrides tilt/squash playfully
        if self._dragging:
            target_tilt = max(-18.0, min(18.0, self._drag_vx * 18.0))
            target_sx = 0.94
            target_sy = 1.07
            target_ear_perk = 0.85
            target_mouth_open = 0.35
            target_mouth_smile = 0.5

        speed = dt * 11.0
        s.bob_y = _lerp(s.bob_y, target_bob, speed)
        s.squash_x = _lerp(s.squash_x, target_sx, speed)
        s.squash_y = _lerp(s.squash_y, target_sy, speed)
        s.tilt_deg = _lerp(s.tilt_deg, target_tilt, dt * 9.0)
        s.gaze_x = _lerp(s.gaze_x, target_gx, dt * 8.0)
        s.gaze_y = _lerp(s.gaze_y, target_gy, dt * 8.0)
        s.ear_perk = _lerp(s.ear_perk, target_ear_perk, dt * 10.0)
        s.ear_wiggle = _lerp(s.ear_wiggle, target_ear_wiggle, dt * 12.0)
        s.mouth_open = _lerp(s.mouth_open, target_mouth_open, dt * 18.0)
        s.mouth_smile = _lerp(s.mouth_smile, target_mouth_smile, dt * 10.0)
        s.blush = _lerp(s.blush, target_blush, dt * 8.0)
        s.wave_progress = _lerp(s.wave_progress, target_wave, dt * 10.0)
        s.wave_angle = target_wave_angle
        s.listen_pulse = _lerp(s.listen_pulse, target_listen, dt * 12.0)
        s.error_shake = target_shake
        s.confetti_progress = self._confetti if self.state == PetState.HAPPY else 0.0
        s.shadow_scale = max(0.6, min(1.15, 1.0 + s.bob_y * 2.2))
        s.tail_angle = math.sin(t * tail_speed) * tail_amp
        return s
