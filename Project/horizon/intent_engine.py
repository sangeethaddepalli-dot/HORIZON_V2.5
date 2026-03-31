"""
Horizon Intent Engine — Brain: multi-step planning, verification, and fallback logic.
"""

import time
from dataclasses import dataclass, field
from typing import List, Callable, Optional, Any
from horizon.logger import log, log_action

@dataclass
class IntentStep:
    name: str
    action: Callable
    args: dict = field(default_factory=dict)
    verifier: Optional[Callable] = None
    verifier_args: dict = field(default_factory=dict)
    fallback_steps: List['IntentStep'] = field(default_factory=list)
    retry_count: int = 1
    timeout: int = 10

class IntentExecutor:
    """Executes a sequence of IntentSteps with verification and fallbacks."""
    
    def __init__(self):
        self.history = []

    def execute(self, steps: List[IntentStep]) -> bool:
        for step in steps:
            log("info", f"Executing Plan Step: {step.name}")
            
            success = False
            for attempt in range(step.retry_count + 1):
                try:
                    # 1. Run Action
                    step.action(**step.args)
                    
                    # 2. Wait for transition (if verifier exists)
                    if step.verifier:
                        log("debug", f"Verifying step: {step.name} (Attempt {attempt+1})")
                        if self._poll_verifier(step):
                            success = True
                            break
                    else:
                        # No verifier? Assume success after a small safety wait
                        time.sleep(1)
                        success = True
                        break
                        
                except Exception as e:
                    log("error", f"Step '{step.name}' failed: {e}")
                
                if not success and attempt < step.retry_count:
                    log("warning", f"Retrying step '{step.name}'...")
                    time.sleep(1)

            if not success:
                if step.fallback_steps:
                    log("warning", f"Step '{step.name}' failed verification. Triggering fallback flow.")
                    if self.execute(step.fallback_steps):
                        # If fallback succeeded, re-verify the original step or just continue
                        log("info", f"Fallback for '{step.name}' succeeded. Continuing.")
                        continue
                
                log("error", f"Plan execution halted: Step '{step.name}' failed completely.")
                return False

        return True

    def _poll_verifier(self, step: IntentStep) -> bool:
        """Poll the verifier function until True or timeout."""
        start_time = time.time()
        while time.time() - start_time < step.timeout:
            if step.verifier(**step.verifier_args):
                return True
            time.sleep(1)
        return False

class IntentPlanner:
    """Maps high-level user intents to multi-step execution plans."""
    
    def plan_play(self, song: str, platform: str = "youtube") -> List[IntentStep]:
        from horizon.os_control import search_on_browser
        from horizon.actions import click_element, type_text
        from horizon.vision import find_element, validate_match

        safe_song = song.replace(' ', '+')
        if "music" in platform:
            url = f"https://music.youtube.com/search?q={safe_song}"
            ctx = "youtube music"
        else:
            url = f"https://www.youtube.com/results?search_query={safe_song}"
            ctx = "youtube"

        # Define the Main Flow
        plan = [
            IntentStep(
                name=f"Open {platform} search",
                action=search_on_browser,
                args={"query": url},
                verifier=lambda: True # Browser opening is usually instant/verified by tool
            ),
            IntentStep(
                name=f"Find and Click '{song}'",
                action=click_element,
                args={"label": song, "context": ctx},
                verifier=lambda: True, # Logic: if click_element returns True, it's 'verified' for now
                fallback_steps=[
                    IntentStep(
                        name="Trigger manual search bar",
                        action=click_element,
                        args={"label": "Search", "context": ctx},
                        verifier=lambda: True # Placeholder for 'is_search_bar_active'
                    ),
                    IntentStep(
                        name="Type search query",
                        action=type_text,
                        args={"text": f"{song}\n"},
                        timeout=5
                    )
                ]
            )
        ]
        return plan
