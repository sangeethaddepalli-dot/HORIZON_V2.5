import sys
import os

# Add project to path
sys.path.append(r"d:\HORIZON-AI--v4--main\HORIZON-AI--v4--main\Project")

from horizon.agent import _fast_intent
from horizon.os_control import TOOLS_REGISTRY

def test_music_autoplay():
    print("Testing music autoplay sequence...")
    res = _fast_intent("play lush life")
    print(f"'play lush life' -> {res}")
    
    # Check for 3-step sequence
    assert len(res) == 3, f"Expected 3 steps, got {len(res)}"
    assert res[0]["tool"] == "search_on_browser"
    assert res[1]["tool"] == "wait"
    assert res[2]["tool"] == "click_element"
    assert res[2]["args"]["label"] == "lush life"
    print("  Music sequence OK.")

def test_bluetooth_intent():
    print("\nTesting bluetooth intent routing...")
    res_on = _fast_intent("turn on bluetooth")
    print(f"'turn on bluetooth' -> {res_on}")
    assert res_on[0]["tool"] == "control_system"
    assert res_on[0]["args"]["command"] == "bluetooth on"

    res_off = _fast_intent("disable bluetooth")
    print(f"'disable bluetooth' -> {res_off}")
    assert res_off[0]["tool"] == "control_system"
    assert res_off[0]["args"]["command"] == "bluetooth off"
    print("  Bluetooth routing OK.")

def test_wait_tool():
    print("\nTesting wait tool registry...")
    assert "wait" in TOOLS_REGISTRY
    print("  Wait tool registered OK.")

if __name__ == "__main__":
    try:
        test_music_autoplay()
        test_bluetooth_intent()
        test_wait_tool()
        print("\nALL MUSIC & BT LOGIC TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
