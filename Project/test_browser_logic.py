import sys
import os
import urllib.parse

# Add project to path
sys.path.append(r"d:\HORIZON-AI--v4--main\HORIZON-AI--v4--main\Project")

from horizon.agent import _fast_intent
from horizon.os_control import search_on_browser

def test_browser_intents():
    print("Testing browser intents in _fast_intent...")
    
    # Test 1: go to google.com (URL intent)
    res = _fast_intent("go to google.com")
    print(f"'go to google.com' -> {res}")
    assert res[0]["tool"] == "search_on_browser", "Failed: go to google.com NOT routed to search_on_browser"
    assert res[0]["args"]["query"] == "google.com"

    # Test 2: search for cats (Search intent)
    res = _fast_intent("search for cats")
    print(f"'search for cats' -> {res}")
    assert res[0]["tool"] == "search_on_browser"
    assert res[0]["args"]["query"] == "cats"

def test_url_detection():
    print("\nTesting URL detection in search_on_browser...")
    
    # Mock os.system to see what URL is actually being 'started'
    import os
    original_os_system = os.system
    last_cmd = []
    os.system = lambda x: last_cmd.append(x)
    
    # Case 1: Pure URL
    search_on_browser("google.com")
    print(f"'google.com' -> {last_cmd[-1]}")
    assert "https://google.com" in last_cmd[-1], "Failed: google.com didn't add https"
    
    # Case 2: Full URL
    search_on_browser("https://wikipedia.org")
    print(f"'https://wikipedia.org' -> {last_cmd[-1]}")
    assert "https://wikipedia.org" in last_cmd[-1]
    
    # Case 3: Search query
    search_on_browser("how to bake bread")
    print(f"'how to bake bread' -> {last_cmd[-1]}")
    assert "google.com/search?q=" in last_cmd[-1], "Failed: search query didn't trigger Google search"
    
    os.system = original_os_system

if __name__ == "__main__":
    try:
        test_browser_intents()
        test_url_detection()
        print("\nALL BROWSER LOGIC TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
