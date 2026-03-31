import sys
import os
import time
from unittest.mock import MagicMock, patch

# Add project to path
sys.path.append(r"d:\HORIZON-AI--v4--main\HORIZON-AI--v4--main\Project")

from horizon.actions import reliable_click

def test_reliable_click_logic():
    print("Testing Reliable Click Logic (Mocked)...")
    
    # Mock vision functions
    with patch('horizon.vision.get_region_image') as mock_snap, \
         patch('horizon.vision.is_region_different') as mock_diff, \
         patch('horizon.vision.focus_window_at_point') as mock_focus, \
         patch('horizon.vision.validate_match') as mock_val, \
         patch('pyautogui.mouseDown') as mock_down, \
         patch('pyautogui.mouseUp') as mock_up, \
         patch('horizon.actions.move_to') as mock_move:
        
        # Scenario 1: First attempt fails (no UI change), second attempt succeeds
        mock_val.return_value = True
        mock_diff.side_effect = [False, True] # No change then change
        
        print("  Running Scenario: 1 retry needed...")
        success = reliable_click(100, 100, "Test Button")
        
        assert success is True
        assert mock_down.call_count == 2
        print("  Scenario 1 OK.")
        
        # Scenario 2: All 3 attempts fail
        mock_down.reset_mock()
        mock_diff.side_effect = [False, False, False]
        
        print("\n  Running Scenario: All attempts fail...")
        success = reliable_click(200, 200, "Refusing Button")
        
        assert success is False
        assert mock_down.call_count == 3
        print("  Scenario 2 OK.")

if __name__ == "__main__":
    try:
        test_reliable_click_logic()
        print("\nALL RELIABLE CLICK TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
