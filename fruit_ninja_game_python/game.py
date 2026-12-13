"""
# how to run:
## mouse input mode:
$python game.py

## wifi connection input mode:
$python game.py --wifi

## mock wifi connection
$python mock_stm32_wifi.py
"""
import argparse
import random
from collections import deque
import pygame

# Our codes
import utils
from config import (
    WIDTH, HEIGHT, FPS, MAX_DIFFICULTY,
    GRAVITY, MAX_GRAVITY, COMBO_WINDOW,
    HAPTIC_FRUIT, HAPTIC_COMBO, HAPTIC_BOMB,
)
from controller import MouseInputProvider, WiFiTCPInputProvider
from entities import Target, EffectManager


# ==================== Resource loading ====================

def load_visuals():
    # Fonts
    score_font = pygame.font.Font("resource/fonts/RussoOne.ttf", 32)
    small_font = pygame.font.Font("resource/fonts/RussoOne.ttf", 18)
    combo_font = pygame.font.Font("resource/fonts/PermanentMarker.ttf", 64)

    fonts = (score_font, small_font, combo_font)

    # Background
    background_paths = [
        "resource/background/woodboard.jpg",
        "resource/background/stoneboard.png",
        "resource/background/space.jpg",
        "resource/background/panda.jpg",]
    background = pygame.image.load(random.choice(background_paths)).convert()
    background = pygame.transform.smoothscale(background, (WIDTH, HEIGHT))

    return background, fonts


def load_sounds():
    pygame.mixer.init()

    slice_sound = pygame.mixer.Sound("resource/sounds/slice1.mp3")
    bomb_sound = pygame.mixer.Sound("resource/sounds/bomb1.mp3")
    bomb_sound.set_volume(0.7)

    # Background music
    pygame.mixer.music.load("resource/music/funk.mp3")
    pygame.mixer.music.set_volume(0.3)
    pygame.mixer.music.play(-1)

    return slice_sound, bomb_sound


# ==================== Game logic ====================
def spawn_targets(targets, spawn_timer, dt, score):
    spawn_timer -= dt

    if spawn_timer > 0:
        return spawn_timer

    # Difficulty calculation
    difficulty = utils.calculate_difficulty(score) # from 0~50
    ratio = difficulty / 50.0

    bomb_probability = 0.10 + difficulty / (4*MAX_DIFFICULTY)

    spawn_min = utils.lerp(1.1, 0.45, ratio)
    spawn_max = utils.lerp(1.8, 0.80, ratio)
    now_gravity = utils.lerp(GRAVITY, MAX_GRAVITY, ratio)

    # Spawn new targets
    for _ in range(random.randint(1, 3)):
        targets.append(Target(
            is_bomb=random.random() < bomb_probability,
            gravity=now_gravity,
        ))

    return random.uniform(spawn_min, spawn_max)


def update_targets(targets, dt, prev_pt, curr_pt, controller, effects, sounds):

    slice_sound, bomb_sound = sounds
    sliced = 0
    bomb_hit = False
    lives_lost = 0

    for t in targets[:]:

        # Update physical motion
        t.update(dt)

        # Collision detection
        if not t.sliced and utils.segment_hits_circle(
            prev_pt, curr_pt, t.x, t.y, t.radius
        ):
            t.sliced = True

            if t.is_bomb:
                lives_lost += 1
                bomb_hit = True

                controller.trigger_haptic(HAPTIC_BOMB)
                bomb_sound.play()

            else:
                sliced += 1
                slice_sound.play()

                effects.spawn_slice(t, prev_pt, curr_pt)

            targets.remove(t)
            continue

        # Remove missed targets
        if t.y > HEIGHT + t.radius + 60 and t.vy > 0:
            if not t.is_bomb:
                lives_lost += 1
            targets.remove(t)

    return sliced, bomb_hit, lives_lost


def update_combo(score, combo_count, combo_timer,
                 sliced, bomb_hit, dt, controller):

    # Combo countdown
    combo_timer = max(0.0, combo_timer - dt)
    if combo_timer == 0:
        combo_count = 0

    # Bomb interrupts combo
    if bomb_hit:
        combo_count = 0
        combo_timer = 0.0

        score += sliced

    # Fruit sliced
    elif sliced > 0:
        combo_count += sliced
        combo_timer = COMBO_WINDOW

        if combo_count >= 2:
            multiplier = min(5, combo_count // 2)
            score += sliced * multiplier
            controller.trigger_haptic(HAPTIC_COMBO)

        else:
            score += sliced
            controller.trigger_haptic(HAPTIC_FRUIT)

    return score, combo_count, combo_timer


# ==================== Rendering ====================

def draw_sword(screen, trail, curr_pt):
    pts = list(trail)
    for i in range(1, len(pts)):
        pygame.draw.line(
            screen,
            (180, 240, 255),
            pts[i - 1],
            pts[i],
            max(2, i),
        )

    # Sword cursor
    pygame.draw.circle(
        screen, (255, 255, 255),
        curr_pt, 6, 2
    )


def render_game(screen, background, targets, effects,
                trail, curr_pt, fonts, score, lives,
                combo_count, combo_timer, status_text):

    score_font, small_font, combo_font = fonts

    # Layer 1: Background
    screen.blit(background, (0, 0))

    # Layer 2: Background stains
    effects.draw_stains(screen)

    # Layer 3: Unsliced targets
    for t in targets:
        t.draw(screen)

    # Layer 4: Sliced fruits
    effects.draw_foreground(screen)

    # Layer 5: Sword trail and cursor
    draw_sword(screen, trail, curr_pt)

    # Layer 6: HUD
    hud = score_font.render(
        f"Score: {score}   Lives: {max(0, lives)}", True,
        (240, 240, 240),)

    status = small_font.render(
        status_text,
        True,
        (160, 220, 160)
    )

    screen.blit(hud, (20, 20))
    screen.blit(status, (20, 56))

    # Layer 7: Combo
    if combo_count >= 2:
        combo_text = combo_font.render(
            f"COMBO x{combo_count}",
            True,
            (255, 215, 0),
        )
        alpha = int(255 * min(1, 2 * combo_timer / COMBO_WINDOW))
        combo_text.set_alpha(alpha)

        rect = combo_text.get_rect(center=(WIDTH // 2, 100))
        screen.blit(combo_text, rect)
    pygame.display.flip()


# ==================== Main ====================

def main():

    # Command line arguments
    parser = argparse.ArgumentParser(description="STM32 Fruit Ninja Game Engine")
    parser.add_argument("--wifi", action="store_true", help="Receive STM32 TCP stream")

    parser.add_argument("--port", type=int, default=8002,
        help="TCP listen port (default: 8002)")

    args = parser.parse_args()

    # Initialize Pygame
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.SCALED)

    pygame.display.set_caption("STM32 Fruit Ninja")
    clock = pygame.time.Clock()

    # Load resources
    background, fonts = load_visuals()
    sounds = load_sounds()

    # Initialize game objects
    controller = (
        WiFiTCPInputProvider(args.port)
        if args.wifi else MouseInputProvider()
    )

    targets: list[Target] = []
    trail = deque(maxlen=12)
    effects = EffectManager()

    # Initialize game state
    score = 0
    lives = 50

    spawn_timer = 0.0
    combo_count = 0
    combo_timer = 0.0

    try:
        while True:

            # 1. Time and events
            dt = clock.tick(FPS) / 1000.0

            if any(
                event.type == pygame.QUIT
                for event in pygame.event.get()
            ):
                break

            # 2. Update existing effects
            effects.update(dt)

            # 3. Read sword position
            sword = controller.poll()

            curr_pt = (int(sword.x * WIDTH), int(sword.y * HEIGHT))

            prev_pt = trail[-1] if trail else curr_pt
            trail.append(curr_pt)

            # 4. Spawn new targets
            spawn_timer = spawn_targets(
                targets, spawn_timer, dt, score
            )

            # 5. Physics and collision detection
            sliced, bomb_hit, lives_lost = update_targets(
                targets, dt, prev_pt, curr_pt,
                controller, effects, sounds,
            )
            lives -= lives_lost

            # 6. Update score and combo
            score, combo_count, combo_timer = update_combo(
                score, combo_count, combo_timer,
                sliced, bomb_hit, dt, controller,
            )

            # 7. Rendering
            render_game(
                screen, background, targets, effects,
                trail, curr_pt, fonts, score, lives,
                combo_count, combo_timer,
                controller.status_text,
            )

            # 8. Game over
            if lives <= 0:
                print(f"Game Over! Final Score: {score}")
                break

    finally:
        controller.close()
        pygame.quit()


if __name__ == "__main__":
    main()
