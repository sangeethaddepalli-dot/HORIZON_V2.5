import sys
import os

# Add project to path
sys.path.append(r"d:\HORIZON-AI--v4--main\HORIZON-AI--v4--main\Project")

from horizon.agent import _fast_intent
from horizon.os_control import open_application

def test_fast_intent():
    print("Testing _fast_intent...")
    
    # Test 1: Turn off bluetooth (should NOT trigger shutdown)
    res = _fast_intent("turn off bluetooth")
    print(f"'turn off bluetooth' -> {res}")
    assert res is None or (len(res) > 0 and res[0]["tool"] != "control_system"), "Failed: bluetooth triggered shutdown"

    # Test 2: Shut down the pc (should trigger shutdown)
    res = _fast_intent("shut down the pc")
    print(f"'shut down the pc' -> {res}")
    assert res[0]["tool"] == "control_system", "Failed: shutdown NOT triggered"
    
    # Test 3: Open youtube music and play lush life
    # The splitting logic is in run_agent_loop, so we test the 'open' part here
    # The regex should only catch 'youtube music'
    res = _fast_intent("open youtube music and play lush life")
    print(f"'open youtube music and play lush life' -> {res}")
    assert res[0]["args"]["app_name"] == "youtube music", f"Failed: matched {res[0]['args']['app_name']}"

def test_app_matching():
    print("\nTesting open_application matching...")
    # This calls os.system which we can't easily capture here without mocking
    # but we can see the return string.
    
    # We'll mock os.system for a second
    import os
    original_os_system = os.system
    os.system = lambda x: print(f"  [MOCK OS.SYSTEM]: {x}")
    
    res = open_application("youtube")
    print(f"'youtube' -> {res}")
    assert "youtube" in res.lower() and "music" not in res.lower(), "Failed: youtube matched music"
    
    res = open_application("youtube music")
    print(f"'youtube music' -> {res}")
    assert "music" in res.lower(), "Failed: youtube music didn't match"
    
    os.system = original_os_system

if __name__ == "__main__":
    try:
        test_fast_intent()
        test_app_matching()
        print("\nALL LOGIC TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
