import sys
import os

# Add project to path
sys.path.append(r"d:\HORIZON-AI--v4--main\HORIZON-AI--v4--main\Project")

from horizon.vision import _rank_candidates

def test_smart_ranking():
    print("Testing Smart Ranking Heuristics...")
    
    # Simulate two candidates for "Lush Life"
    candidates = [
        {
            "text": "Lush Life - YouTube", 
            "x": 200, "y": 40, "w": 150, "h": 30, # Top bar (Tab)
            "conf": 99, "strategy": "ocr"
        },
        {
            "text": "Zara Larsson - Lush Life", 
            "x": 960, "y": 500, "w": 400, "h": 100, # Center (Content)
            "conf": 90, "strategy": "ocr"
        }
    ]
    
    # Mock screen size 1920x1080 (Ranking needs this)
    # We expect the content match to win because:
    # 1. It's more central.
    # 2. It's larger.
    # 3. It's not in the penalized "tab" zone (y < 150).
    
    ranked = _rank_candidates(candidates, "Lush Life", context="youtube")
    
    for i, c in enumerate(ranked):
        print(f"Rank {i+1}: {c['text']} | Score: {c['rank_score']:.1f} | Y: {c['y']}")
    
    assert ranked[0]["text"] == "Zara Larsson - Lush Life", "FAILED: Tab text was ranked higher than content!"
    print("  Smart Ranking OK (Content prioritized over Tabs).")

if __name__ == "__main__":
    try:
        test_smart_ranking()
        print("\nALL SMART TARGETING TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
