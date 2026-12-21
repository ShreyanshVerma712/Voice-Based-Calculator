"""High-craft vector-rendered cute mascot characters using PySide6 QPainter.

Characters:
- mochi: Fluffy cloud cat with twitching ears, whiskers, rosy cheeks, tiny collar bell
- pip:   Rounded sky-bot with glowing visor face, bouncing antenna, cute wing nubs
- nova:  Clever baby fox with fluffy tipped ears, cheek tufts, swaying bushy tail
"""

from __future__ import annotations

import math
from typing import Dict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from pet.animations import AnimationSnapshot, PetState


def _qc(hex_color: str, alpha: int = 255) -> QColor:
    c = QColor(hex_color)
    c.setAlpha(max(0, min(255, alpha)))
    return c


def _mix(hex_a: str, hex_b: str, t: float) -> QColor:
    a, b = QColor(hex_a), QColor(hex_b)
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


def render_pet(
    painter: QPainter,
    rect: QRectF,
    character: str,
    theme: Dict[str, str],
    anim: AnimationSnapshot,
) -> None:
    """Render the complete animated pet character inside `rect` with full transparency."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    size = min(rect.width(), rect.height())
    cx = rect.center().x()
    cy = rect.center().y() + size * 0.06  # Leave breathing room above head for badges/antenna
    unit = size / 140.0  # Design coordinate system centered at (0, 0), radius ~36..44

    primary = theme.get("primary", "#FFE4EC")
    secondary = theme.get("secondary", "#FFB8CE")
    accent = theme.get("accent", "#FF6B9E")
    cheek = theme.get("cheek", "#FF95B5")
    outline = theme.get("outline", "#5C3D4A")
    eye_hex = theme.get("eye", "#2E1E26")

    # 1. Ground shadow (independent of vertical bounce)
    shadow_y = cy + 40 * unit
    sw = 28 * unit * anim.shadow_scale
    sh = 7 * unit * anim.shadow_scale
    shadow_grad = QRadialGradient(cx, shadow_y, sw)
    shadow_grad.setColorAt(0.0, QColor(30, 20, 35, 58))
    shadow_grad.setColorAt(1.0, QColor(30, 20, 35, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(shadow_grad))
    painter.drawEllipse(QRectF(cx - sw, shadow_y - sh, sw * 2, sh * 2))

    # 2. Listening glowing sound-wave halo behind character
    if anim.listen_pulse > 0.02:
        _draw_listening_halo(painter, cx, cy, unit, accent, anim)

    # 3. Move to pet local coordinate system (scaled, bobbing, shaking, tilted)
    painter.save()
    dx = anim.error_shake * size
    dy = anim.bob_y * size
    painter.translate(cx + dx, cy + dy)
    painter.scale(unit, unit)
    painter.rotate(anim.tilt_deg)
    painter.scale(anim.squash_x, anim.squash_y)

    outline_pen = QPen(_qc(outline), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)

    if character == "pip":
        _draw_pip(painter, primary, secondary, accent, cheek, outline, eye_hex, outline_pen, anim)
    elif character == "nova":
        _draw_nova(painter, primary, secondary, accent, cheek, outline, eye_hex, outline_pen, anim)
    else:
        _draw_mochi(painter, primary, secondary, accent, cheek, outline, eye_hex, outline_pen, anim)

    # Tiny waving paw overlay
    if anim.wave_progress > 0.04:
        _draw_waving_paw(painter, primary, secondary, outline_pen, anim)

    painter.restore()

    # 4. State-specific floating overlays (in un-squashed coordinates for crispness)
    painter.save()
    painter.translate(cx + dx, cy + dy)
    painter.scale(unit, unit)
    if anim.state == PetState.LISTENING:
        _draw_mic_badge(painter, accent, theme.get("bubble_bg", "#FFFFFF"), anim)
    elif anim.state == PetState.THINKING:
        _draw_thinking_indicator(painter, accent, primary, anim)
    elif anim.state == PetState.SPEAKING:
        _draw_speaking_arcs(painter, accent, anim)
    elif anim.state == PetState.HAPPY and anim.confetti_progress > 0.0:
        _draw_happy_sparkles(painter, accent, secondary, anim.confetti_progress)
    elif anim.state == PetState.ERROR:
        _draw_error_badge(painter, accent, theme.get("bubble_bg", "#FFFFFF"), outline, anim)
    elif anim.state == PetState.SLEEPING:
        _draw_sleep_zzz(painter, accent, outline, anim.zzz_phase)
    elif anim.state == PetState.WAVING:
        _draw_wave_accent(painter, accent, anim.time)
    painter.restore()

    painter.restore()


# --- Character 1: Mochi (Fluffy Cloud Cat) ---

def _draw_mochi(
    painter: QPainter,
    primary: str,
    secondary: str,
    accent: str,
    cheek: str,
    outline: str,
    eye_hex: str,
    outline_pen: QPen,
    anim: AnimationSnapshot,
) -> None:
    # Curled tail behind body
    painter.save()
    painter.translate(22, 16)
    painter.rotate(anim.tail_angle * 0.65 - 10)
    tail_path = QPainterPath()
    tail_path.moveTo(0, 0)
    tail_path.cubicTo(16, -2, 22, -16, 13, -24)
    tail_pen = QPen(_qc(outline), 10.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(tail_pen)
    painter.drawPath(tail_path)
    inner_tail_pen = QPen(_qc(secondary), 5.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(inner_tail_pen)
    painter.drawPath(tail_path)
    painter.restore()

    # Cute triangular ears
    ear_perk_deg = anim.ear_perk * 6.0
    for side in (-1, 1):
        painter.save()
        painter.translate(side * 19, -22)
        painter.rotate(side * (-14 + ear_perk_deg) + anim.ear_wiggle * side * 0.4)
        ear = QPainterPath()
        ear.moveTo(-11, 12)
        ear.quadTo(-4, -18, 0, -20)
        ear.quadTo(4, -18, 12, 10)
        ear.closeSubpath()
        painter.setPen(outline_pen)
        painter.setBrush(_qc(primary))
        painter.drawPath(ear)

        inner = QPainterPath()
        inner.moveTo(-6, 7)
        inner.quadTo(0, -11, 0, -12)
        inner.quadTo(4, -6, 6, 6)
        inner.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_qc(secondary))
        painter.drawPath(inner)
        painter.restore()

    # Plump mochi body
    body_rect = QRectF(-34, -27, 68, 59)
    body_grad = QRadialGradient(-10, -14, 52)
    body_grad.setColorAt(0.0, _mix(primary, "#FFFFFF", 0.55))
    body_grad.setColorAt(0.7, _qc(primary))
    body_grad.setColorAt(1.0, _mix(primary, secondary, 0.42))
    painter.setPen(outline_pen)
    painter.setBrush(QBrush(body_grad))
    painter.drawRoundedRect(body_rect, 31, 29)

    # Soft forehead patch
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_qc(secondary, 150))
    painter.drawEllipse(QRectF(-7, -25.5, 14, 8))
    painter.drawEllipse(QRectF(-15, -24, 7, 5))
    painter.drawEllipse(QRectF(8, -24, 7, 5))

    # Glossy top highlight
    painter.setBrush(QColor(255, 255, 255, 130))
    painter.drawEllipse(QRectF(-20, -20, 14, 7))

    # Tiny paws
    painter.setPen(outline_pen)
    painter.setBrush(_qc(primary))
    painter.drawEllipse(QRectF(-18, 26, 13, 9))
    painter.drawEllipse(QRectF(5, 26, 13, 9))

    # Collar ribbon + tiny golden bell
    painter.setPen(QPen(_qc(accent), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(QRectF(-22, 11, 44, 15), -145 * 16, 110 * 16)
    painter.setPen(QPen(_qc(outline), 1.6))
    painter.setBrush(_qc("#FFD166"))
    painter.drawEllipse(QRectF(-4.2, 20.5, 8.4, 8.4))
    painter.setBrush(_qc(outline))
    painter.drawEllipse(QRectF(-1.1, 24.4, 2.2, 2.2))

    # Whiskers
    whisker_pen = QPen(_qc(outline, 135), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(whisker_pen)
    for side in (-1, 1):
        painter.drawLine(QPointF(side * 22, 2), QPointF(side * 33, -1))
        painter.drawLine(QPointF(side * 22, 6), QPointF(side * 32, 7))

    # Face (eyes, rosy cheeks, cute cat mouth)
    _draw_face(painter, cheek, eye_hex, outline, anim, cat_nose=True, y_offset=0.0)


# --- Character 2: Pip (Glowing Sky Bot) ---

def _draw_pip(
    painter: QPainter,
    primary: str,
    secondary: str,
    accent: str,
    cheek: str,
    outline: str,
    eye_hex: str,
    outline_pen: QPen,
    anim: AnimationSnapshot,
) -> None:
    # Bouncy antenna
    ant_sway = math.sin(anim.time * 4.2) * 3.0 + anim.ear_wiggle * 0.45
    painter.save()
    painter.setPen(QPen(_qc(outline), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    ant_path = QPainterPath()
    ant_path.moveTo(0, -28)
    ant_path.quadTo(ant_sway * 0.5, -39, ant_sway, -45)
    painter.drawPath(ant_path)
    bulb_color = _qc(accent) if anim.state != PetState.ERROR else _qc("#FF5D6C")
    bulb_glow = QRadialGradient(ant_sway, -46, 11)
    bulb_glow.setColorAt(0.0, QColor(bulb_color.red(), bulb_color.green(), bulb_color.blue(), 145))
    bulb_glow.setColorAt(1.0, QColor(bulb_color.red(), bulb_color.green(), bulb_color.blue(), 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(bulb_glow))
    painter.drawEllipse(QPointF(ant_sway, -46), 11, 11)
    painter.setPen(QPen(_qc(outline), 1.8))
    painter.setBrush(bulb_color)
    painter.drawEllipse(QPointF(ant_sway, -46), 5.2, 5.2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 190))
    painter.drawEllipse(QPointF(ant_sway - 1.5, -47.5), 1.8, 1.8)
    painter.restore()

    # Tiny floating ear-nubs / headphones
    for side in (-1, 1):
        painter.setPen(outline_pen)
        painter.setBrush(_qc(secondary))
        painter.drawRoundedRect(QRectF(side * 33 - 5, -10, 10, 20), 5, 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_qc(accent))
        painter.drawRoundedRect(QRectF(side * 33 - 2.3, -5, 4.6, 10), 2.3, 2.3)

    # Rounded cushion body
    body_rect = QRectF(-32, -28, 64, 58)
    body_grad = QLinearGradient(0, -28, 0, 30)
    body_grad.setColorAt(0.0, _mix(primary, "#FFFFFF", 0.65))
    body_grad.setColorAt(0.55, _qc(primary))
    body_grad.setColorAt(1.0, _mix(primary, secondary, 0.5))
    painter.setPen(outline_pen)
    painter.setBrush(QBrush(body_grad))
    painter.drawRoundedRect(body_rect, 26, 26)

    # Glossy top dome highlight
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 145))
    painter.drawRoundedRect(QRectF(-20, -23, 24, 6), 3, 3)

    # Inner dark-tinted cute visor screen
    visor = QRectF(-25, -16, 50, 31)
    visor_grad = QLinearGradient(0, -16, 0, 15)
    visor_grad.setColorAt(0.0, _qc("#2B2F4A"))
    visor_grad.setColorAt(1.0, _qc("#1B1E30"))
    painter.setPen(QPen(_qc(outline), 1.8))
    painter.setBrush(QBrush(visor_grad))
    painter.drawRoundedRect(visor, 13, 13)

    # Subtle glass glint on visor
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 32))
    painter.drawRoundedRect(QRectF(-20, -13, 16, 5), 2.5, 2.5)

    # Cute glowing LED feet
    painter.setPen(outline_pen)
    painter.setBrush(_qc(secondary))
    painter.drawRoundedRect(QRectF(-17, 26, 12, 8), 4, 4)
    painter.drawRoundedRect(QRectF(5, 26, 12, 8), 4, 4)

    # Chest badge dot
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_qc(accent, 210))
    painter.drawEllipse(QPointF(0, 21), 3.0, 3.0)

    # Glowing face inside visor (light cyan/white eyes for crisp contrast!)
    _draw_face(painter, cheek, "#E8F8FF", "#E8F8FF", anim, cat_nose=False, y_offset=-1.5, led_mode=True)


# --- Character 3: Nova (Star Baby Fox) ---

def _draw_nova(
    painter: QPainter,
    primary: str,
    secondary: str,
    accent: str,
    cheek: str,
    outline: str,
    eye_hex: str,
    outline_pen: QPen,
    anim: AnimationSnapshot,
) -> None:
    # Big fluffy swaying fox tail
    painter.save()
    painter.translate(22, 16)
    painter.rotate(anim.tail_angle * 0.8 - 10)
    tail = QPainterPath()
    tail.moveTo(0, 5)
    tail.cubicTo(20, 8, 34, -8, 25, -24)
    tail.cubicTo(15, -18, 8, -9, -2, -3)
    tail.closeSubpath()
    painter.setPen(outline_pen)
    painter.setBrush(_qc(accent))
    painter.drawPath(tail)
    # Fluffy cream tail tip
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_qc("#FFFDF9"))
    painter.drawEllipse(QRectF(17, -25, 11, 13))
    painter.restore()

    # Big fox ears with fluffy cream tips
    ear_perk = anim.ear_perk * 6.0
    for side in (-1, 1):
        painter.save()
        painter.translate(side * 19, -20)
        painter.rotate(side * (-20 + ear_perk) + anim.ear_wiggle * side * 0.45)
        ear = QPainterPath()
        ear.moveTo(-12, 14)
        ear.cubicTo(-10, -10, -2, -26, 0, -28)
        ear.cubicTo(3, -25, 11, -8, 13, 12)
        ear.closeSubpath()
        painter.setPen(outline_pen)
        painter.setBrush(_qc(accent))
        painter.drawPath(ear)

        inner = QPainterPath()
        inner.moveTo(-6, 9)
        inner.quadTo(0, -14, 0, -17)
        inner.quadTo(5, -7, 6, 8)
        inner.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_qc("#FFF5E8"))
        painter.drawPath(inner)
        painter.restore()

    # Main cozy head/body silhouette with subtle cheek tufts
    body = QPainterPath()
    body.moveTo(0, -28)
    body.cubicTo(26, -28, 34, -14, 34, 2)
    body.lineTo(38, 6)
    body.lineTo(31, 12)
    body.cubicTo(29, 26, 18, 32, 0, 32)
    body.cubicTo(-18, 32, -29, 26, -31, 12)
    body.lineTo(-38, 6)
    body.lineTo(-34, 2)
    body.cubicTo(-34, -14, -26, -28, 0, -28)
    body.closeSubpath()

    body_grad = QRadialGradient(-8, -14, 52)
    body_grad.setColorAt(0.0, _mix(accent, "#FFFFFF", 0.35))
    body_grad.setColorAt(0.75, _mix(accent, primary, 0.35))
    body_grad.setColorAt(1.0, _mix(accent, secondary, 0.25))
    painter.setPen(outline_pen)
    painter.setBrush(QBrush(body_grad))
    painter.drawPath(body)

    # Cream belly & lower muzzle patch
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_qc("#FFF8F0"))
    painter.drawEllipse(QRectF(-28, -2, 56, 30))

    # Tiny cozy star gem on forehead
    _draw_star(painter, 0, -18, 4.2, 1.9, _qc("#FFE066"), _qc(outline, 150))

    # Tiny dark-tipped paws
    painter.setPen(outline_pen)
    painter.setBrush(_qc(outline))
    painter.drawEllipse(QRectF(-16, 26, 11, 8))
    painter.drawEllipse(QRectF(5, 26, 11, 8))

    # Mini scarf accent
    painter.setPen(QPen(_qc(secondary), 5.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(QRectF(-20, 12, 40, 14), -145 * 16, 110 * 16)

    _draw_face(painter, cheek, eye_hex, outline, anim, cat_nose=True, y_offset=-0.5)


# --- Shared Expressive Face Renderer ---

def _draw_face(
    painter: QPainter,
    cheek_hex: str,
    eye_hex: str,
    mouth_hex: str,
    anim: AnimationSnapshot,
    cat_nose: bool = False,
    y_offset: float = 0.0,
    led_mode: bool = False,
) -> None:
    gx = anim.gaze_x * 3.0
    gy = anim.gaze_y * 2.2
    eye_y = -2.0 + y_offset
    eye_dx = 12.2

    # Rosy cheeks
    painter.setPen(Qt.PenStyle.NoPen)
    blush_alpha = int(170 * anim.blush) if not led_mode else int(125 * anim.blush)
    painter.setBrush(_qc(cheek_hex, blush_alpha))
    painter.drawEllipse(QRectF(-23 + gx * 0.3, eye_y + 5.5, 9.5, 5.2))
    painter.drawEllipse(QRectF(13.5 + gx * 0.3, eye_y + 5.5, 9.5, 5.2))

    eye_pen = QPen(_qc(eye_hex), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)

    # Eyes vary cleanly by emotion state
    for side in (-1, 1):
        ex = side * eye_dx + gx
        ey = eye_y + gy

        if anim.state == PetState.HAPPY:
            painter.setPen(eye_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            arc = QPainterPath()
            arc.moveTo(ex - 5.0, ey + 2.0)
            arc.quadTo(ex, ey - 5.8, ex + 5.0, ey + 2.0)
            painter.drawPath(arc)

        elif anim.state == PetState.SLEEPING or anim.blink > 0.72:
            painter.setPen(eye_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            lid = QPainterPath()
            lid.moveTo(ex - 4.8, ey + 0.5)
            lid.quadTo(ex, ey + 3.2, ex + 4.8, ey + 0.5)
            painter.drawPath(lid)

        elif anim.state == PetState.ERROR:
            painter.setPen(eye_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if side == -1:
                painter.drawLine(QPointF(ex - 4, ey - 3.5), QPointF(ex + 3.5, ey))
                painter.drawLine(QPointF(ex + 3.5, ey), QPointF(ex - 4, ey + 3.5))
            else:
                painter.drawLine(QPointF(ex + 4, ey - 3.5), QPointF(ex - 3.5, ey))
                painter.drawLine(QPointF(ex - 3.5, ey), QPointF(ex + 4, ey + 3.5))

        else:
            # Big glossy kawaii eyes
            erx = 4.6 if anim.state != PetState.LISTENING else 5.2
            ery = (5.4 if anim.state != PetState.LISTENING else 6.0) * (1.0 - anim.blink * 0.85)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_qc(eye_hex))
            painter.drawEllipse(QPointF(ex, ey), erx, max(1.0, ery))
            if not led_mode:
                # Dual sparkle highlights
                painter.setBrush(QColor(255, 255, 255, 245))
                painter.drawEllipse(QPointF(ex - 1.6, ey - 1.9), 1.9, 2.0)
                painter.drawEllipse(QPointF(ex + 1.5, ey + 1.6), 0.95, 0.95)
            else:
                painter.setBrush(QColor(255, 255, 255, 220))
                painter.drawEllipse(QPointF(ex - 1.5, ey - 1.8), 1.5, 1.5)

    # Tiny cute nose for Mochi/Nova
    if cat_nose:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_qc(mouth_hex, 210))
        nose = QPainterPath()
        nose.moveTo(-2.3, eye_y + 5.2)
        nose.lineTo(2.3, eye_y + 5.2)
        nose.lineTo(0, eye_y + 7.4)
        nose.closeSubpath()
        painter.drawPath(nose)

    # Animated mouth
    mx = gx * 0.4
    my = eye_y + (9.6 if cat_nose else 8.2)
    m_pen = QPen(_qc(mouth_hex), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(m_pen)

    if anim.mouth_open > 0.22:
        mw = 4.6 + anim.mouth_smile * 1.5
        mh = 2.6 + anim.mouth_open * 5.2
        painter.setBrush(_qc("#FF6E8D" if not led_mode else "#7CF2D0"))
        painter.drawEllipse(QPointF(mx, my + mh * 0.25), mw, mh * 0.58)
        if not led_mode:
            # Cute little tongue highlight
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_qc("#FFA8BC"))
            painter.drawEllipse(QPointF(mx, my + mh * 0.48), mw * 0.52, mh * 0.24)
    elif anim.mouth_smile < -0.2:
        # Wobbly confused mouth
        wob = QPainterPath()
        wob.moveTo(mx - 5.5, my + 2.0)
        wob.cubicTo(mx - 2.0, my - 1.5, mx + 2.0, my + 3.2, mx + 5.5, my + 0.5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(wob)
    elif cat_nose and anim.state in (PetState.IDLE, PetState.HOVER, PetState.WAVING):
        # Classic tiny cat 'w' smile
        w = QPainterPath()
        w.moveTo(mx - 5.2, my - 0.5)
        w.quadTo(mx - 2.6, my + 3.8, mx, my + 0.2)
        w.quadTo(mx + 2.6, my + 3.8, mx + 5.2, my - 0.5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(w)
    else:
        # Friendly curved smile
        sm = QPainterPath()
        curve = 3.2 + anim.mouth_smile * 3.0
        sm.moveTo(mx - 5.0, my)
        sm.quadTo(mx, my + curve, mx + 5.0, my)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(sm)


def _draw_waving_paw(
    painter: QPainter,
    primary: str,
    secondary: str,
    outline_pen: QPen,
    anim: AnimationSnapshot,
) -> None:
    painter.save()
    painter.translate(-30, 8)
    painter.rotate(-25 + anim.wave_angle)
    painter.scale(anim.wave_progress, anim.wave_progress)
    painter.setPen(outline_pen)
    painter.setBrush(_qc(primary))
    painter.drawRoundedRect(QRectF(-7, -18, 13, 21), 6.5, 6.5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_qc(secondary))
    painter.drawEllipse(QPointF(-0.5, -11), 3.6, 3.0)
    painter.restore()


# --- State Indicator Overlays ---

def _draw_listening_halo(
    painter: QPainter,
    cx: float,
    cy: float,
    unit: float,
    accent: str,
    anim: AnimationSnapshot,
) -> None:
    for i in range(2):
        phase = ((anim.time * 1.4) + i * 0.5) % 1.0
        radius = (34 + phase * 22 + anim.audio_level * 12) * unit
        alpha = int((1.0 - phase) * 115 * anim.listen_pulse)
        pen = QPen(_qc(accent, alpha), (2.4 + anim.audio_level * 1.8) * unit)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)


def _draw_mic_badge(
    painter: QPainter,
    accent: str,
    bg_hex: str,
    anim: AnimationSnapshot,
) -> None:
    # Small floating circular mic pill at top-right of pet
    bx, by = 32, -32
    scale = 0.94 + anim.audio_level * 0.24
    painter.save()
    painter.translate(bx, by)
    painter.scale(scale, scale)
    painter.setPen(QPen(_qc(accent), 2.0))
    painter.setBrush(_qc(bg_hex, 245))
    painter.drawEllipse(QPointF(0, 0), 11, 11)
    # Mic capsule
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_qc(accent))
    painter.drawRoundedRect(QRectF(-2.8, -5.8, 5.6, 8.2), 2.8, 2.8)
    painter.setPen(QPen(_qc(accent), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(QRectF(-4.8, -3.5, 9.6, 7.6), -180 * 16, 180 * 16)
    painter.drawLine(QPointF(0, 4.1), QPointF(0, 6.2))
    painter.restore()


def _draw_thinking_indicator(
    painter: QPainter,
    accent: str,
    primary: str,
    anim: AnimationSnapshot,
) -> None:
    # Orbiting glowing dots clearly above right side of head/ears
    cx, cy = 33, -40
    painter.setPen(QPen(_qc(accent, 110), 1.2))
    painter.setBrush(_qc("#FFFFFF", 225))
    painter.drawEllipse(QPointF(21, -28), 2.8, 2.8)
    painter.drawEllipse(QPointF(26, -33), 3.6, 3.6)

    for i in range(3):
        angle = anim.thought_phase + i * (math.tau / 3.0)
        dx = math.cos(angle) * 9.5
        dy = math.sin(angle) * 4.8
        r = 2.9 + 0.9 * (math.sin(angle) * 0.5 + 0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_qc(accent if i % 2 == 0 else primary))
        painter.drawEllipse(QPointF(cx + dx, cy + dy), r, r)


def _draw_speaking_arcs(
    painter: QPainter,
    accent: str,
    anim: AnimationSnapshot,
) -> None:
    pen_base = QColor(accent)
    for i in range(2):
        wave = (math.sin(anim.time * 9.0 - i * 1.1) * 0.5 + 0.5)
        alpha = int(95 + 160 * wave)
        pen = QPen(
            QColor(pen_base.red(), pen_base.green(), pen_base.blue(), alpha),
            2.4,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        arc_x = 39 + i * 5.5
        r = 10 + i * 7
        painter.drawArc(QRectF(arc_x - r * 0.5, -r * 0.65, r, r * 1.3), -48 * 16, 96 * 16)


def _draw_happy_sparkles(
    painter: QPainter,
    accent: str,
    secondary: str,
    progress: float,
) -> None:
    if progress <= 0.01 or progress >= 0.99:
        return
    alpha = int((1.0 - progress) * 255)
    spread = 24 + progress * 34
    angles = (-2.3, -1.6, -0.85, -0.25, 2.85, 0.35)
    for i, ang in enumerate(angles):
        dist = spread * (0.82 + 0.22 * (i % 2))
        sx = math.cos(ang) * dist
        sy = math.sin(ang) * dist - 8
        color = _qc("#FFD166" if i % 2 == 0 else accent, alpha)
        _draw_star(painter, sx, sy, 5.2 - progress * 2.0, 2.2 - progress * 0.8, color, None)


def _draw_error_badge(
    painter: QPainter,
    accent: str,
    bg_hex: str,
    outline: str,
    anim: AnimationSnapshot,
) -> None:
    # Crisp vector '?' badge (font-independent, always sharp!)
    bob = math.sin(anim.time * 5.0) * 2.0
    painter.save()
    painter.translate(31, -33 + bob)
    painter.setPen(QPen(_qc(accent), 2.0))
    painter.setBrush(_qc(bg_hex, 248))
    painter.drawEllipse(QPointF(0, 0), 10.5, 10.5)

    q_pen = QPen(_qc(outline), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(q_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    q = QPainterPath()
    q.moveTo(-2.9, -3.2)
    q.cubicTo(-2.9, -6.2, 3.2, -6.2, 3.2, -2.7)
    q.cubicTo(3.2, -0.5, 0.1, -0.3, 0.1, 1.8)
    painter.drawPath(q)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_qc(outline))
    painter.drawEllipse(QPointF(0.1, 5.2), 1.35, 1.35)
    painter.restore()


def _draw_sleep_zzz(
    painter: QPainter,
    accent: str,
    outline: str,
    phase: float,
) -> None:
    # Crisp vector floating 'Z' letters (font-independent!)
    for i in range(3):
        p = (phase + i * 0.33) % 1.0
        x = 24 + p * 18
        y = -18 - p * 26
        scale = 0.52 + p * 0.58
        alpha = int(math.sin(p * math.pi) * 240)
        painter.save()
        painter.translate(x, y)
        painter.scale(scale, scale)
        z_pen = QPen(_qc(accent, alpha), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(z_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        z = QPainterPath()
        z.moveTo(-5.0, -5.0)
        z.lineTo(5.0, -5.0)
        z.lineTo(-5.0, 5.0)
        z.lineTo(5.0, 5.0)
        painter.drawPath(z)
        painter.restore()


def _draw_wave_accent(painter: QPainter, accent: str, t: float) -> None:
    alpha = int(170 + 80 * math.sin(t * 10.0))
    pen = QPen(_qc(accent, alpha), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawLine(QPointF(-46, -14), QPointF(-51, -19))
    painter.drawLine(QPointF(-48, -6), QPointF(-54, -7))


def _draw_star(
    painter: QPainter,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    fill: QColor,
    stroke: QColor | None,
) -> None:
    path = QPainterPath()
    for i in range(10):
        angle = -math.pi / 2 + i * (math.pi / 5)
        r = outer_r if i % 2 == 0 else inner_r
        px = cx + math.cos(angle) * r
        py = cy + math.sin(angle) * r
        if i == 0:
            path.moveTo(px, py)
        else:
            path.lineTo(px, py)
    path.closeSubpath()
    painter.setPen(QPen(stroke, 1.0) if stroke is not None else Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    painter.drawPath(path)
