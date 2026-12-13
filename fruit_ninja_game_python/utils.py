import config
import math

def segment_hits_circle(p1, p2, cx, cy, r) -> bool:
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0:
        return (cx - p1[0]) ** 2 + (cy - p1[1]) ** 2 <= r * r
    t = max(0.0, min(1.0, ((cx - p1[0]) * dx + (cy - p1[1]) * dy) / seg_len_sq))
    closest_x = p1[0] + t * dx
    closest_y = p1[1] + t * dy
    return (cx - closest_x) ** 2 + (cy - closest_y) ** 2 <= r * r


def lerp(start, end, ratio):
    return start + (end - start) * ratio

def calculate_difficulty(score: float) -> float:
    return config.MAX_DIFFICULTY * score / (score + config.HALF_DIFFICULTY_SCORE)
