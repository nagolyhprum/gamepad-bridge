"""Draws the app icon and writes icon.icns next to this file (run by build_app.sh)."""
import os
import subprocess
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
S = 2048  # draw big, then scale down for smooth edges


def rrect(surf, color, rect, radius):
    pygame.draw.rect(surf, color, rect, border_radius=radius)


def draw():
    pygame.init()
    img = pygame.Surface((S, S), pygame.SRCALPHA)

    # Background tile (macOS icons leave a margin around the rounded square).
    m = int(S * 0.098)
    tile = pygame.Rect(m, m, S - 2 * m, S - 2 * m)
    bg = pygame.Surface((S, S), pygame.SRCALPHA)
    top, bot = (58, 64, 92), (26, 29, 44)
    for y in range(tile.top, tile.bottom):
        t = (y - tile.top) / tile.height
        c = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        pygame.draw.line(bg, c, (tile.left, y), (tile.right, y))
    mask = pygame.Surface((S, S), pygame.SRCALPHA)
    rrect(mask, (255, 255, 255, 255), tile, int(tile.width * 0.225))
    bg.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    img.blit(bg, (0, 0))

    cx, cy = S // 2, int(S * 0.52)
    body_c, shade_c = (236, 238, 245), (200, 204, 218)

    # Controller body: wide rounded bar plus two grips.
    bw, bh = int(S * 0.56), int(S * 0.27)
    body = pygame.Rect(0, 0, bw, bh)
    body.center = (cx, cy - int(S * 0.02))
    rrect(img, shade_c, body.move(0, int(S * 0.012)), int(bh * 0.5))
    for sx in (-1, 1):
        gx = cx + sx * int(bw * 0.40)
        pygame.draw.circle(img, shade_c, (gx, cy + int(S * 0.095)), int(S * 0.115))
    rrect(img, body_c, body, int(bh * 0.5))
    for sx in (-1, 1):
        gx = cx + sx * int(bw * 0.40)
        pygame.draw.circle(img, body_c, (gx, cy + int(S * 0.085)), int(S * 0.115))

    dark = (44, 48, 70)
    # D-pad (left).
    dx, dy = cx - int(bw * 0.30), body.centery
    a, b = int(S * 0.052), int(S * 0.018)
    rrect(img, dark, pygame.Rect(dx - a, dy - b, 2 * a, 2 * b), b)
    rrect(img, dark, pygame.Rect(dx - b, dy - a, 2 * b, 2 * a), b)

    # Four face buttons (right), the SDL diamond.
    fx, fy, r, d = cx + int(bw * 0.30), body.centery, int(S * 0.022), int(S * 0.048)
    for ox, oy, col in ((0, -d, (86, 170, 255)), (d, 0, (255, 110, 110)),
                        (0, d, (120, 220, 140)), (-d, 0, (255, 205, 90))):
        pygame.draw.circle(img, col, (fx + ox, fy + oy), r)

    # Small sticks / center dots.
    pygame.draw.circle(img, dark, (cx - int(bw * 0.10), body.centery + int(S * 0.045)), int(S * 0.030))
    pygame.draw.circle(img, dark, (cx + int(bw * 0.10), body.centery + int(S * 0.045)), int(S * 0.030))
    for sx in (-1, 1):
        pygame.draw.circle(img, dark, (cx + sx * int(bw * 0.045), body.centery - int(S * 0.03)), int(S * 0.012))
    return img


def main():
    big = draw()
    with tempfile.TemporaryDirectory() as tmp:
        iconset = os.path.join(tmp, "icon.iconset")
        os.makedirs(iconset)
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = size * scale
                small = pygame.transform.smoothscale(big, (px, px))
                name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                pygame.image.save(small, os.path.join(iconset, name))
        out = os.path.join(HERE, "icon.icns")
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", out], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
