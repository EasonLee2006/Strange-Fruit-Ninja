import math
import socket
import threading
import time
import pygame

from collections import deque
from dataclasses import dataclass

from config import (
    WIDTH, HEIGHT,
    SWEEP_RANGE_X, SWEEP_RANGE_Y,
    INVERT_X, INVERT_Y
)


@dataclass
class SwordState:
    x: float = 0.5
    y: float = 0.5
    is_slashing: bool = False


class MouseInputProvider:
    def __init__(self):
        self.state = SwordState()
        self.prev_pos = (WIDTH // 2, HEIGHT // 2)
        self.status_text = "Input: Mouse"

    def poll(self) -> SwordState:
        mx, my = pygame.mouse.get_pos()
        dist = math.hypot(mx - self.prev_pos[0], my - self.prev_pos[1])
        self.prev_pos = (mx, my)
        self.state.x = mx / WIDTH
        self.state.y = my / HEIGHT
        self.state.is_slashing = pygame.mouse.get_pressed()[0] or dist > 12
        return self.state

    def trigger_haptic(self, event_id: int):
        print(f"[MOCK HAPTIC] ID={event_id}")

    def close(self):
        pass


class WiFiTCPInputProvider:
    """TCP server matching STM32 main.c + receiver.py on port 8002."""
    def __init__(self, port: int = 8002):
        self.port = port
        self.lock = threading.Lock()
        self.state = SwordState()
        self.prev_xy = (0.5, 0.5)
        self.last_swing_label = ""
        self.rx_timestamps = deque(maxlen=100)
        self.client_addr = None
        self.conn = None
        self.running = True
        self.status_text = f"TCP :{port} (Waiting for STM32...)"

        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("0.0.0.0", port))
        self.server.listen(1)
        self.server.settimeout(0.5)

        self.thread = threading.Thread(target=self._serve_loop, daemon=True)
        self.thread.start()

    def _serve_loop(self):
        while self.running:
            try:
                conn, addr = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with self.lock:
                self.conn = conn
                self.client_addr = addr[0]

            conn.settimeout(1.0)
            buffer = b""
            try:
                while self.running:
                    try:
                        data = conn.recv(1024)
                    except socket.timeout:
                        continue
                    if not data:
                        break
                    buffer += data
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        self._parse_line(line.decode("ascii", errors="replace").strip())
            except OSError:
                pass
            finally:
                with self.lock:
                    self.conn = None
                    self.client_addr = None
                try:
                    conn.close()
                except OSError:
                    pass

    def _parse_line(self, message: str):
        fields = message.split(",")
        now = time.monotonic()

        if fields[0] == "# ATT" and len(fields) in (6, 7):
            try:
                qx, qy, qz, qw = map(float, fields[2:6])
                explicit_slash = (fields[6] == "1") if len(fields) == 7 else None
            except ValueError:
                return

            # Exact blade (+X) projection from main.c UpdateSwing()
            left = 2.0 * (qx * qy + qw * qz)
            up = 2.0 * (qx * qz - qw * qy)

            sx = 0.5 + (left / SWEEP_RANGE_X if INVERT_X else -left / SWEEP_RANGE_X) * 0.5
            sy = 0.5 + (up / SWEEP_RANGE_Y if INVERT_Y else -up / SWEEP_RANGE_Y) * 0.5
            sx = max(0.0, min(1.0, sx))
            sy = max(0.0, min(1.0, sy))

            with self.lock:
                # Fallback velocity slash detection if main.c hasn't added the 7th field yet
                dist = math.hypot(sx - self.prev_xy[0], sy - self.prev_xy[1])
                self.prev_xy = (sx, sy)
                self.state.x = sx
                self.state.y = sy
                self.state.is_slashing = explicit_slash if explicit_slash is not None else (dist > 0.018)
                self.rx_timestamps.append(now)

        elif fields[0] == "# SWING" and len(fields) == 3:
            with self.lock:
                self.last_swing_label = fields[2]

    def poll(self) -> SwordState:
        now = time.monotonic()
        with self.lock:
            state_copy = SwordState(self.state.x, self.state.y, self.state.is_slashing)
            if self.client_addr:
                hz = sum(1 for t in self.rx_timestamps if now - t <= 1.0)
                swing_info = f" | Last: {self.last_swing_label}" if self.last_swing_label else ""
                self.status_text = f"STM32: {self.client_addr} ({hz} Hz){swing_info}"
            else:
                self.status_text = f"TCP :{self.port} (Waiting for STM32...)"
        return state_copy

    def trigger_haptic(self, event_id: int):
        payload = str(event_id).encode("ascii")  # b"1", b"2", or b"3"
        with self.lock:
            conn = self.conn
        if conn:
            try:
                conn.sendall(payload)
            except OSError:
                pass

    def close(self):
        self.running = False
        with self.lock:
            if self.conn:
                try:
                    self.conn.close()
                except OSError:
                    pass
        try:
            self.server.close()
        except OSError:
            pass


