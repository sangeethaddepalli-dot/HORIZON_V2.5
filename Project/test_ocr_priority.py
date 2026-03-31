import sys
import os

# Add project to path
sys.path.append(r"d:\HORIZON-AI--v4--main\HORIZON-AI--v4--main\Project")

from horizon.agent import _fast_intent
from horizon.vision import find_element

def test_prefer_ocr_intent():
    print("Testing prefer_ocr intent in _fast_intent...")
    res = _fast_intent("play lush life")
    print(f"'play lush life' -> {res}")
    
    # Check if the 3rd step has prefer_ocr=True
    assert res[2]["tool"] == "click_element"
    assert res[2]["args"].get("prefer_ocr") is True, "Failed: prefer_ocr NOT set in play sequence"
    print("  Intent routing OK.")

def test_ocr_priority_logic():
    print("\nTesting OCR priority logic in find_element...")
    # We can't easily run real OCR without a screen, but we can verify
    # the function signature and the logic flow if we mock.
    
    import horizon.vision as vision
    original_ocr = vision._run_ocr_strategy
    original_uia = vision._run_uia_strategy
    
    order = []
    vision._run_ocr_strategy = lambda *args, **kwargs: (order.append("ocr"), [])[1]
    vision._run_uia_strategy = lambda *args, **kwargs: (order.append("uia"), [])[1]
    
    # Test prefer_ocr=True
    vision.find_element("test", prefer_ocr=True)
    print(f"Order with prefer_ocr=True: {order}")
    assert order[0] == "ocr", "Failed: OCR not prioritized"
    
    # Test prefer_ocr=False
    order = []
    vision.find_element("test", prefer_ocr=False)
    print(f"Order with prefer_ocr=False: {order}")
    assert order[0] == "uia", "Failed: UIA not prioritized"
    
    vision._run_ocr_strategy = original_ocr
    vision._run_uia_strategy = original_uia

if __name__ == "__main__":
    try:
        test_prefer_ocr_intent()
        test_ocr_priority_logic()
        print("\nALL OCR PRIORITY TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
