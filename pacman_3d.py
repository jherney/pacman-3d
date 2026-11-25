#!/usr/bin/env python3
"""PAC-MAN 3D - third-person, PlayStation-era Pac-Man in your terminal.

The camera trails behind Pac-Man through a raycast 3D maze. Eat every pellet,
grab power pellets to chomp the ghosts, don't get caught.

Controls: A/D or left/right = turn (relative to where you're heading, queued
until the next opening), S or down = U-turn, Q = quit.
"""
import math
import os
import random
import select
import shutil
import sys
import termios
import time
import tty

DIRS = [(0, -1), (1, 0), (0, 1), (-1, 0)]  # N E S W
CW, CH = 10, 7                              # maze size in cells
GW, GH = CW * 2 + 1, CH * 2 + 1             # grid size incl. walls
FOV = math.radians(75)
R = '\033[0m'
CAM_BACK = 1.3
GHOST_COLORS = [196, 213, 51, 208]          # blinky, pinky, inky, clyde


def col(n):
    return f'\033[38;5;{n}m'


BLANK = (R, ' ')
WALL_SHADES = [(33, '█'), (27, '█'), (27, '▓'), (21, '▓'), (21, '▒'), (19, '░')]
WALL_LIMITS = [1.5, 3, 5, 7, 10]


def make_maze():
    g = [['#'] * GW for _ in range(GH)]
    g[1][1] = ' '
    stack, seen = [(0, 0)], {(0, 0)}
    while stack:
        cx, cy = stack[-1]
        nb = [(cx + dx, cy + dy, dx, dy) for dx, dy in DIRS
              if 0 <= cx + dx < CW and 0 <= cy + dy < CH and (cx + dx, cy + dy) not in seen]
        if not nb:
            stack.pop()
            continue
        nx, ny, dx, dy = random.choice(nb)
        g[2 * cy + 1 + dy][2 * cx + 1 + dx] = ' '
        g[2 * ny + 1][2 * nx + 1] = ' '
        seen.add((nx, ny))
        stack.append((nx, ny))
    for _ in range(CW * CH // 3):  # knock out walls so there are loops to run around
        x, y = random.randrange(1, GW - 1), random.randrange(1, GH - 1)
        if g[y][x] == '#' and x % 2 != y % 2:
            g[y][x] = ' '
    return g


class Mover:
    """Moves cell to cell; t is progress (0..1) toward the next cell in direction d."""

    def __init__(self, cx, cy, d, speed):
        self.cx, self.cy, self.d, self.speed = cx, cy, d, speed
        self.t = 0.0
        self.moving = False

    def pos(self):
        if not self.moving:
            return self.cx + 0.5, self.cy + 0.5
        dx, dy = DIRS[self.d]
        return self.cx + 0.5 + dx * self.t, self.cy + 0.5 + dy * self.t

    def advance(self, dt, pick):
        if not self.moving:
            d = pick(self)
            if d is None:
                return
            self.d, self.moving, self.t = d, True, 0.0
        self.t += self.speed * dt
        while self.t >= 1:
            dx, dy = DIRS[self.d]
            self.cx += dx
            self.cy += dy
            self.t -= 1
            d = pick(self)
            if d is None:
                self.moving, self.t = False, 0.0
                return
            self.d = d


class Ghost(Mover):
    def __init__(self, color):
        super().__init__(0, 0, 0, 3.0)
        self.color = color
        self.scared = False
        self.delay = 0.0


class Game:
    def __init__(self, W, H):
        self.W, self.H = W, H
        self.level, self.score, self.lives = 1, 0, 3
        self.over = False
        self.msg = ''
        self.new_level()

    # ---- setup ----
    def new_level(self):
        self.grid = make_maze()
        self.pellets = {(x, y) for y in range(1, GH, 2) for x in range(1, GW, 2)}
        self.power_pellets = {(1, 1), (GW - 2, 1), (1, GH - 2), (GW - 2, GH - 2)}
        self.start = (GW // 2 | 1, GH - 2)
        self.house = (GW // 2 | 1, CH // 2 * 2 + 1)
        self.pellets -= {self.start, self.house}
        self.pellets -= self.power_pellets
        self.ghosts = [Ghost(c) for c in GHOST_COLORS]
        self.reset_positions()

    def reset_positions(self):
        self.pac = Mover(*self.start, 0, 4.6)
        self.pac.d = next(d for d in range(4) if self.open(*self.start, d))
        self.want = None
        self.power = 0.0
        self.chain = 0
        for i, g in enumerate(self.ghosts):
            g.cx, g.cy = self.house
            g.moving, g.t, g.scared = False, 0.0, False
            g.delay = 1.0 + 2.0 * i
        self.cam_ang = math.atan2(DIRS[self.pac.d][1], DIRS[self.pac.d][0])
        self.ready = 2.0

    def open(self, x, y, d):
        dx, dy = DIRS[d]
        return self.grid[y + dy][x + dx] != '#'

    # ---- input ----
    def handle(self, s):
        i = 0
        while i < len(s):
            if s.startswith('\x1b[', i) and i + 2 < len(s):
                key = {'A': 'w', 'B': 's', 'C': 'd', 'D': 'a'}.get(s[i + 2], '')
                i += 3
            else:
                key = s[i].lower()
                i += 1
            p = self.pac
            base = self.want if self.want is not None else p.d
            if key == 'q':
                return True
            if key == 'a':
                self.want = (base - 1) % 4
            elif key == 'd':
                self.want = (base + 1) % 4
            elif key == 's':
                if p.moving:  # U-turn mid-corridor
                    dx, dy = DIRS[p.d]
                    p.cx += dx
                    p.cy += dy
                    p.t = 1 - p.t
                    p.d = (p.d + 2) % 4
                    self.want = None
                else:
                    self.want = (p.d + 2) % 4
        return False

    # ---- AI / movement ----
    def pac_pick(self, m):
        if self.want is not None and self.open(m.cx, m.cy, self.want):
            d, self.want = self.want, None
            return d
        return m.d if self.open(m.cx, m.cy, m.d) else None

    def ghost_pick(self, g):
        opts = [d for d in range(4) if self.open(g.cx, g.cy, d) and d != (g.d + 2) % 4]
        if not opts:
            opts = [(g.d + 2) % 4]
        px, py = self.pac.cx, self.pac.cy

        def dist(d):
            dx, dy = DIRS[d]
            return abs(g.cx + dx - px) + abs(g.cy + dy - py)

        if g.scared:
            return max(opts, key=dist) if random.random() < 0.7 else random.choice(opts)
        return min(opts, key=dist) if random.random() < 0.7 + 0.03 * self.level else random.choice(opts)

    def update(self, dt):
        if self.ready > 0:
            self.ready -= dt
            return
        if self.power > 0:
            self.power -= dt
            if self.power <= 0:
                for g in self.ghosts:
                    g.scared = False
        self.pac.advance(dt, self.pac_pick)
        px, py = self.pac.pos()
        cell = (int(px), int(py))
        if cell in self.pellets:
            self.pellets.discard(cell)
            self.score += 10
        elif cell in self.power_pellets:
            self.power_pellets.discard(cell)
            self.score += 50
            self.power, self.chain = 7.0, 0
            for g in self.ghosts:
                g.scared = True
        if not self.pellets and not self.power_pellets:
            self.level += 1
            self.score += 500
            self.new_level()
            return
        for g in self.ghosts:
            if g.delay > 0:
                g.delay -= dt
                continue
            g.speed = (3.0 + 0.25 * (self.level - 1)) * (0.6 if g.scared else 1)
            g.advance(dt, self.ghost_pick)
            gx, gy = g.pos()
            if math.hypot(gx - px, gy - py) < 0.6:
                if g.scared:
                    self.chain += 1
                    self.score += 100 * 2 ** self.chain
                    g.cx, g.cy = self.house
                    g.moving, g.t, g.scared, g.delay = False, 0.0, False, 3.0
                else:
                    self.lives -= 1
                    if self.lives <= 0:
                        self.over = True
                    else:
                        self.reset_positions()
                    return
        target = math.atan2(DIRS[self.pac.d][1], DIRS[self.pac.d][0])
        diff = (target - self.cam_ang + math.pi) % (2 * math.pi) - math.pi
        self.cam_ang += diff * min(1.0, dt * 7)

    # ---- rendering ----
    def camera(self):
        px, py = self.pac.pos()
        bx, by = -math.cos(self.cam_ang), -math.sin(self.cam_ang)
        dist = 0.0
        while dist < CAM_BACK:
            nd = dist + 0.05
            if self.grid[int(py + by * nd)][int(px + bx * nd)] == '#':
                break
            dist = nd
        dist = max(0.0, dist - 0.15)
        return px + bx * dist, py + by * dist

    def render(self):
        W, H = self.W, self.H
        grid = [[BLANK] * W for _ in range(H)]
        cx, cy = self.camera()
        ang = self.cam_ang
        zbuf = [1e9] * W

        for y in range(H // 2 + 2, H):  # floor
            grid[y] = [(col(236 if y < H * 0.75 else 239), '·')] * W

        for c in range(W):  # walls (DDA raycast)
            a = ang + (c / W - 0.5) * FOV
            dx, dy = math.cos(a), math.sin(a)
            mx, my = int(cx), int(cy)
            ddx = abs(1 / dx) if dx else 1e30
            ddy = abs(1 / dy) if dy else 1e30
            sx, sdx = (1, (mx + 1 - cx) * ddx) if dx > 0 else (-1, (cx - mx) * ddx)
            sy, sdy = (1, (my + 1 - cy) * ddy) if dy > 0 else (-1, (cy - my) * ddy)
            side = 0
            for _ in range(64):
                if self.grid[my][mx] == '#':
                    break
                if sdx < sdy:
                    sdx += ddx
                    mx += sx
                    side = 0
                else:
                    sdy += ddy
                    my += sy
                    side = 1
            dist = max(((sdx - ddx) if side == 0 else (sdy - ddy)) * math.cos(a - ang), 0.1)
            zbuf[c] = dist
            h = min(H, int(H / dist))
            top = (H - h) // 2
            idx = sum(dist > lim for lim in WALL_LIMITS)
            color, ch = WALL_SHADES[min(idx + side, len(WALL_SHADES) - 1)]
            for y in range(top, top + h):
                grid[y][c] = (col(color), ch)
            if h >= 4:  # neon trim
                grid[top][c] = (col(51), '▀')
                grid[top + h - 1][c] = (col(51), '▄')

        sprites = []  # (world x, world y, scale, shape, lift)
        now = time.time()
        for (x, y) in self.pellets:
            sprites.append((x + 0.5, y + 0.5, 0.12, self.shape_ball(230), 0.0))
        pulse = 0.3 + 0.05 * math.sin(now * 8)
        for (x, y) in self.power_pellets:
            sprites.append((x + 0.5, y + 0.5, pulse, self.shape_ball(226), 0.05))
        for g in self.ghosts:
            gx, gy = g.pos()
            color = g.color
            if g.scared:
                color = 255 if self.power < 2 and int(now * 6) % 2 else 21
            sprites.append((gx, gy, 0.7, self.shape_ghost(color, g.scared), 0.0))
        px, py = self.pac.pos()
        lift = 0.08 * abs(math.sin(now * 12)) if self.pac.moving else 0.0
        sprites.append((px, py, 0.65, self.shape_ball(226, shaded=True), lift))

        sprites.sort(key=lambda s: -math.hypot(s[0] - cx, s[1] - cy))
        for wx, wy, scale, shape, lift in sprites:
            self.draw_sprite(grid, zbuf, cx, cy, ang, wx, wy, scale, shape, lift)

        self.draw_minimap(grid)
        if self.ready > 0:
            self.text(grid, H // 2, f'LEVEL {self.level} - READY!', 226)
        if self.over:
            self.text(grid, H // 2, 'GAME OVER', 196)

        lines = []
        for row in grid:
            last, parts = None, []
            for code, ch in row:
                if code != last:
                    parts.append(code)
                    last = code
                parts.append(ch)
            lines.append(''.join(parts) + R + '\033[K')
        hearts = '♥ ' * self.lives
        power = f'  POWER {"█" * int(self.power) }' if self.power > 0 else ''
        left = len(self.pellets) + len(self.power_pellets)
        hud = (f"\033[1;33mSCORE {self.score:>6}\033[0m  \033[1;31m{hearts}\033[0m"
               f" \033[1;36mLEVEL {self.level}\033[0m  pellets left: {left}\033[1;34m{power}\033[0m")
        keys = '\033[90mA/D turn  S u-turn  Q quit\033[0m'
        return '\033[H' + '\n'.join(lines) + '\n' + hud + '\033[K\n' + keys + '\033[K'

    def draw_sprite(self, grid, zbuf, cx, cy, ang, wx, wy, scale, shape, lift):
        W, H = self.W, self.H
        vx, vy = wx - cx, wy - cy
        rel = (math.atan2(vy, vx) - ang + math.pi) % (2 * math.pi) - math.pi
        perp = math.hypot(vx, vy) * math.cos(rel)
        if perp < 0.2 or abs(rel) > FOV / 2 + 0.6:
            return
        rows = max(1, int(H * scale / perp))
        cols = rows * 2  # terminal cells are ~2x taller than wide
        mid = int((rel / FOV + 0.5) * W)
        top = H // 2 + int(H / perp / 2) - int(H * lift / perp) - rows
        for r in range(rows):
            y = top + r
            if not 0 <= y < H:
                continue
            v = (r + 0.5) / rows * 2 - 1
            for c in range(cols):
                x = mid - cols // 2 + c
                if 0 <= x < W and perp < zbuf[x]:
                    px = shape((c + 0.5) / cols * 2 - 1, v)
                    if px:
                        grid[y][x] = px

    @staticmethod
    def shape_ball(color, shaded=False):
        def f(u, v):
            r = u * u + v * v
            if r > 1:
                return None
            if shaded:
                return (col(color if r < 0.55 else 220), '█' if r < 0.55 else '▓')
            return (col(color), '█')
        return f

    @staticmethod
    def shape_ghost(color, scared):
        def f(u, v):
            if v < 0 and u * u + v * v > 1:
                return None
            if v > 0.65 and int((u + 1) * 3) % 2 == 0:
                return None
            if -0.5 < v < 0.0 and 0.15 < abs(u) < 0.6:
                return (col(231), '█') if abs(abs(u) - 0.45) > 0.1 else (col(21), '█')
            if scared and v > 0.1 and abs(u) < 0.7 and int((u + 1) * 5) % 2:
                return (col(231), '▀')
            return (col(color), '█')
        return f

    def draw_minimap(self, grid):
        if self.H < GH + 1 or self.W < GW + 20:
            return
        ox = self.W - GW - 1
        for y in range(GH):
            for x in range(GW):
                if self.grid[y][x] == '#':
                    cell = (col(19), '█')
                elif (x, y) in self.power_pellets:
                    cell = (col(226), 'o')
                elif (x, y) in self.pellets:
                    cell = (col(250), '·')
                else:
                    cell = BLANK
                grid[y][ox + x] = cell
        for g in self.ghosts:
            gx, gy = g.pos()
            grid[int(gy)][ox + int(gx)] = (col(21 if g.scared else g.color), 'G')
        px, py = self.pac.pos()
        grid[int(py)][ox + int(px)] = (col(226), 'C')

    def text(self, grid, y, s, color):
        x = (self.W - len(s)) // 2
        for i, ch in enumerate(s):
            grid[y][x + i] = ('\033[1m' + col(color), ch)


def main():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("pacman_3d.py needs a real interactive terminal. "
                 "Run it in a terminal window: python3 pacman_3d.py")
    cols, rows = shutil.get_terminal_size((80, 24))
    W, H = max(40, min(cols - 1, 110)), max(14, min(rows - 4, 32))
    print('\033[1;33m' + r"""
   ___  _   ___       __  __   _   _  _     _____ ___
  | _ \/_\ / __|     |  \/  | /_\ | \| |   |__ / |   \
  |  _/ _ \ (__ ____ | |\/| |/ _ \| .` |    |_ \ | |) |
  |_|/_/ \_\___|    |_|  |_/_/ \_\_|\_|   |___/ |___/
""" + '\033[0m')
    print("  A / D (or arrows) turn Pac-Man, S = U-turn, Q = quit.")
    print("  Eat every pellet. Power pellets let you chomp the ghosts.\n")
    input("  Press ENTER to start...")

    game = Game(W, H)
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        sys.stdout.write('\033[?25l\033[2J')
        last = time.time()
        while True:
            now = time.time()
            dt = min(now - last, 0.1)
            last = now
            if select.select([fd], [], [], 0)[0]:
                if game.handle(os.read(fd, 64).decode(errors='ignore')):
                    break
            game.update(dt)
            sys.stdout.write(game.render())
            sys.stdout.flush()
            if game.over:
                time.sleep(2.5)
                break
            time.sleep(max(0.0, 0.05 - (time.time() - now)))
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write('\033[?25h\033[0m\n')
    print(f"Final score: {game.score}  (level {game.level})")


if __name__ == '__main__':
    main()
