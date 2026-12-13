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
import math
import random
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass
import pygame


# Our codes
import utils
from controller import (MouseInputProvider, WiFiTCPInputProvider)
from entities import Target, EffectManager
from config import (
    WIDTH, HEIGHT, FPS, GRAVITY, MAX_GRAVITY,
    COMBO_WINDOW, HAPTIC_FRUIT, HAPTIC_COMBO, HAPTIC_BOMB
)




def main():
    parser = argparse.ArgumentParser(description="STM32 Fruit Ninja Game Engine")
    parser.add_argument("--wifi", action="store_true", help="Receive STM32 TCP stream")
    parser.add_argument("--port", type=int, default=8002, help="TCP listen port (default: 8002)")
    args = parser.parse_args()

    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.SCALED)
    pygame.display.set_caption("STM32 Fruit Ninja")
    clock = pygame.time.Clock()

    score_font = pygame.font.Font("resource/fonts/RussoOne.ttf", 32)
    small_font = pygame.font.Font("resource/fonts/RussoOne.ttf", 18)
    combo_font = pygame.font.Font("resource/fonts/PermanentMarker.ttf", 64)

    # background setting
    background_paths = ["resource/background/woodboard.jpg",
    "resource/background/stoneboard.png",
    "resource/background/space.jpg",
    "resource/background/panda.jpg"]
    background = pygame.image.load(random.choice(background_paths)).convert()
    background = pygame.transform.smoothscale(background, (WIDTH, HEIGHT))


    # sound setting
    pygame.mixer.init()
    slice_sound = pygame.mixer.Sound("resource/sounds/slice1.mp3")
    #combo_sound = pygame.mixer.Sound("resource/sounds/combo.wav")
    bomb_sound = pygame.mixer.Sound("resource/sounds/bomb1.mp3")
    bomb_sound.set_volume(0.7)
    pygame.mixer.music.load("resource/music/funk.mp3")

    pygame.mixer.music.set_volume(0.25)
    pygame.mixer.music.play(-1)

    controller = WiFiTCPInputProvider(args.port) if args.wifi else MouseInputProvider()
    targets: list[Target] = []
    trail = deque(maxlen=12)
    effects = EffectManager()

    score = 0
    lives = 50
    spawn_timer = 0.0
    running = True
    combo_count = 0
    combo_timer = 0.0

    try:
        while running:
            dt = clock.tick(FPS) / 1000.0
            effects.update(dt)

            combo_timer = max(0.0, combo_timer - dt)

            # difficulty setting
            difficulty = utils.calculate_difficulty(score)
            bomb_probability = 0.10 + difficulty / 200.0
            spawn_min = utils.lerp(1.1, 0.45, difficulty//50)
            spawn_max = utils.lerp(1.8, 0.80, difficulty//50)
            now_gravity = utils.lerp(GRAVITY, MAX_GRAVITY, difficulty//50)


            if combo_timer == 0:
                combo_count = 0

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False

            sword = controller.poll()
            sx, sy = int(sword.x * WIDTH), int(sword.y * HEIGHT)
            prev_pt = trail[-1] if trail else (sx, sy)
            trail.append((sx, sy))

            spawn_timer -= dt
            if spawn_timer <= 0:
                for _ in range(random.randint(1, 3)):
                    targets.append(Target(is_bomb=random.random() < bomb_probability,
                                            gravity = now_gravity))
                spawn_timer = random.uniform(spawn_min, spawn_max)

            sliced_this_frame = 0
            bomb_hit_this_frame = False

            # --- Target update & Collision detection ---
            for t in targets[:]:
                t.update(dt)
                if not t.sliced:
                    if utils.segment_hits_circle(
                        prev_pt, (sx, sy),
                        t.x, t.y, t.radius
                    ):
                        t.sliced = True

                        if t.is_bomb:
                            lives -= 1
                            controller.trigger_haptic(HAPTIC_BOMB)
                            bomb_sound.play()

                            bomb_hit_this_frame = True

                        else:
                            sliced_this_frame += 1
                            slice_sound.play()
                            effects.spawn_slice(t, prev_pt, (sx, sy))

                        targets.remove(t)
                        continue

                # Remove missed targets
                if t.y > HEIGHT + t.radius + 60 and t.vy > 0:
                    if not t.is_bomb:
                        lives -= 1

                    targets.remove(t)


            # --- Combo & Score ---
            if bomb_hit_this_frame:
                combo_count = 0
                combo_timer = 0.0

                # Fruits still count, but no combo bonus
                score += sliced_this_frame

            elif sliced_this_frame > 0:
                combo_count += sliced_this_frame
                combo_timer = COMBO_WINDOW

                if combo_count >= 2:
                    score += int(
                        sliced_this_frame * min(5, combo_count // 2)
                    )
                    controller.trigger_haptic(HAPTIC_COMBO)

                else:
                    score += sliced_this_frame
                    controller.trigger_haptic(HAPTIC_FRUIT)

            # Rendering Layer 1: Background
            screen.blit(background, (0, 0))

            # 2: Background stains
            effects.draw_stains(screen)

            # 3: Unsliced targets
            for t in targets:
                t.draw(screen)

            # 4: Sliced fruits
            effects.draw_foreground(screen)

            # 5: Sword trail
            if len(trail) >= 2:
                pts = list(trail)
                for i in range(1, len(pts)):
                    # color = (180, 240, 255) if sword.is_slashing else (100, 110, 120)
                    color = (180, 240, 255) 
                    pygame.draw.line(screen, color, pts[i - 1], pts[i], max(2, i))

            pygame.draw.circle(screen, (255, 255, 255), (sx, sy), 6, 2)

            # 6: fonts
            hud = score_font.render(f"Score: {score}   Lives: {max(0, lives)}", True, (240, 240, 240))
            status = small_font.render(controller.status_text, True, (160, 220, 160))
            screen.blit(hud, (20, 20))
            screen.blit(status, (20, 56))

            if combo_count >= 2:
                combo_text = combo_font.render(
                    f"COMBO x{combo_count}",
                    True,
                    (255, 215, 0)
                )
                alpha = int(255 * min(1, 2*combo_timer / COMBO_WINDOW))
                combo_text.set_alpha(alpha)

                rect = combo_text.get_rect(center=(WIDTH // 2, 100))

                screen.blit(combo_text, rect)


            
            pygame.display.flip()

            if lives <= 0:
                print(f"Game Over! Final Score: {score}")
                running = False
    finally:
        controller.close()
        pygame.quit()


if __name__ == "__main__":
    main()