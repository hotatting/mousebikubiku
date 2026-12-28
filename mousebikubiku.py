from datetime import datetime
import os
import random
import time
import ctypes
import psutil
import pyautogui

pyautogui.FAILSAFE = True  # 左上に急行させると強制停止
INTERVAL_MINUTES = 0.2     # 動作する間隔（分）
BURST_DURATION_SEC = 2.0   # 1回の動作で動かす時間（秒）
ENABLE_CLICKS = True       # True: クリックあり / False: 移動のみ
CLICK_PROBABILITY = 0.5    # ENABLE_CLICKS=True のとき、各ステップでクリックする確率
MANUAL_TOLERANCE_PX = 8    # 手動操作とみなすズレのしきい値
STOP_ON_MANUAL_MOVE = False # True: スクリプト終了 / False: その回の動作だけ中断
STOP_FILE = "stop.txt"
TARGET_PROCESSES = {"horizon-client.exe"}

user32 = ctypes.windll.user32

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def log(msg):
    print(f"[{now_str()}] {msg}", flush=True)

def get_foreground_proc():
    fg = user32.GetForegroundWindow()
    fg_pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid))
    try:
        return psutil.Process(fg_pid.value).name().lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return ""

def get_horizon_hwnd_and_rect():
    best = None
    best_area = 0

    def enum_cb(hwnd, _):
        nonlocal best, best_area
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True

        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            proc_name = psutil.Process(pid.value).name().lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return True

        if proc_name not in TARGET_PROCESSES:
            return True

        rect = RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w > 300 and h > 200 and (w * h) > best_area:
                best = (hwnd, rect)
                best_area = w * h
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    return best

def user_moved_mouse(expected_pos):
    if expected_pos is None:
        return False
    cur = pyautogui.position()
    dist = ((cur.x - expected_pos[0]) ** 2 + (cur.y - expected_pos[1]) ** 2) ** 0.5
    return dist > MANUAL_TOLERANCE_PX

def sleep_with_stop(seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if os.path.exists(STOP_FILE):
            raise SystemExit(0)
        time.sleep(min(0.2, deadline - time.time()))

log(f"start (ENABLE_CLICKS={ENABLE_CLICKS})")

while not os.path.exists(STOP_FILE):
    sleep_sec = INTERVAL_MINUTES * 60 * random.uniform(0.9, 1.1)
    log(f"[WAIT] next burst in {sleep_sec:.1f}s")
    sleep_with_stop(sleep_sec)

    found = get_horizon_hwnd_and_rect()
    if not found:
        log("[SKIP] Horizon window not found")
        continue

    hwnd, rect = found
    pad_x, pad_top, pad_bottom = 80, 90, 80
    if (rect.right - rect.left) <= pad_x * 2 or (rect.bottom - rect.top) <= (pad_top + pad_bottom):
        log("[SKIP] Horizon window too small")
        continue

    # 2秒間だけ連続で動かす（バースト）
    burst_end = time.time() + BURST_DURATION_SEC * random.uniform(0.85, 1.15)
    expected_pos = None
    step = 0

    while time.time() < burst_end:
        if os.path.exists(STOP_FILE):
            log("[STOP] stop.txt detected")
            raise SystemExit(0)

        if user_moved_mouse(expected_pos):
            log("[STOP] manual mouse movement detected")
            if STOP_ON_MANUAL_MOVE:
                raise SystemExit(0)
            break

        step += 1
        x = random.randint(rect.left + pad_x, rect.right - pad_x)
        y = random.randint(rect.top + pad_top, rect.bottom - pad_bottom)
        dur = round(random.uniform(0.15, 0.35), 2)
        pyautogui.moveTo(x, y, duration=dur)
        expected_pos = (x, y)
        log(f"[BURST #{step}] move to ({x}, {y}) dur={dur}s")

        # クリック有効 かつ 最前面がHorizonの時だけクリック
        if ENABLE_CLICKS and get_foreground_proc() in TARGET_PROCESSES and random.random() < CLICK_PROBABILITY:
            pyautogui.click(x, y)
            expected_pos = (x, y)
            log(f"[BURST #{step}] click at ({x}, {y})")

        time.sleep(random.uniform(0.08, 0.2))
