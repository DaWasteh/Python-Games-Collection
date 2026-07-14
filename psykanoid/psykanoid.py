"""Psykanoid - Ein modernes Breakout im 2000er-Neon-Stil.

Steuerung:
    Spieler 1: A / D bewegen, W startet den Ball
    Spieler 2: Pfeil links / rechts bewegen, O startet den Ball
    ESC: zurueck ins Menue, im Menue: Spiel beenden
"""
import pygame
import random
import math
import sys

# ============================================================================
# KONSTANTEN & INITIALISIERUNG
# ============================================================================
pygame.init()

SCREEN_WIDTH = 1024
SCREEN_HEIGHT = 768
FPS = 60

# Spielmodus (Module-Level fuer Paddle-Klassen Zugriff, wird von Game synchron gehalten)
GAME_MODE = "2PLAYER"

# Farben (2000er Neon-Stil)
BG_COLOR = (10, 10, 20)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
COLOR_P1 = (0, 255, 240)      # Neon-Cyan
COLOR_P2 = (255, 60, 120)     # Neon-Rosa

# Steinfarben (2000er Neon-Palette)
BRICK_COLORS = [
    (255, 50, 80),     # Neon-Rot
    (255, 120, 40),    # Neon-Orange
    (255, 220, 0),     # Neon-Gelb
    (80, 255, 120),    # Neon-Gruen
    (0, 255, 200),     # Neon-Tuerkis
    (80, 120, 255),    # Neon-Blau
    (180, 60, 255),    # Neon-Lila
    (255, 80, 200)     # Neon-Magenta
]
COLOR_BRICK_DAMAGED = (200, 120, 80)  # Orange-grau nach dem ersten Treffer

# Spiel-Dimensionen
PADDLE_WIDTH = 120
PADDLE_HEIGHT = 15
PADDLE_SPEED = 8
PADDLE_CORNER_RADIUS = 8

BALL_RADIUS = 8
BASE_BALL_SPEED = 7

GRID_ROWS = 6
GRID_COLS = 10
BRICK_WIDTH = 80
BRICK_HEIGHT = 25
BRICK_PADDING = 8
BRICK_OFFSET_TOP = 70
BRICK_BORDER_RADIUS = 4

MAX_LIVES = 3
LEVEL_CLEAR_BONUS = 500


def lighten(color, amount):
    """Hellt eine RGB-Farbe auf."""
    return tuple(min(255, c + amount) for c in color[:3])


def darken(color, amount):
    """Dunkelt eine RGB-Farbe ab."""
    return tuple(max(0, c - amount) for c in color[:3])


def draw_heart(surface, cx, cy, size, color, filled=True):
    """Zeichnet ein kleines Herz (Lebensanzeige) - kein Emoji-Font noetig."""
    r = max(2, size // 3)
    points = [(cx - 2 * r + 1, cy + r // 2), (cx + 2 * r - 1, cy + r // 2), (cx, cy + int(2.4 * r))]
    if filled:
        pygame.draw.circle(surface, color, (cx - r, cy), r)
        pygame.draw.circle(surface, color, (cx + r, cy), r)
        pygame.draw.polygon(surface, color, points)
    else:
        pygame.draw.circle(surface, color, (cx - r, cy), r, 1)
        pygame.draw.circle(surface, color, (cx + r, cy), r, 1)
        pygame.draw.polygon(surface, color, points, 1)


def create_background_surface():
    """Erstellt einen weichen Gradient-Hintergrund mit Sternen und Neon-Glows.

    Wird einmalig vorgerendert - im Spiel wird nur geblittet.
    """
    bg = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    top = (6, 7, 22)
    mid = (18, 13, 44)
    bottom = (9, 8, 26)
    for y in range(SCREEN_HEIGHT):
        t = y / (SCREEN_HEIGHT - 1)
        if t < 0.55:
            k = t / 0.55
            c0, c1 = top, mid
        else:
            k = (t - 0.55) / 0.45
            c0, c1 = mid, bottom
        color = tuple(int(c0[i] + (c1[i] - c0[i]) * k) for i in range(3))
        pygame.draw.line(bg, color, (0, y), (SCREEN_WIDTH, y))

    # Deterministisches Sternenfeld
    rnd = random.Random(2000)
    for _ in range(150):
        x = rnd.randrange(SCREEN_WIDTH)
        y = rnd.randrange(SCREEN_HEIGHT)
        b = rnd.randint(40, 150)
        size = 2 if rnd.random() < 0.07 else 1
        pygame.draw.circle(bg, (b, b, min(255, b + 35)), (x, y), size)

    # Weiche Neon-Glows in den unteren Ecken (Spielerfarben)
    glow = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
    for center, col in [((0, SCREEN_HEIGHT), COLOR_P1), ((SCREEN_WIDTH, SCREEN_HEIGHT), COLOR_P2)]:
        for radius, alpha in [(420, 9), (300, 12), (190, 16)]:
            pygame.draw.circle(glow, (*col, alpha), center, radius)
    bg.blit(glow, (0, 0))
    return bg


# ============================================================================
# PARTIKEL
# ============================================================================
class Particle:
    """Ein einzelnes Partikel fuer Explosions-Effekte."""

    def __init__(self, x, y, color):
        self.x = float(x)
        self.y = float(y)
        self.dx = random.uniform(-3, 3)
        self.dy = random.uniform(-3, 3)
        self.life = 1.0
        self.decay = random.uniform(0.02, 0.05)
        self.size = random.randint(2, 5)
        self.color = color

    def update(self):
        self.x += self.dx
        self.y += self.dy
        self.dy += 0.1  # Schwerkraft
        self.life -= self.decay

    def draw(self, screen):
        if self.life <= 0:
            return
        size = max(1, int(self.size * self.life))
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.rect(surf, (*self.color[:3], int(255 * self.life)), (0, 0, size, size))
        screen.blit(surf, (int(self.x - size / 2), int(self.y - size / 2)))


# ============================================================================
# SOUND MANAGER
# ============================================================================
class SoundManager:
    """Verwaltet alle Sounds im Spiel.

    WICHTIGER HINWEIS FUER .WAV DATEIEN:
    Um eigene Sounds zu nutzen, kommentiere die Synth-Generierung aus und
    nutze pygame.mixer.Sound() wie hier gezeigt:

    self.sounds['wall_hit'] = pygame.mixer.Sound('sounds/wall_hit.wav')
    """

    def __init__(self):
        try:
            pygame.mixer.init()
        except pygame.error:
            self.sounds = {}
            return
        self.sounds = {}
        self._load_synth_sounds()

    def _load_synth_sounds(self):
        """Generiert einfache synthetische Beeps ohne externe Dateien."""
        try:
            import numpy as np
            sample_rate = 44100

            def make_beep(freq, duration, vol=0.1):
                t = np.linspace(0, duration, int(sample_rate * duration), False)
                wave = np.sin(freq * t * 2 * np.pi)
                audio = np.zeros((len(t), 2), dtype=np.int16)
                max_amp = 32767 * vol
                audio[:, 0] = wave * max_amp
                audio[:, 1] = wave * max_amp
                return pygame.sndarray.make_sound(audio)

            self.sounds['paddle_hit'] = make_beep(440, 0.1)
            self.sounds['brick_hit'] = make_beep(880, 0.1)
            self.sounds['wall_hit'] = make_beep(220, 0.1)
            self.sounds['game_over'] = make_beep(110, 0.5, 0.3)
            self.sounds['life_lost'] = make_beep(150, 0.3, 0.2)
            self.sounds['level_up'] = make_beep(660, 0.25, 0.15)
        except ImportError:
            print("Info: NumPy nicht gefunden. Synthetische Sounds werden deaktiviert.")
            self.sounds = {}  # Bleibt stumm, Spiel crasht aber nicht

    def play(self, name):
        if name in self.sounds and self.sounds[name]:
            self.sounds[name].play()


# ============================================================================
# SPIEL-OBJEKTE
# ============================================================================
class Paddle:
    def __init__(self, x, color, player_num):
        self.rect = pygame.Rect(x, SCREEN_HEIGHT - 50, PADDLE_WIDTH, PADDLE_HEIGHT)
        self.color = color
        self.player_num = player_num
        self.speed = PADDLE_SPEED

    def hide(self):
        """Nimmt das Paddle aus dem Spiel (Singleplayer / Spieler ausgeschieden)."""
        self.rect.width = 0
        self.rect.height = 0

    @property
    def visible(self):
        return self.rect.width > 0

    def move(self, keys):
        if self.player_num == 1:
            if keys[pygame.K_a] and self.rect.left > 0:
                self.rect.x -= self.speed
            if keys[pygame.K_d] and self.rect.right < SCREEN_WIDTH:
                self.rect.x += self.speed
        else:
            if GAME_MODE == "2PLAYER":
                if keys[pygame.K_LEFT] and self.rect.left > 0:
                    self.rect.x -= self.speed
                if keys[pygame.K_RIGHT] and self.rect.right < SCREEN_WIDTH:
                    self.rect.x += self.speed

    def draw(self, screen):
        # Mehrschichtiger Glow-Effekt (wie 2000er Neon)
        for i in range(3, 0, -1):
            glow_size = self.rect.width + i * 8
            glow_height = self.rect.height + i * 8
            alpha = max(5, 30 - i * 10)
            glow_surf = pygame.Surface((glow_size, glow_height), pygame.SRCALPHA)
            pygame.draw.rect(glow_surf, (*self.color[:3], alpha), (0, 0, glow_size, glow_height),
                             border_radius=PADDLE_CORNER_RADIUS + i * 2)
            screen.blit(glow_surf, (self.rect.x - i * 4, self.rect.y - i * 4))

        # Hauptpaddle mit abgerundeten Ecken
        pygame.draw.rect(screen, self.color, self.rect, border_radius=PADDLE_CORNER_RADIUS)

        # Hellerer Strich oben fuer 3D-Effekt
        highlight = pygame.Surface((self.rect.width - 10, 5), pygame.SRCALPHA)
        pygame.draw.rect(highlight, (255, 255, 255, 110), (0, 0, self.rect.width - 10, 5), border_radius=3)
        screen.blit(highlight, (self.rect.x + 5, self.rect.y + 2))

        # Unten dunklerer Strich fuer Schatten-Effekt
        shadow = pygame.Surface((self.rect.width - 10, 3), pygame.SRCALPHA)
        pygame.draw.rect(shadow, (0, 0, 0, 90), (0, 0, self.rect.width - 10, 3), border_radius=2)
        screen.blit(shadow, (self.rect.x + 5, self.rect.y + self.rect.height - 5))

        # Heller Rand in Paddlefarbe statt hartem Weiss
        pygame.draw.rect(screen, lighten(self.color, 70), self.rect, 2, border_radius=PADDLE_CORNER_RADIUS)


class Ball:
    def __init__(self, x, y, color, player_num):
        self.color = color
        self.player_num = player_num
        self.radius = BALL_RADIUS
        self.trail = []
        self.max_trail = 8
        self.active = True          # False = Spieler ausgeschieden, Ball raus
        self.base_speed = BASE_BALL_SPEED
        self.reset(x, y)

    def reset(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.trail = []
        self.launched = False  # Ball klebt am Paddle bis zur Starttaste

        # Zufaelliger Startwinkel (leicht nach oben) - wird beim Start verwendet
        self._launch_angle = random.uniform(math.pi / 4, 3 * math.pi / 4)
        self.dx = 0
        self.dy = 0

    def launch(self):
        """Startet den Ball mit zufaelligem Winkel (wenn er noch am Paddle klebt)."""
        if not self.launched:
            self.launched = True
            self.dx = self.base_speed * math.cos(self._launch_angle)
            self.dy = -self.base_speed * abs(math.sin(self._launch_angle))

    def stick_to(self, paddle):
        """Setzt den Ball zurueck auf das Paddle (nach Lebensverlust)."""
        self.reset(paddle.rect.centerx, paddle.rect.top - self.radius)
        self.color = paddle.color
        self.player_num = paddle.player_num

    def update(self, paddle=None):
        # Wenn Ball noch nicht gestartet wurde, klebt er am Paddle
        if not self.launched and paddle:
            self.x = paddle.rect.centerx
            self.y = paddle.rect.top - self.radius
            return

        self.trail.append((self.x, self.y))
        if len(self.trail) > self.max_trail:
            self.trail.pop(0)

        self.x += self.dx
        self.y += self.dy

    def get_rect(self):
        return pygame.Rect(int(self.x - self.radius), int(self.y - self.radius),
                           self.radius * 2, self.radius * 2)

    def draw(self, screen):
        # Trail-Schweifeffekt (wie 2000er Arcade)
        for i, (tx, ty) in enumerate(self.trail):
            alpha = int(80 * (i / self.max_trail))
            size = int(self.radius * 0.6 * (i / self.max_trail))
            if size > 0:
                trail_surf = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
                pygame.draw.circle(trail_surf, (*self.color[:3], alpha), (size, size), size)
                screen.blit(trail_surf, (int(tx - size), int(ty - size)))

        # Mehrschichtiger Glow-Effekt
        for i in range(4, 0, -1):
            glow_radius = self.radius + i * 4
            alpha = max(5, 50 - i * 12)
            glow_surf = pygame.Surface((glow_radius * 2, glow_radius * 2), pygame.SRCALPHA)
            pygame.draw.circle(glow_surf, (*self.color[:3], alpha), (glow_radius, glow_radius), glow_radius)
            screen.blit(glow_surf, (int(self.x - glow_radius), int(self.y - glow_radius)))

        # Hauptball
        pygame.draw.circle(screen, self.color, (int(self.x), int(self.y)), self.radius)

        # Lichtpunkt (3D-Effekt)
        light_offset = self.radius // 3
        pygame.draw.circle(screen, WHITE, (int(self.x - light_offset), int(self.y - light_offset)), 2)


class Brick:
    def __init__(self, x, y, color):
        self.rect = pygame.Rect(x, y, BRICK_WIDTH, BRICK_HEIGHT)
        self.base_color = color

        # 30% Chance fuer einen 2-Treffer-Stein
        self.max_hits = 2 if random.random() < 0.3 else 1
        self.hits = 0

        # Deterministisches Riss-Muster pro Stein
        rnd = random.Random(x * 31 + y * 17)
        cx, cy = BRICK_WIDTH // 2, BRICK_HEIGHT // 2
        self._cracks = []
        for _ in range(3):
            sx = rnd.randint(8, BRICK_WIDTH - 8)
            sy = rnd.randint(3, BRICK_HEIGHT - 3)
            self._cracks.append(((cx, cy), (sx, sy)))

    def hit(self):
        self.hits += 1
        return self.hits >= self.max_hits

    def draw(self, screen):
        # Farbwechsel nach dem ersten Treffer
        damaged = self.hits > 0 and self.max_hits == 2
        current_color = COLOR_BRICK_DAMAGED if damaged else self.base_color

        # Weicher Schatten (versetzt, echtes Alpha via SRCALPHA)
        shadow_surf = pygame.Surface((self.rect.width, self.rect.height), pygame.SRCALPHA)
        pygame.draw.rect(shadow_surf, (0, 0, 0, 70), shadow_surf.get_rect(),
                         border_radius=BRICK_BORDER_RADIUS + 1)
        screen.blit(shadow_surf, (self.rect.x + 3, self.rect.y + 3))

        # Hauptstein mit abgerundeten Ecken
        pygame.draw.rect(screen, current_color, self.rect, border_radius=BRICK_BORDER_RADIUS)

        # Oberseite heller, Unterseite dunkler (3D-Effekt)
        shade = pygame.Surface((self.rect.width - 6, self.rect.height - 4), pygame.SRCALPHA)
        pygame.draw.rect(shade, (255, 255, 255, 70), (0, 0, self.rect.width - 6, 5), border_radius=3)
        pygame.draw.rect(shade, (0, 0, 0, 70), (0, self.rect.height - 7, self.rect.width - 6, 3), border_radius=2)
        screen.blit(shade, (self.rect.x + 3, self.rect.y + 2))

        # Rand in aufgehellter Steinfarbe statt hartem Weiss
        pygame.draw.rect(screen, lighten(current_color, 60), self.rect, 1, border_radius=BRICK_BORDER_RADIUS)

        if damaged:
            # Risse zeigen den Schaden an
            crack_color = darken(current_color, 100)
            for (sx, sy), (ex, ey) in self._cracks:
                pygame.draw.line(screen, crack_color,
                                 (self.rect.x + sx, self.rect.y + sy),
                                 (self.rect.x + ex, self.rect.y + ey), 1)
        elif self.max_hits == 2:
            # 2-Treffer-Anzeige (kleiner Punkt)
            pygame.draw.circle(screen, WHITE, (self.rect.centerx, self.rect.centery), 3)


# ============================================================================
# HAUPTSPIEL-KLASSE
# ============================================================================
class Game:
    def __init__(self):
        self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        pygame.display.set_caption("Psykanoid - Breakout")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 48)
        self.small_font = pygame.font.Font(None, 24)
        self.big_font = pygame.font.Font(None, 72)

        self.sound_manager = SoundManager()
        self.running = True
        self.state = "MENU"  # MENU, PLAYING, GAME_OVER
        self.game_mode = "2PLAYER"  # "SINGLEPLAYER" oder "2PLAYER"
        self.level = 1
        self.level_flash_frames = 0

        self.particles = []
        self.bg_surface = create_background_surface()

        self.scores = {1: 0, 2: 0}
        self.lives = {1: MAX_LIVES, 2: MAX_LIVES}
        self.paddles = []
        self.balls = []
        self.bricks = []

        self._sync_mode()

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def _sync_mode(self):
        """Haelt die Modul-Globale fuer die Paddle-Steuerung synchron."""
        global GAME_MODE
        GAME_MODE = self.game_mode

    def _start_run(self):
        """Startet ein komplett neues Spiel im gewaehlten Modus."""
        self._sync_mode()
        self.level = 1
        self.scores = {1: 0, 2: 0}
        self.lives = {1: MAX_LIVES, 2: MAX_LIVES}
        if self.game_mode == "SINGLEPLAYER":
            self.lives[2] = 0
        self._build_level()
        self.state = "PLAYING"

    def _next_level(self):
        """Naechstes Level: Steine neu, Scores und Leben bleiben erhalten."""
        self.level += 1
        self.level_flash_frames = 120
        self.sound_manager.play('level_up')
        for player in (1, 2):
            if self.lives[player] > 0:
                self.scores[player] += LEVEL_CLEAR_BONUS
        self._build_level()

    def _build_level(self):
        """Baut Paddles, Baelle und Steine fuer das aktuelle Level auf."""
        self.particles = []
        self.paddles = [
            Paddle(SCREEN_WIDTH * 0.25 - PADDLE_WIDTH / 2, COLOR_P1, 1),
            Paddle(SCREEN_WIDTH * 0.75 - PADDLE_WIDTH / 2, COLOR_P2, 2),
        ]
        if self.game_mode == "SINGLEPLAYER":
            # Im Singleplayer steht das Paddle in der Mitte
            self.paddles[0].rect.centerx = SCREEN_WIDTH // 2

        # Ball-Tempo steigt leicht pro Level
        speed = BASE_BALL_SPEED + min(4, self.level - 1) * 0.5
        self.balls = []
        for paddle in self.paddles:
            ball = Ball(paddle.rect.centerx, paddle.rect.top - BALL_RADIUS, paddle.color, paddle.player_num)
            ball.base_speed = speed
            self.balls.append(ball)

        # Ausgeschiedene Spieler (oder P2 im Singleplayer) raus aus dem Feld
        for i, player in enumerate((1, 2)):
            if self.lives[player] <= 0:
                self.paddles[i].hide()
                self.balls[i].active = False

        # Steine generieren (zentriert)
        self.bricks = []
        total_width = GRID_COLS * BRICK_WIDTH + (GRID_COLS - 1) * BRICK_PADDING
        start_x = (SCREEN_WIDTH - total_width) // 2
        for row in range(GRID_ROWS):
            for col in range(GRID_COLS):
                x = start_x + col * (BRICK_WIDTH + BRICK_PADDING)
                y = BRICK_OFFSET_TOP + row * (BRICK_HEIGHT + BRICK_PADDING)
                color = BRICK_COLORS[row % len(BRICK_COLORS)]
                self.bricks.append(Brick(x, y, color))

    def _paddle_for(self, player_num):
        for paddle in self.paddles:
            if paddle.player_num == player_num and paddle.visible:
                return paddle
        return None

    # ------------------------------------------------------------------
    # Events & Update
    # ------------------------------------------------------------------
    def _handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            if event.type != pygame.KEYDOWN:
                continue

            if self.state == "MENU":
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key in (pygame.K_h, pygame.K_1, pygame.K_KP1):
                    self.game_mode = "SINGLEPLAYER"
                elif event.key in (pygame.K_n, pygame.K_2, pygame.K_KP2):
                    self.game_mode = "2PLAYER"
                elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    self.game_mode = "2PLAYER" if self.game_mode == "SINGLEPLAYER" else "SINGLEPLAYER"
                elif event.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER):
                    self._start_run()

            elif self.state == "PLAYING":
                if event.key == pygame.K_ESCAPE:
                    self.state = "MENU"

            elif self.state == "GAME_OVER":
                if event.key == pygame.K_SPACE:
                    self._start_run()
                elif event.key == pygame.K_ESCAPE:
                    self.state = "MENU"

    def _update_playing(self):
        keys = pygame.key.get_pressed()

        for paddle in self.paddles:
            if paddle.visible:
                paddle.move(keys)

        # Ball-Start-Tasten pruefen (P1: W, P2: O)
        launch_keys = {1: keys[pygame.K_w], 2: keys[pygame.K_o]}
        if self.game_mode == "SINGLEPLAYER":
            launch_keys[1] = launch_keys[1] or keys[pygame.K_SPACE]
        for ball in self.balls:
            if ball.active and not ball.launched and launch_keys.get(ball.player_num):
                ball.launch()

        for ball in self.balls:
            if ball.active:
                ball.update(self._paddle_for(ball.player_num))

        self._handle_collisions()

        # Partikel updaten
        for particle in self.particles[:]:
            particle.update()
            if particle.life <= 0:
                self.particles.remove(particle)

        if self.level_flash_frames > 0:
            self.level_flash_frames -= 1

        # Alle Steine weg -> naechstes Level (Scores/Leben bleiben!)
        if not self.bricks:
            self._next_level()

    def _lose_life(self, ball):
        """Ball ist unten rausgefallen: Leben abziehen und ggf. Spieler rausnehmen."""
        self.sound_manager.play('life_lost')
        player = ball.player_num
        self.lives[player] -= 1

        if self.lives[player] > 0:
            paddle = self._paddle_for(player)
            if paddle:
                ball.stick_to(paddle)
                return

        # Spieler ist raus: Ball und Paddle verschwinden
        ball.active = False
        paddle = self._paddle_for(player)
        if paddle:
            paddle.hide()
        self._check_game_over()

    def _check_game_over(self):
        if self.game_mode == "SINGLEPLAYER":
            game_over = self.lives[1] <= 0
        else:
            game_over = self.lives[1] <= 0 and self.lives[2] <= 0
        if game_over:
            self.sound_manager.play('game_over')
            self.state = "GAME_OVER"

    def _handle_collisions(self):
        for ball in self.balls:
            if not ball.active or not ball.launched:
                continue

            # --- Wand-Kollisionen ---
            if ball.x - ball.radius <= 0:
                ball.x = ball.radius
                ball.dx = abs(ball.dx)
                self.sound_manager.play('wall_hit')
            elif ball.x + ball.radius >= SCREEN_WIDTH:
                ball.x = SCREEN_WIDTH - ball.radius
                ball.dx = -abs(ball.dx)
                self.sound_manager.play('wall_hit')

            if ball.y - ball.radius <= 0:
                ball.y = ball.radius
                ball.dy = abs(ball.dy)
                self.sound_manager.play('wall_hit')

            # Ball faellt unten raus -> Leben verlieren
            if ball.y > SCREEN_HEIGHT + 50:
                self._lose_life(ball)
                continue

            # Rect NACH der Wand-Korrektur bestimmen
            ball_rect = ball.get_rect()

            # --- Paddle-Kollisionen ---
            for paddle in self.paddles:
                if paddle.visible and ball_rect.colliderect(paddle.rect) and ball.dy > 0:
                    self.sound_manager.play('paddle_hit')

                    # Ball uebernimmt Farbe/Besitz nur von Spielern, die noch Leben haben
                    if self.lives[paddle.player_num] > 0:
                        ball.color = paddle.color
                        ball.player_num = paddle.player_num

                    # Abprallwinkel basierend auf Trefferposition
                    hit_point = (ball.x - paddle.rect.centerx) / (PADDLE_WIDTH / 2)
                    hit_point = max(-1.0, min(1.0, hit_point))
                    bounce_angle = hit_point * (math.pi / 3)  # max. 60 Grad

                    speed = math.sqrt(ball.dx ** 2 + ball.dy ** 2)
                    speed = min(speed + 0.2, ball.base_speed * 1.5)

                    ball.dx = speed * math.sin(bounce_angle)
                    ball.dy = -speed * math.cos(bounce_angle)
                    ball.y = paddle.rect.top - ball.radius  # Steckenbleiben verhindern
                    ball_rect = ball.get_rect()

            # --- Stein-Kollisionen ---
            for brick in self.bricks[:]:
                if ball_rect.colliderect(brick.rect):
                    self.sound_manager.play('brick_hit')

                    # Simple AABB Kollisions-Aufloesung
                    overlap_left = ball_rect.right - brick.rect.left
                    overlap_right = brick.rect.right - ball_rect.left
                    overlap_top = ball_rect.bottom - brick.rect.top
                    overlap_bottom = brick.rect.bottom - ball_rect.top
                    min_overlap = min(overlap_left, overlap_right, overlap_top, overlap_bottom)

                    if min_overlap in (overlap_left, overlap_right):
                        ball.dx *= -1
                    else:
                        ball.dy *= -1

                    if brick.hit():
                        self.bricks.remove(brick)
                        self.scores[ball.player_num] += 100
                        for _ in range(15):
                            self.particles.append(Particle(brick.rect.centerx, brick.rect.centery,
                                                           brick.base_color))
                    else:
                        self.scores[ball.player_num] += 20  # Punkte fuer Teil-Treffer

                    break  # Nur ein Stein pro Frame (verhindert Durchschlagen)

    # ------------------------------------------------------------------
    # Zeichnen
    # ------------------------------------------------------------------
    def _draw_menu(self):
        tick = pygame.time.get_ticks() / 1000
        self.screen.blit(self.bg_surface, (0, 0))

        # Pulsierender Titel-Glow
        pulse = 0.5 + 0.5 * math.sin(tick * 2)
        glow_surf = pygame.Surface((520, 160), pygame.SRCALPHA)
        pygame.draw.ellipse(glow_surf, (*COLOR_P1, int(18 + 22 * pulse)), glow_surf.get_rect())
        self.screen.blit(glow_surf, (SCREEN_WIDTH // 2 - 260, 40))

        title = self.big_font.render("PSYKANOID", True, WHITE)
        shadow = self.big_font.render("PSYKANOID", True, darken(COLOR_P1, 120))
        self.screen.blit(shadow, (SCREEN_WIDTH // 2 - title.get_width() // 2 + 3, 83))
        self.screen.blit(title, (SCREEN_WIDTH // 2 - title.get_width() // 2, 80))

        subtitle = self.small_font.render("Ein modernes Breakout im Neon-Stil", True, (180, 180, 200))
        self.screen.blit(subtitle, (SCREEN_WIDTH // 2 - subtitle.get_width() // 2, 155))

        pygame.draw.line(self.screen, (60, 60, 95), (300, 195), (724, 195), 2)

        mode_label = self.small_font.render("Spielmodus (Pfeiltasten oder 1/2):", True, (200, 200, 220))
        self.screen.blit(mode_label, (SCREEN_WIDTH // 2 - mode_label.get_width() // 2, 218))

        # Modus-Karten
        cards = [
            ("SINGLEPLAYER", "1 Spieler - A/D + W", COLOR_P1, "SINGLEPLAYER"),
            ("2-PLAYER", "2 Spieler - A/D + W  und  Pfeile + O", COLOR_P2, "2PLAYER"),
        ]
        card_w, card_h = 380, 96
        for i, (name, desc, color, mode) in enumerate(cards):
            x = SCREEN_WIDTH // 2 - card_w - 20 + i * (card_w + 40)
            rect = pygame.Rect(x, 260, card_w, card_h)
            selected = self.game_mode == mode
            fill = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
            fill.fill((*color, 40) if selected else (30, 32, 50, 120))
            self.screen.blit(fill, rect.topleft)
            pygame.draw.rect(self.screen, color if selected else (80, 85, 110), rect,
                             3 if selected else 1, border_radius=10)
            name_surf = self.font.render(name, True, color if selected else (150, 150, 170))
            desc_surf = self.small_font.render(desc, True, (200, 205, 225) if selected else (120, 120, 140))
            self.screen.blit(name_surf, (rect.centerx - name_surf.get_width() // 2, rect.y + 14))
            self.screen.blit(desc_surf, (rect.centerx - desc_surf.get_width() // 2, rect.y + 58))

        # START-Hinweis (pulsierend)
        start_color = (0, int(200 + 55 * pulse), 100)
        start_text = self.big_font.render("START", True, start_color)
        start_key = self.small_font.render("[ LEERTASTE / ENTER ]", True, start_color)
        self.screen.blit(start_text, (SCREEN_WIDTH // 2 - start_text.get_width() // 2, 430))
        self.screen.blit(start_key, (SCREEN_WIDTH // 2 - start_key.get_width() // 2, 490))

        info_text = self.small_font.render("ESC = Beenden", True, (120, 120, 140))
        self.screen.blit(info_text, (SCREEN_WIDTH // 2 - info_text.get_width() // 2, 560))

    def _draw_lives(self, x, y, player, color, align_right=False):
        """Zeichnet die Leben als gezeichnete Herzen (kein Emoji-Font noetig)."""
        heart_size = 12
        gap = heart_size * 2 + 6
        for i in range(MAX_LIVES):
            hx = x - i * gap if align_right else x + i * gap
            filled = i < self.lives[player]
            heart_color = color if filled else (70, 72, 95)
            draw_heart(self.screen, hx, y, heart_size, heart_color, filled=filled)

    def _draw_ui(self):
        # UI-Hintergrund (transparenter Balken)
        ui_bg = pygame.Surface((SCREEN_WIDTH, 58), pygame.SRCALPHA)
        ui_bg.fill((0, 0, 0, 90))
        pygame.draw.line(ui_bg, (70, 75, 110, 160), (0, 57), (SCREEN_WIDTH, 57), 1)
        self.screen.blit(ui_bg, (0, 0))

        # Spieler 1 (links)
        score1 = self.font.render(f"P1  {self.scores[1]}", True, COLOR_P1)
        self.screen.blit(score1, (24, 10))
        self._draw_lives(score1.get_width() + 60, 28, 1, COLOR_P1)

        # Spieler 2 (rechts, nur im 2-Player-Modus)
        if self.game_mode == "2PLAYER":
            score2 = self.font.render(f"{self.scores[2]}  P2", True, COLOR_P2)
            self.screen.blit(score2, (SCREEN_WIDTH - score2.get_width() - 24, 10))
            self._draw_lives(SCREEN_WIDTH - score2.get_width() - 60, 28, 2, COLOR_P2, align_right=True)

        # Level & Restanzeige (Mitte)
        level_surf = self.small_font.render(f"Level {self.level}", True, (220, 220, 240))
        bricks_surf = self.small_font.render(f"Steine: {len(self.bricks)}", True, (150, 155, 185))
        self.screen.blit(level_surf, (SCREEN_WIDTH // 2 - level_surf.get_width() // 2, 8))
        self.screen.blit(bricks_surf, (SCREEN_WIDTH // 2 - bricks_surf.get_width() // 2, 32))

        # Steuerungshinweise unten
        if self.game_mode == "SINGLEPLAYER":
            ctrl = self.small_font.render("A / D bewegen  -  W oder LEER startet den Ball  -  ESC Menue",
                                          True, (130, 135, 160))
            self.screen.blit(ctrl, (SCREEN_WIDTH // 2 - ctrl.get_width() // 2, SCREEN_HEIGHT - 32))
        else:
            ctrl1 = self.small_font.render("P1: A / D  +  W", True, COLOR_P1)
            ctrl2 = self.small_font.render("P2: Pfeile  +  O", True, COLOR_P2)
            self.screen.blit(ctrl1, (24, SCREEN_HEIGHT - 32))
            self.screen.blit(ctrl2, (SCREEN_WIDTH - ctrl2.get_width() - 24, SCREEN_HEIGHT - 32))

    def _draw_scene(self):
        self.screen.blit(self.bg_surface, (0, 0))

        # Dezente Mittellinie nur im 2-Player-Modus
        if self.game_mode == "2PLAYER":
            line = pygame.Surface((2, 10), pygame.SRCALPHA)
            line.fill((90, 95, 130, 90))
            for y in range(64, SCREEN_HEIGHT, 40):
                self.screen.blit(line, (SCREEN_WIDTH // 2 - 1, y))

        for particle in self.particles:
            particle.draw(self.screen)

        for brick in self.bricks:
            brick.draw(self.screen)
        for paddle in self.paddles:
            if paddle.visible:
                paddle.draw(self.screen)
        for ball in self.balls:
            if not ball.active:
                continue
            ball.draw(self.screen)
            if not ball.launched:
                key_name = "W" if ball.player_num == 1 else "O"
                launch_text = self.small_font.render(f"Druecke {key_name}", True, WHITE)
                text_rect = launch_text.get_rect(center=(int(ball.x), int(ball.y - 30)))
                self.screen.blit(launch_text, text_rect)

        self._draw_ui()

        # Level-Start-Einblendung
        if self.level_flash_frames > 0:
            alpha = min(255, int(255 * self.level_flash_frames / 60))
            flash = self.big_font.render(f"LEVEL {self.level}", True, WHITE)
            flash.set_alpha(alpha)
            self.screen.blit(flash, (SCREEN_WIDTH // 2 - flash.get_width() // 2, SCREEN_HEIGHT // 2 - 60))

    def _draw_game_over(self):
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 160))
        self.screen.blit(overlay, (0, 0))

        if self.game_mode == "SINGLEPLAYER":
            title = "GAME OVER"
            title_color = COLOR_P1
        else:
            if self.scores[1] > self.scores[2]:
                title, title_color = "SPIELER 1 GEWINNT!", COLOR_P1
            elif self.scores[2] > self.scores[1]:
                title, title_color = "SPIELER 2 GEWINNT!", COLOR_P2
            else:
                title, title_color = "UNENTSCHIEDEN", WHITE

        win_text = self.big_font.render(title, True, title_color)
        level_text = self.small_font.render(f"Level {self.level} erreicht", True, (200, 200, 200))
        self.screen.blit(win_text, (SCREEN_WIDTH // 2 - win_text.get_width() // 2, SCREEN_HEIGHT // 2 - 140))
        self.screen.blit(level_text, (SCREEN_WIDTH // 2 - level_text.get_width() // 2, SCREEN_HEIGHT // 2 - 78))

        if self.game_mode == "SINGLEPLAYER":
            score_text = self.font.render(f"{self.scores[1]} Punkte", True, COLOR_P1)
            self.screen.blit(score_text, (SCREEN_WIDTH // 2 - score_text.get_width() // 2, SCREEN_HEIGHT // 2 - 34))
        else:
            score1 = self.small_font.render(f"P1: {self.scores[1]} Punkte", True, COLOR_P1)
            score2 = self.small_font.render(f"P2: {self.scores[2]} Punkte", True, COLOR_P2)
            self.screen.blit(score1, (SCREEN_WIDTH // 2 - 160, SCREEN_HEIGHT // 2 - 30))
            self.screen.blit(score2, (SCREEN_WIDTH // 2 + 30, SCREEN_HEIGHT // 2 - 30))

        restart_text = self.small_font.render("LEERTASTE = Neues Spiel", True, WHITE)
        menu_text = self.small_font.render("ESC = Hauptmenue", True, (200, 200, 200))
        self.screen.blit(restart_text, (SCREEN_WIDTH // 2 - restart_text.get_width() // 2, SCREEN_HEIGHT // 2 + 40))
        self.screen.blit(menu_text, (SCREEN_WIDTH // 2 - menu_text.get_width() // 2, SCREEN_HEIGHT // 2 + 76))

    def _draw(self):
        if self.state == "MENU":
            self._draw_menu()
        else:
            self._draw_scene()
            if self.state == "GAME_OVER":
                self._draw_game_over()
        pygame.display.flip()

    # ------------------------------------------------------------------
    # Hauptschleife
    # ------------------------------------------------------------------
    def run(self):
        while self.running:
            self._handle_events()
            if self.state == "PLAYING":
                self._update_playing()
            elif self.state == "GAME_OVER":
                # Partikel im Hintergrund weiterlaufen lassen
                for particle in self.particles[:]:
                    particle.update()
                    if particle.life <= 0:
                        self.particles.remove(particle)
            self._draw()
            self.clock.tick(FPS)

        pygame.quit()
        sys.exit()


if __name__ == "__main__":
    game = Game()
    game.run()
