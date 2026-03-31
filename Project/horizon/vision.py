"""
Horizon Vision Module — Eyes: screenshot capture, OCR, UI element detection.
"""

import os
import re
import sys
import time
from horizon.logger import log

# ── Graceful imports (vision is optional if packages not installed) ─────────

try:
    import pyautogui
    import PIL.Image as PILImage
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False
    log("warning", "pyautogui not installed — screenshot capture unavailable")

try:
    import cv2
    import numpy as np
    _CV2 = True
except ImportError:
    _CV2 = False
    log("warning", "opencv not installed — image processing unavailable")

try:
    import pytesseract
    # Common Windows Tesseract install path
    _TESSERACT_PATHS = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for _p in _TESSERACT_PATHS:
        if os.path.exists(_p):
            pytesseract.pytesseract.tesseract_cmd = _p
            break
    _TESSERACT = True
except ImportError:
    _TESSERACT = False
    log("warning", "pytesseract not installed — OCR unavailable")

try:
    from pywinauto import Desktop
    _PYWINAUTO = True
except ImportError:
    _PYWINAUTO = False
    log("warning", "pywinauto not installed — UI element detection unavailable")


# ── Screenshot ─────────────────────────────────────────────────────────────

def capture_screenshot() -> "PILImage.Image | None":
    """Capture the current screen as a PIL Image."""
    if not _PYAUTOGUI:
        log("error", "Cannot capture screenshot: pyautogui not installed")
        return None
    try:
        img = pyautogui.screenshot()
        log("debug", "Screenshot captured")
        return img
    except Exception as e:
        log("error", f"Screenshot failed: {e}")
        return None


def save_screenshot(path: str = "horizon_screen.png") -> str:
    """Save the current screenshot to disk. Returns the path."""
    img = capture_screenshot()
    if img:
        img.save(path)
        log("info", f"Screenshot saved: {path}")
        return path
    return ""


# ── OCR ────────────────────────────────────────────────────────────────────

def ocr_screen(image=None) -> str:
    """Extract all visible text from the screen."""
    if not _TESSERACT:
        log("error", "OCR unavailable: pytesseract not installed")
        return ""
    if image is None:
        image = capture_screenshot()
    if image is None:
        return ""
    try:
        text = pytesseract.image_to_string(image)
        log("debug", f"OCR extracted {len(text)} chars")
        return text
    except Exception as e:
        log("error", f"OCR failed: {e}")
        return ""


def ocr_region(x: int, y: int, w: int, h: int) -> str:
    """Run OCR on a specific screen region."""
    if not _PYAUTOGUI or not _TESSERACT:
        return ""
    try:
        img = pyautogui.screenshot(region=(x, y, w, h))
        return pytesseract.image_to_string(img).strip()
    except Exception as e:
        log("error", f"OCR region failed: {e}")
        return ""


def get_region_image(x: int, y: int, w: int, h: int) -> "PILImage.Image | None":
    """Capture a specific region of the screen."""
    if not _PYAUTOGUI: return None
    try:
        return pyautogui.screenshot(region=(x, y, w, h))
    except:
        return None


def is_region_different(old_img: "PILImage.Image", x: int, y: int, w: int, h: int, threshold: float = 0.01) -> bool:
    """Check if the screen region has changed compared to old_img."""
    new_img = get_region_image(x, y, w, h)
    if not old_img or not new_img: return True # Assume change if one is missing
    
    if not _CV2:
        # Simple PIL difference logic
        from PIL import ImageChops
        diff = ImageChops.difference(old_img, new_img)
        if diff.getbbox():
            return True
        return False
    else:
        # Advanced CV2/Numpy difference (more robust to noise)
        arr1 = np.array(old_img.convert('L'))
        arr2 = np.array(new_img.convert('L'))
        diff = cv2.absdiff(arr1, arr2)
        _, thresh = cv2.threshold(diff, 30, 255, cv2.THRESH_BINARY)
        change_ratio = np.count_nonzero(thresh) / thresh.size
        return change_ratio > threshold


def focus_window_at_point(x: int, y: int):
    """Ensure the window at the given coordinates is in the foreground."""
    if not _PYWINAUTO: return
    try:
        import ctypes
        from pywinauto import Desktop
        # Try to bring window to front
        hwnd = ctypes.windll.user32.WindowFromPoint(x, y)
        if hwnd:
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            time.sleep(0.1)
    except:
        pass


# ── Smart UI Element Detection ─────────────────────────────────────────────

def _run_ocr_strategy(label_lower: str, image=None):
    """Scan full screen for all phrase matches using OCR."""
    candidates = []
    if not _TESSERACT: return candidates
    try:
        from thefuzz import fuzz
        if image is None: image = capture_screenshot()
        if not image: return []
        
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        
        # Group words into lines based on "top" coordinate (slack for skewed text)
        lines = {}
        slack = 12
        for i in range(len(data["text"])):
            txt = data["text"][i].strip()
            if not txt: continue
            
            top = data["top"][i]
            line_key = None
            for existing_top in lines.keys():
                if abs(existing_top - top) <= slack:
                    line_key = existing_top
                    break
            if line_key is None:
                line_key = top
                lines[line_key] = []
            
            lines[line_key].append({
                "text": txt,
                "x": data["left"][i] + data["width"][i] // 2,
                "y": data["top"][i] + data["height"][i] // 2,
                "w": data["width"][i],
                "h": data["height"][i]
            })

        for _, words in lines.items():
            words.sort(key=lambda x: x["x"])
            full_line_text = " ".join([w["text"] for w in words])
            score = fuzz.partial_ratio(label_lower, full_line_text.lower())
            
            if score > 75:
                # Calculate phrase bounding box
                min_x = words[0]["x"] - words[0]["w"] // 2
                max_x = words[-1]["x"] + words[-1]["w"] // 2
                mid_x = (min_x + max_x) // 2
                mid_y = words[0]["y"]
                total_w = max_x - min_x
                max_h = max([w["h"] for w in words])
                
                candidates.append({
                    "x": mid_x, "y": mid_y, "w": total_w, "h": max_h,
                    "text": full_line_text, "conf": score, "strategy": "ocr"
                })
    except Exception as e:
        log("error", f"OCR strategy failed: {e}")
    return candidates


def _run_uia_strategy(label_lower: str):
    """Scan all windows for all matches using UI Automation."""
    candidates = []
    if not _PYWINAUTO: return candidates
    try:
        from pywinauto import Desktop
        from thefuzz import fuzz
        desktop = Desktop(backend="uia")
        
        for window in desktop.windows(visible_only=True):
            try:
                # Descendants search is thorough but can be slow
                for elem in window.descendants():
                    try:
                        txt = elem.window_text() or elem.element_info.name
                        if not txt: continue
                        
                        score = fuzz.partial_ratio(label_lower, txt.lower())
                        if score > 80:
                            rect = elem.rectangle()
                            if rect.width() > 0 and rect.height() > 0:
                                candidates.append({
                                    "x": rect.mid_point().x, "y": rect.mid_point().y,
                                    "w": rect.width(), "h": rect.height(),
                                    "text": txt, "conf": score, "strategy": "uia"
                                })
                    except: continue
            except: continue
    except Exception as e:
        log("error", f"UIA strategy failed: {e}")
    return candidates


def _rank_candidates(candidates: list, label: str, context: str = "") -> list:
    """Heuristic ranking of potential click targets."""
    if not candidates: return []
    
    # We need screen size for centrality calculations
    # Importing here to avoid circular dependencies
    from horizon.actions import get_screen_size
    width, height = get_screen_size()
    center_x, center_y = width // 2, height // 2
    context_lower = context.lower()

    scored = []
    for c in candidates:
        score = c["conf"] # Start with base detection confidence
        
        # 1. Centrality: Prefer elements closer to center (+ up to 20 points)
        dist_x = abs(c["x"] - center_x) / width
        dist_y = abs(c["y"] - center_y) / height
        score += (1.0 - (dist_x + dist_y)) * 20
        
        # 2. Size: Prefer larger elements (+ up to 10 points)
        # Normalized area: (w*h) vs a typical large button size
        area_score = min(((c["w"] * c["h"]) / 10000) * 5, 10)
        score += area_score
        
        # 3. Content Area Focus
        # Penalize extreme top (0-120px) where browser tabs usually live
        if c["y"] < 120:
            score -= 50
        # Penalize extreme bottom (Taskbar)
        if c["y"] > height - 60:
            score -= 30

        # context-specific: youtube likes content in center-ish
        if "youtube" in context_lower or "music" in context_lower:
            if 200 < c["y"] < height - 200:
                score += 20
        
        scored.append({**c, "rank_score": score})

    # Sort by rank_score descending
    return sorted(scored, key=lambda x: x["rank_score"], reverse=True)


def validate_match(x: int, y: int, label: str) -> bool:
    """Re-verify target text by taking a small crop around the coordinates."""
    if not _TESSERACT: return True # Assume OK if OCR missing
    try:
        from thefuzz import fuzz
        # Crop 200x100 around target
        crop_w, crop_h = 250, 150
        left = max(0, x - crop_w // 2)
        top = max(0, y - crop_h // 2)
        
        img = pyautogui.screenshot(region=(left, top, crop_w, crop_h))
        text = pytesseract.image_to_string(img).lower().strip()
        
        score = fuzz.partial_ratio(label.lower(), text)
        log("debug", f"Validation at ({x},{y}): score={score}, saw='{text[:30]}'")
        return score > 60
    except:
        return True


def find_candidates(label: str, context: str = "", image=None) -> list:
    """Gather and rank all potential target candidates."""
    label_lower = label.lower().strip()
    
    # 1. Detect All
    candidates = _run_uia_strategy(label_lower)
    candidates += _run_ocr_strategy(label_lower, image)
    
    if not candidates:
        return []
        
    # 2. Rank candidates by heuristics
    return _rank_candidates(candidates, label, context)


def find_element(label: str, context: str = "", image=None) -> dict | None:
    """Unified smart detection orchestrator (returns top candidate)."""
    ranked = find_candidates(label, context, image)
    if not ranked:
        return None
        
    best = ranked[0]
    log("info", f"SmartTarget found '{label}' via {best['strategy']} at ({best['x']}, {best['y']}) [Score: {best.get('rank_score', 0):.1f}]")
    return best


def find_all_elements(image=None) -> list:
    """Extract all text elements for screen context."""
    if not _TESSERACT: return []
    if image is None: image = capture_screenshot()
    if not image: return []
    try:
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        elements = []
        for i, word in enumerate(data["text"]):
            if word.strip() and int(data["conf"][i]) > 40:
                elements.append({
                    "text": word,
                    "x": data["left"][i] + data["width"][i] // 2,
                    "y": data["top"][i] + data["height"][i] // 2,
                    "conf": data["conf"][i]
                })
        return elements
    except:
        return []


def get_active_window_title() -> str:
    """Get the title of the foreground window."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except:
        return ""


def get_visible_icons() -> list:
    """Extract button/tab names from active window."""
    if not _PYWINAUTO: return []
    try:
        desktop = Desktop(backend="uia")
        active = desktop.windows(visible_only=True, active_only=True)
        if not active: return []
        
        window = active[0]
        icons = []
        descendants = window.descendants(control_type="Button") + \
                      window.descendants(control_type="ListItem") + \
                      window.descendants(control_type="TabItem")
                      
        for elem in descendants:
            name = elem.window_text()
            if name: icons.append(name)
        return list(set(icons))[:30]
    except:
        return []


def get_taskbar_apps() -> list:
    """Extract app names from taskbar."""
    if not _PYWINAUTO: return []
    try:
        desktop = Desktop(backend="uia")
        tray = desktop.window(class_name="Shell_TrayWnd")
        apps = []
        for btn in tray.descendants(control_type="Button"):
            text = btn.window_text()
            if text:
                clean = text.replace('\u200e', '').split('\n')[0].strip()
                if clean and clean not in ["Start", "Search", "Clock", "Volume", "Network"]:
                    apps.append(clean)
        return list(set(apps))
    except:
        return []


def get_screen_context() -> dict:
    """Summarize screen for LLM."""
    img = capture_screenshot()
    ctx = {
        "active_window": get_active_window_title(),
        "screen_text": ocr_screen(img)[:1500] if img else "",
        "elements": find_all_elements(img)[:40],
        "visible_icons": get_visible_icons(),
        "has_vision": _PYAUTOGUI and _TESSERACT
    }
    return ctx


def wait_for_element(label: str, context: str = "", timeout: int = 15) -> bool:
    """Poll for an element's appearance until timeout."""
    log("info", f"Waiting for element '{label}' (timeout: {timeout}s)...")
    start = time.time()
    while time.time() - start < timeout:
        if find_element(label, context):
            return True
        time.sleep(1)
    return False


def is_video_playing() -> bool:
    """Detect if a video is likely playing (checks for Pause button via UIA or OCR)."""
    if not _PYWINAUTO: return False
    try:
        from pywinauto import Desktop
        desktop = Desktop(backend="uia")
        # Search all visible windows for a 'Pause' button (standard for YouTube/Spotify)
        for window in desktop.windows(visible_only=True):
            for elem in window.descendants(control_type="Button"):
                if "Pause" in (elem.window_text() or elem.element_info.name):
                    return True
        # Fallback to OCR search for "Pause"
        img = capture_screenshot()
        if img:
            from thefuzz import fuzz
            text = ocr_screen(img).lower()
            if "pause" in text:
                return True
        return False
    except:
        return False


def is_navigation_occurred(old_title: str) -> bool:
    """Check if the active window title has changed, indicating navigation or state change."""
    new_title = get_active_window_title()
    if not old_title or not new_title: return False
    
    # Simple check: is it exactly the same?
    if new_title == old_title:
        return False
        
    # More robust check: does it share a common root (e.g. "YouTube") but different suffix?
    # This indicates a successful page load/navigation.
    log("debug", f"Navigation detected: '{old_title}' -> '{new_title}'")
    return True
