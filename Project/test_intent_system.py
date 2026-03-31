import sys
import os
import time

# Add project to path
sys.path.append(r"d:\HORIZON-AI--v4--main\HORIZON-AI--v4--main\Project")

from horizon.intent_engine import IntentPlanner, IntentExecutor, IntentStep

def test_intent_planning():
    print("Testing Intent Planning Flow...")
    planner = IntentPlanner()
    plan = planner.plan_play("Lush Life", "youtube")
    
    assert len(plan) >= 2, "Plan too short"
    assert "Open youtube search" in plan[0].name
    assert "Find and Click 'Lush Life'" in plan[1].name
    assert len(plan[1].fallback_steps) > 0, "No fallback defined for clicking"
    print("  Planning OK.")

def test_executor_with_mock():
    print("\nTesting Intent Executor (Mocked)...")
    executor = IntentExecutor()
    
    # Mock steps
    def action_ok(): pass
    def verifier_fail(): return False
    
    fallback_ran = [False]
    def fallback_action(): fallback_ran[0] = True
    
    # Step that fails and triggers fallback
    step = IntentStep(
        name="Test Fail Step",
        action=action_ok,
        verifier=verifier_fail,
        timeout=1, # fast timeout for test
        fallback_steps=[
            IntentStep(name="Fallback Step", action=fallback_action)
        ]
    )
    
    print("  Running plan with failing step...")
    res = executor.execute([step])
    
    assert fallback_ran[0] is True, "Fallback was NOT triggered!"
    assert res is True, "Executor reported failure despite successful fallback"
    print("  Execution & Fallback OK.")

if __name__ == "__main__":
    try:
        test_intent_planning()
        test_executor_with_mock()
        print("\nALL INTENT ENGINE TESTS PASSED!")
    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        sys.exit(1)
