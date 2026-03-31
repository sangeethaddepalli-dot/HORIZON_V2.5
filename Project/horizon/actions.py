"""
Horizon Actions Module — Hands: mouse, keyboard, typing, scrolling.
"""

import time
import random
from horizon.logger import log, log_action, log_error
from horizon.safety import safety_check

try:
    import pyautogui
    pyautogui.FAILSAFE = True      # Move mouse to top-left corner to abort
    pyautogui.PAUSE = 0.05         # Small pause between actions
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False
    log("warning", "pyautogui not installed — mouse/keyboard actions unavailable")


def _require_pyautogui():
    if not _PYAUTOGUI:
        raise RuntimeError("pyautogui is not installed. Run: pip install pyautogui")


# ── Mouse ──────────────────────────────────────────────────────────────────

def move_to(x: int, y: int, duration: float = 0.3):
    """Move mouse to (x, y) with smooth motion."""
    _require_pyautogui()
    try:
        pyautogui.moveTo(x, y, duration=duration, tween=pyautogui.easeOutQuad)
        log_action("move_to", f"({x}, {y})")
    except Exception as e:
        log_error("move_to", e)
        raise


def click(x: int, y: int, button: str = "left", clicks: int = 1):
    """Click at (x, y). button: 'left', 'right', 'middle'."""
    _require_pyautogui()
    try:
        pyautogui.click(x, y, button=button, clicks=clicks, interval=0.1)
        log_action("click", f"({x}, {y}) btn={button} x{clicks}")
    except Exception as e:
        log_error("click", e)
        raise


def double_click(x: int, y: int):
    """Double-click at (x, y)."""
    click(x, y, clicks=2)


def right_click(x: int, y: int):
    """Right-click at (x, y)."""
    click(x, y, button="right")


def scroll(x: int, y: int, amount: int):
    """Scroll at (x, y). Positive = up, negative = down."""
    _require_pyautogui()
    try:
        pyautogui.scroll(amount, x=x, y=y)
        log_action("scroll", f"({x}, {y}) amount={amount}")
    except Exception as e:
        log_error("scroll", e)
        raise


def drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.5):
    """Click and drag from (x1, y1) to (x2, y2)."""
    _require_pyautogui()
    try:
        pyautogui.drag(x2 - x1, y2 - y1, duration=duration, tween=pyautogui.easeOutQuad)
        log_action("drag", f"({x1},{y1}) → ({x2},{y2})")
    except Exception as e:
        log_error("drag", e)
        raise


# ── Keyboard ───────────────────────────────────────────────────────────────

def type_text(text: str, delay: float = None, human_like: bool = True):
    """
    Type text character by character.
    human_like=True adds slight random timing variation.
    """
    _require_pyautogui()
    try:
        if human_like:
            for char in text:
                pyautogui.typewrite(char, interval=0)
                time.sleep(delay or random.uniform(0.04, 0.09))
        else:
            pyautogui.typewrite(text, interval=delay or 0.05)
        log_action("type_text", f"'{text[:40]}{'...' if len(text) > 40 else ''}'")
    except Exception as e:
        log_error("type_text", e)
        raise


def press_key(key: str):
    """
    Press a key or key combo. Supports combos like 'ctrl+c', 'alt+f4'.
    Examples: 'enter', 'escape', 'ctrl+a', 'win+d'
    """
    _require_pyautogui()
    try:
        if "+" in key:
            parts = key.split("+")
            pyautogui.hotkey(*parts)
        else:
            pyautogui.press(key)
        log_action("press_key", key)
    except Exception as e:
        log_error("press_key", e)
        raise


def hotkey(*keys):
    """Press multiple keys together (e.g. hotkey('ctrl', 'shift', 'esc'))."""
    _require_pyautogui()
    try:
        pyautogui.hotkey(*keys)
        log_action("hotkey", "+".join(keys))
    except Exception as e:
        log_error("hotkey", e)
        raise


def copy_text() -> str:
    """Select all and copy, return clipboard text."""
    _require_pyautogui()
    try:
        import pyperclip
        press_key("ctrl+a")
        time.sleep(0.1)
        press_key("ctrl+c")
        time.sleep(0.2)
        text = pyperclip.paste()
        log_action("copy_text", f"Copied {len(text)} chars")
        return text
    except Exception as e:
        log_error("copy_text", e)
        return ""


def paste_text(text: str):
    """Paste text via clipboard (faster than typing for long text)."""
    _require_pyautogui()
    try:
        import pyperclip
        pyperclip.copy(text)
        press_key("ctrl+v")
        log_action("paste_text", f"Pasted {len(text)} chars")
    except Exception as e:
        log_error("paste_text", e)
        raise


# ── Smart element interaction ──────────────────────────────────────────────

def reliable_click(x: int, y: int, label: str) -> bool:
    """Precise, assertive click with multi-factor verification."""
    from horizon.vision import (
        get_region_image, is_region_different, focus_window_at_point, 
        validate_match, get_active_window_title, is_navigation_occurred
    )
    import random
    
    _require_pyautogui()
    
    # Capture state before interaction
    old_title = get_active_window_title()
    
    # 1. Bring Target to Focus
    focus_window_at_point(x, y)
    
    for attempt in range(3):
        # Slightly jitter the position on retries
        ox = x + (random.randint(-5, 5) if attempt > 0 else 0)
        oy = y + (random.randint(-5, 5) if attempt > 0 else 0)
        
        # 2. Stabilize & Validate
        move_to(ox, oy, duration=0.2)
        time.sleep(0.3)
        
        if not validate_match(ox, oy, label):
            log("warning", f"Validation failed at ({ox}, {oy}) for '{label}'. Trying next.")
            continue

        # 3. Pre-click Snapshot
        snap_w, snap_h = 120, 120
        snap_x, snap_y = max(0, ox - snap_w//2), max(0, oy - snap_h//2)
        before_img = get_region_image(snap_x, snap_y, snap_w, snap_h)

        # 4. Assertive Click
        try:
            if attempt == 0:
                # First attempt: single long tap
                pyautogui.mouseDown(ox, oy)
                time.sleep(0.2) # Longer hold (200ms)
                pyautogui.mouseUp(ox, oy)
                log_action("reliable_click", f"Attempt 1 (Long Tap) at ({ox}, {oy})")
            else:
                # Retries: Double-click (force trigger)
                pyautogui.click(ox, oy, clicks=2, interval=0.1)
                log_action("reliable_click", f"Attempt {attempt+1} (Double Click) at ({ox}, {oy})")
        except Exception as e:
            log_error("reliable_click", e)
            continue

        # 5. Post-click Verification (Multi-factor)
        time.sleep(1.0) # Wait 1s for browser response/navigation
        
        ui_changed = is_region_different(before_img, snap_x, snap_y, snap_w, snap_h)
        nav_occurred = is_navigation_occurred(old_title)
        
        if ui_changed or nav_occurred:
            reason = "UI changed" if ui_changed else "Navigation detected"
            log("info", f"Click verified! ({reason}) at ({ox}, {oy}).")
            return True
        else:
            log("warning", f"Click attempt {attempt+1} ignored. No change detected.")

    log("error", f"Reliable click failed for '{label}' after 3 assertive attempts.")
    return False


def click_element(label: str, context: str = "") -> bool:
    """
    Find a UI element using smart heuristics, validate it, and click reliably.
    Tries top candidates and uses the reliable_click validation loop.
    """
    from horizon.vision import find_candidates
    
    candidates = find_candidates(label, context)
    if not candidates:
        log("warning", f"click_element: '{label}' not found on screen")
        return False
        
    # Try top candidates
    for i, c in enumerate(candidates[:3]):
        if reliable_click(c["x"], c["y"], label):
            return True
        else:
            log("warning", f"Candidate {i+1} failed reliable click cycle.")
            
    return False


def move_to_element(label: str, context: str = "") -> bool:
    """Find a UI element and move the cursor to it."""
    from horizon.vision import find_element
    element = find_element(label, context)
    if element:
        move_to(element["x"], element["y"])
        log_action("move_to_element", f"Label='{label}' at ({element['x']}, {element['y']})")
        return True
    return False


def type_in_field(field_label: str, text: str) -> bool:
    """
    Find an input field by label, click it, and type text.
    Returns True if successful.
    """
    if click_element(field_label):
        time.sleep(0.2)
        press_key("ctrl+a")    # select all existing text
        time.sleep(0.1)
        type_text(text)
        return True
    return False


def get_screen_size() -> tuple:
    """Return (width, height) of the primary screen."""
    _require_pyautogui()
    return pyautogui.size()


def get_mouse_position() -> tuple:
    """Return current (x, y) mouse position."""
    _require_pyautogui()
    return pyautogui.position()
