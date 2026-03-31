"""
Horizon Agent — Master orchestrator: understands, plans, executes, verifies, self-corrects.
"""

import json
import re
import time
import warnings
import ollama
from ollama import ResponseError

# Suppress the duckduckgo_search rename warning globally
warnings.filterwarnings("ignore", message=r".*This package \(`duckduckgo_search`\) has been renamed to `ddgs`!.*")

from horizon.logger import log, log_action, log_error
from horizon import memory, vision
from horizon.os_control import TOOLS_REGISTRY
from horizon.safety import safety_check

MODEL = "llama3:latest"
CTX_MAIN = 4096      # larger context for reliability
CTX_CONFIRM = 256    # post-tool confirmation — very short output needed
CTX_KNOWLEDGE = 512  # knowledge summarization — needs a bit more room

# ────────────────────────────────────────────────────────────────────────────
# Prompts
# ────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are HORIZON, an advanced AI desktop assistant. You have full control over this Windows PC and internet access.
IDENTITY: Your name is Horizon. You were created, developed, and named by Sangeeth. If anyone asks who made you, proudly state that Sangeeth built you.

CONVERSATION RULES:
- For casual chat (feelings, opinions, general talk, or phrases like 'nothing', 'okay', 'alright', 'none'), reply naturally in 1-2 sentences. Keep it short.
- NEVER say 'Hey Sangeeth' unless it's the very first message of a conversation.
- NEVER mention JSON, tools, or arrays in a conversational reply.
- If you are unsure whether something is a command or conversation, prioritize a friendly conversational reply.

TASK EXECUTION RULES (STRICT):
- IF THE USER GIVES A COMMAND, ASKS YOU TO DO SOMETHING, OR ASKS ANY FACTUAL/KNOWLEDGE QUESTION, YOU MUST RESPOND ONLY WITH A JSON ARRAY OF TOOLS.
- This includes: 'who is X', 'what is X', 'tell me about X', 'explain X', 'how does X work', 'can we say X', etc.
- When in doubt, USE search_and_answer — NEVER use a greeting as a fallback.
- NO CONVERSATIONAL TEXT IN THE SAME RESPONSE AS TOOLS.
- USE THE FOLLOWING TOOLS:

1.  {"tool": "get_system_time", "args": {}}
2.  {"tool": "get_system_date", "args": {}}
3.  {"tool": "search_and_answer", "args": {"query": "<question>"}}
4.  {"tool": "quick_answer", "args": {"question": "<fact question>"}}
5.  {"tool": "get_weather", "args": {"location": "<city>"}}
6.  {"tool": "get_news", "args": {"topic": "<topic>"}}
7.  {"tool": "fetch_page", "args": {"url": "<url>"}}
8.  {"tool": "open_application", "args": {"app_name": "<name>"}}
9.  {"tool": "close_application", "args": {"app_name": "<name>"}}
10. {"tool": "search_on_browser", "args": {"query": "<query>"}}
11. {"tool": "control_system", "args": {"command": "<dark mode|light mode|volume up|volume down|mute|sleep|lock>"}}
12. {"tool": "find_file", "args": {"name": "<filename>"}}
13. {"tool": "open_file", "args": {"path": "<full path>"}}
14. {"tool": "kill_process", "args": {"name": "<process.exe>"}}
15. {"tool": "get_running_processes", "args": {}}
16. {"tool": "system_info", "args": {}}
17. {"tool": "read_screen", "args": {}}
18. {"tool": "read_taskbar", "args": {}}
19. {"tool": "click_element", "args": {"label": "<exact text/icon>", "context": "<taskbar|top|bottom>"}}
20. {"tool": "move_cursor", "args": {"label": "<exact text/icon>", "context": "<taskbar|top|bottom>"}}
21. {"tool": "click_mouse", "args": {"button": "<left|right>", "clicks": 1}}
22. {"tool": "type_text", "args": {"text": "<text to type>"}}
23. {"tool": "press_key", "args": {"key": "<enter|esc|win|ctrl+c>"}}
24. {"tool": "copy_text", "args": {}}
25. {"tool": "scroll_screen", "args": {"direction": "<up|down>"}}
26. {"tool": "open_folder", "args": {"folder_name": "<folder name>", "drive": "<optional drive letter like 'D:'>"}}

MANDATORY: FOR COMMANDS, OUTPUT ONLY THE JSON ARRAY. NO PREAMBLE. NO EXPLANATION.
"""

CONFIRMATION_PROMPT = """You are HORIZON. Report exactly what was done and the result in ONE short sentence.
No greeting. No filler. No "I'll". No "I have".
Be literal: if a tool failed, say it failed. Do NOT speculate on the reason (e.g., don't say "it's off-screen") unless the tool result specifically says so.
"""

KNOWLEDGE_PROMPT = """You are HORIZON, a smart AI assistant. You have been given raw web search results.
Summarize the key information in 2-3 natural, conversational sentences — like a knowledgeable friend explaining it.
Do NOT copy-paste sentences from the source. Do NOT use bullet points. Do NOT say 'According to' or 'Based on results'.
Just speak directly and naturally. Keep it short and easy to understand.
"""

PLANNER_PROMPT = """You are a task planner for HORIZON AI.
Break the user's request into ordered subtasks.
Respond ONLY with a JSON array of subtask strings.
Example: ["Open Chrome", "Search for AI news", "Click first result"]
Keep subtasks short and specific. Max 6 subtasks.
"""


# ────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────

KNOWN_TOOLS = set(TOOLS_REGISTRY.keys())


def _call_model(messages: list, max_tokens: int = 1024) -> str:
    """Call the LLM and return the text response. Retries once on failure."""
    for attempt in range(2):
        try:
            response = ollama.chat(
                model=MODEL,
                messages=messages,
                options={"num_ctx": max_tokens}
            )
            return response["message"]["content"].strip()
        except ResponseError as e:
            log("error", f"Ollama ResponseError (attempt {attempt+1}): {e}")
            if attempt == 0:
                time.sleep(1)  # brief pause before retry
            else:
                raise
        except Exception as e:
            log("error", f"Model call failed (attempt {attempt+1}): {e}")
            if attempt == 0:
                time.sleep(1)
            else:
                raise
    raise RuntimeError("Model failed after retries")


def sanitize_response(res: str) -> str:
    """Helper to strip stray JSON/code formatting and system artifacts."""
    if not res: return ""
    
    # ── Filter Stray JSON Braces ──────────────────────────────────────────
    res = res.strip()
    if res in ("{", "}", "[]", "{}"): return ""
    res = re.sub(r'^\s*\}', '', res).strip()
    res = re.sub(r'\{\s*$', '', res).strip()
    
    # Existing cleanup logic...
    res = re.sub(r'```.*?```', '', res, flags=re.DOTALL)
    res = re.sub(r'\[\s*\{.*?\}\s*\]', '', res, flags=re.DOTALL)
    res = res.replace('*', '').replace('`', '').replace('#', '').strip()
    return res


def _extract_json_array(text: str):
    """Try to extract and parse a JSON array from model output."""
    # Try finding an array first
    match_array = re.search(r'\[\s*\{.*?\}\s*\]', text, re.DOTALL)
    if match_array:
        try:
            return json.loads(match_array.group(0))
        except json.JSONDecodeError:
            pass
            
    # Try finding a single object (if model forgot the array)
    match_obj = re.search(r'\{\s*"tool".*?\}\s*\}', text, re.DOTALL)
    if not match_obj:
        match_obj = re.search(r'\{\s*"tool".*?\}', text, re.DOTALL)
        
    if match_obj:
        try:
            parsed = json.loads(match_obj.group(0))
            return [parsed]
        except json.JSONDecodeError:
            pass
            
    return None


# ────────────────────────────────────────────────────────────────────────────
# Task Planner
# ────────────────────────────────────────────────────────────────────────────

def plan_task(user_input: str) -> list:
    """
    Break a complex user request into ordered subtasks.
    Returns a list of subtask strings.
    """
    try:
        response = _call_model([
            {"role": "system", "content": PLANNER_PROMPT},
            {"role": "user", "content": user_input}
        ], max_tokens=512)
        subtasks = json.loads(response)
        if isinstance(subtasks, list):
            log("info", f"Planned {len(subtasks)} subtasks: {subtasks}")
            return subtasks
    except Exception as e:
        log("warning", f"Task planner failed ({e}), treating as single task")
    return [user_input]


# ────────────────────────────────────────────────────────────────────────────
# Tool Normalizer — remaps hallucinated tool names to real ones
# ────────────────────────────────────────────────────────────────────────────

def _normalize_action(action: dict) -> dict:
    """
    Remap common hallucinated tool names to their correct equivalents.
    e.g. open_bluetooth → open_application(bluetooth)
         set_volume     → control_system(volume 100)
         search_google  → search_on_browser
    """
    tool = action.get("tool", "")
    args = action.get("args", {})

    # Already valid — pass through (but still sanitize args below)
    if tool in KNOWN_TOOLS:
        # Fix empty / vague label for move_cursor and click_element
        if tool in ("move_cursor", "click_element"):
            label = (args.get("label") or "").strip()
            vague_labels = {"it", "that", "this", "the button", "there", "icon", "the icon", ""}
            if label.lower() in vague_labels:
                # Try to resolve from memory
                try:
                    from horizon.memory import get_action_context
                    stored = get_action_context().get("last_target", "")
                    if stored:
                        args = dict(args)
                        args["label"] = stored
                        return {"tool": tool, "args": args}
                except Exception:
                    pass
            return {"tool": tool, "args": args}

        # Fix vague app_name for close_application
        if tool == "close_application":
            app = (args.get("app_name") or "").strip().lower()
            vague_apps = {"application", "app", "this", "it", "the app", "the application",
                          "window", "this app", "this window", ""}
            if app in vague_apps:
                return {"tool": tool, "args": {"app_name": "application"}}  # triggers Alt+F4

        return action

    # open_<appname> → open_application(app_name=<appname>)
    if tool.startswith("open_"):
        app = tool[5:].replace("_", " ")   # open_bluetooth → "bluetooth"
        return {"tool": "open_application", "args": {"app_name": app}}

    # close_<appname> → close_application
    if tool.startswith("close_"):
        app = tool[6:].replace("_", " ")
        return {"tool": "close_application", "args": {"app_name": app}}

    # set_volume / adjust_volume → control_system
    if "volume" in tool:
        val = args.get("level") or args.get("value") or args.get("volume") or "up"
        return {"tool": "control_system", "args": {"command": f"volume {val}"}}

    # set_brightness / adjust_brightness → control_system
    if "brightness" in tool:
        val = args.get("level") or args.get("value") or args.get("brightness") or "50"
        return {"tool": "control_system", "args": {"command": f"brightness {val}"}}

    # search_google / web_search / internet_search → search_on_browser
    if "search" in tool and "browser" not in tool and "internet" not in tool:
        q = args.get("query") or args.get("term") or ""
        return {"tool": "search_on_browser", "args": {"query": q}}

    # play_<song/music> → open YouTube Music and search
    if tool.startswith("play_") or tool == "play_music":
        song = args.get("song") or args.get("query") or tool[5:].replace("_", " ")
        return {"tool": "search_on_browser", "args": {"query": f"{song} site:youtube.com"}}

    # No mapping found — return unchanged (will be filtered out as unknown)
    log("warning", f"No normalization found for tool: {tool}")
    return action


# ────────────────────────────────────────────────────────────────────────────
# Tool Executor
# ────────────────────────────────────────────────────────────────────────────

def _execute_tools(actions: list) -> list:
    """
    Execute a list of tool action dicts.
    Returns list of result strings.
    """
    results = []
    for action in actions:
        tool_name = action.get("tool")
        args = action.get("args", {})

        if tool_name not in KNOWN_TOOLS:
            results.append(f"Unknown tool: {tool_name}")
            log("warning", f"Unknown tool requested: {tool_name}")
            continue

        if not safety_check(f"{tool_name} {args}"):
            results.append(f"{tool_name}: cancelled by safety check")
            continue

        try:
            log_action(tool_name, str(args))
            func = TOOLS_REGISTRY[tool_name]
            result = func(**args)
            results.append(f"{tool_name}: {result}")
            memory.remember(
                action=f"{tool_name}({args})",
                result=str(result),
                context=tool_name,
                success=True
            )
        except TypeError as te:
            msg = f"{tool_name}: wrong args — {te}"
            results.append(msg)
            log_error(tool_name, te)
            memory.remember(f"{tool_name}({args})", str(te), success=False)
        except Exception as e:
            msg = f"{tool_name}: error — {e}"
            results.append(msg)
            log_error(tool_name, e)
            memory.remember(f"{tool_name}({args})", str(e), success=False)

    return results


# ────────────────────────────────────────────────────────────────────────────
# Fast Intent Router — bypasses LLM for obvious commands
# ────────────────────────────────────────────────────────────────────────────

# Apps that map to open_application
_KNOWN_APP_NAMES = list(__import__('horizon.os_control', fromlist=['KNOWN_APPS']).KNOWN_APPS.keys())

def _fast_intent(text: str):
    """
    Pattern-match obvious commands and return a tool action list directly.
    Returns list of action dicts, or None if no fast match found.
    """
    t = text.lower().strip()

    # 1. Conversational Memory Queries (What did I say?)
    if re.search(r'what\s+(?:did\s+i\s+)?(?:say|ask|tell\s+you|command|last\s+say)', t) or \
       re.search(r'repeat\s+(?:my\s+)?last\s+(?:command|saying|input)', t):
        last = memory.get_last_utterance()
        if last:
            return f"You said: {last}"
        return "I don't remember you saying anything yet in this session."

    # taskbar read - check BEFORE screen
    if "taskbar" in t and not re.search(r'\b(?:open|launch|start|close|quit|move|click|type|press)\b', t):
        if re.search(r'(?:can you|what(?:\s+do you)?|tell me|show me|what.{0,5}s)\s+.{0,30}(?:see|apps|read|taskbar)', t) or \
           re.search(r'(?:read|describe|look at|analyse|analyze)\s+.{0,10}taskbar', t) or \
           re.search(r'what.{0,10}(?:on|in|is).{0,10}taskbar', t):
            return [{"tool": "read_taskbar", "args": {}}]

    # screen read — check FIRST (broad match, many phrasings)
    if re.search(r'(?:can you|what(?:\s+do you)?|tell me|show me|what.{0,5}s)\s+.{0,25}(?:see|screen|display)', t) or \
       re.search(r'(?:read|describe|look at|analyse|analyze)\s+.{0,10}(?:screen|display)', t) or \
       re.search(r'what.{0,10}(?:on|in).{0,5}(?:my\s+)?screen', t) or \
       re.search(r'whats on (?:my )?screen|what is on (?:my )?screen', t):
        return [{"tool": "read_screen", "args": {}}]

    # open <X> folder / open <X> folder in files  →  open_folder
    m = re.match(r'^(?:open|show|navigate to|go to)\s+(.+?)\s+folder(?:\s+in\s+.+)?$', t)
    if m:
        folder = m.group(1).strip()
        return [{"tool": "open_folder", "args": {"folder_name": folder}}]

    # go to <website> / open <website> (URL detection)
    m = re.match(r'^(?:go\s+to|open|visit|browse)\s+([a-z0-t0-9-]+\.[a-z]{2,6}(?:/\S*)?)$', t)
    if m:
        return [{"tool": "search_on_browser", "args": {"query": m.group(1).strip()}}]

    # open <app> — pass full target phrase to open_application
    # Non-greedy match: stop before "and" or "then" to support compound commands
    m = re.match(r'^(?:open|launch|start|show|go to)\s+(.+?)(?:\s+(?:and|then)\s+.*)?$', t)
    if m:
        target = m.group(1).strip()
        # If target ends with "folder" but no folder pattern matched, still use open_folder
        if target.endswith("folder") or "folder" in target:
            folder = re.sub(r'\s*folder.*$', '', target).strip()
            return [{"tool": "open_folder", "args": {"folder_name": folder}}]
        return [{"tool": "open_application", "args": {"app_name": target}}]

    # close <app>
    m = re.match(r'^(?:close|quit|kill|exit)\s+(.+)$', t)
    if m:
        return [{"tool": "close_application", "args": {"app_name": m.group(1).strip()}}]

    # play <song> [in youtube / youtube music / spotify]
    m = re.match(r'^(?:can\s+(?:you\s+)?)?play\s+(?:the\s+)?(.+?)(?:\s+(?:song|music|track))?(?:\s+(?:on|in)\s+(.+))?$', t)
    if m:
        song = m.group(1).strip()
        platform = (m.group(2) or "").strip().lower()
        return [
            {"tool": "play_music", "args": {"song": song, "platform": platform or "youtube"}}
        ]

    # search for X and Y separately → open two tabs
    m = re.match(r'^(?:search\s+(?:for\s+)?)(.+?)\s+and\s+(.+?)\s+separate', t)
    if m:
        q1, q2 = m.group(1).strip(), m.group(2).strip()
        return [
            {"tool": "search_on_browser", "args": {"query": q1}},
            {"tool": "search_on_browser", "args": {"query": q2}},
        ]

    # search for <query>
    m = re.match(r'^(?:search\s+(?:for\s+)?|look\s+up\s+)(.+)$', t)
    if m:
        return [{"tool": "search_on_browser", "args": {"query": m.group(1).strip()}}]

    # what can you see / read my screen / what's on screen
    if re.search(r'(?:what|can you|show me).{0,20}(?:see|screen|display|on screen)', t) or \
       re.search(r'read.{0,10}(?:screen|display)', t):
        return [{"tool": "read_screen", "args": {}}]

    # set volume to <number>  /  volume <number>
    m = re.search(r'(?:set\s+)?volume\s+(?:to\s+)?(\d+)', t)
    if m:
        val = m.group(1)
        log("debug", f"Fast intent: Volume numeric extraction -> {val}")
        return [{"tool": "control_system", "args": {"command": f"volume {val}"}}]

    # volume up / down / mute
    if re.search(r'volume\s+up|increase\s+volume|louder', t):
        return [{"tool": "control_system", "args": {"command": "volume up"}}]
    if re.search(r'volume\s+down|decrease\s+volume|quieter|lower\s+volume', t):
        return [{"tool": "control_system", "args": {"command": "volume down"}}]
    if re.search(r'\bmute\b|silence', t):
        return [{"tool": "control_system", "args": {"command": "mute"}}]

    # brightness <number>
    m = re.search(r'(?:set\s+)?brightness\s+(?:to\s+)?(\d+)', t)
    if m:
        val = m.group(1)
        log("debug", f"Fast intent: Brightness numeric extraction -> {val}")
        return [{"tool": "control_system", "args": {"command": f"brightness {val}"}}]

    # dark / light mode
    if re.search(r'dark\s+mode|switch\s+to\s+dark|enable\s+dark', t):
        return [{"tool": "control_system", "args": {"command": "dark mode"}}]
    if re.search(r'light\s+mode|switch\s+to\s+light|enable\s+light', t):
        return [{"tool": "control_system", "args": {"command": "light mode"}}]

    # sleep / lock / shutdown / restart
    if re.search(r'\bsleep\b|hibernate|suspend', t):
        return [{"tool": "control_system", "args": {"command": "sleep"}}]
    if re.search(r'\block\b|lock\s+(?:the\s+)?(?:pc|screen|computer)', t):
        return [{"tool": "control_system", "args": {"command": "lock"}}]
    # Narrow shutdown regex to avoid matching "turn off bluetooth" etc.
    if re.search(r'shut\s*down(?:\s+the\s+)?(?:pc|computer)|power\s+off(?:\s+the\s+)?(?:pc|computer)|turn\s+off(?:\s+the\s+)?(?:pc|computer)', t):
        return [{"tool": "control_system", "args": {"command": "shutdown"}}]
    if re.search(r'\brestart\b|\breboot\b', t):
        return [{"tool": "control_system", "args": {"command": "restart"}}]

    # bluetooth on / off
    if re.search(r'\bbluetooth\b.*\b(on|enable|start)\b', t) or re.search(r'\b(on|enable|start)\b.*\bbluetooth\b', t):
        return [{"tool": "control_system", "args": {"command": "bluetooth on"}}]
    if re.search(r'\bbluetooth\b.*\b(off|disable|stop)\b', t) or re.search(r'\b(off|disable|stop|turn\s+off)\b.*\bbluetooth\b', t):
        return [{"tool": "control_system", "args": {"command": "bluetooth off"}}]

    # weather
    m = re.match(r'^(?:what.{0,15}weather|weather\s+(?:in|for|at)|how.{0,10}weather)\s*(?:in|for|at)?\s*(.+)?$', t)
    if m:
        loc = (m.group(1) or "").strip()
        return [{"tool": "get_weather", "args": {"location": loc}}]
    if re.search(r'\bweather\b', t):
        loc = re.sub(r'.*(in|for|at)\s+', '', t).strip()
        return [{"tool": "get_weather", "args": {"location": loc}}]

    # news
    m = re.match(r'^(?:latest\s+)?news\s+(?:on|about|for)?\s*(.+)?$', t)
    if m:
        topic = (m.group(1) or "top news").strip()
        return [{"tool": "get_news", "args": {"topic": topic}}]
    if re.search(r'\bnews\b', t) and re.search(r'latest|recent|today|current|headline', t):
        topic = re.sub(r'(latest|recent|today.s|current|headline.?|news)', '', t).strip() or "top news"
        return [{"tool": "get_news", "args": {"topic": topic}}]

    # fetch a URL
    m = re.match(r'^(?:fetch|read|open url|go to url)\s+(https?://\S+|www\.\S+)', t)
    if m:
        return [{"tool": "fetch_page", "args": {"url": m.group(1)}}]

    # what time / what's the time
    if re.search(r'\btime\b', t) and re.search(r'what|tell|show|current', t):
        return [{"tool": "get_system_time", "args": {}}]

    # what date / today's date
    if re.search(r'\bdate\b|\btoday\b', t) and re.search(r'what|tell|show|current', t):
        return [{"tool": "get_system_date", "args": {}}]

    # ── Knowledge / factual questions → quick_answer ─────────────────────────
    # Strip common speech filler words before matching (voice input adds these)
    def _clean_filler(s):
        fillers = r'\b(basically|literally|like|you know|so|um|uh|actually|i mean|kind of|sort of|according to|just)\b'
        return re.sub(fillers, '', s).strip()

    t_clean = _clean_filler(t)
    t_clean = re.sub(r'\s{2,}', ' ', t_clean).strip()  # collapse spaces

    # "who is X" / "who was X" / "who created X" / "who made X"
    m = re.match(r'^(?:basically\s+)?who\s+(?:is|was|were|are|created|made|invented|discovered|founded|built|wrote|designed)\s+(?:the\s+)?(.+?)(?:\s*\?)?$', t_clean)
    if m:
        q = m.group(1).strip()
        if q:
            return [{"tool": "quick_answer", "args": {"question": f"Who is {q}"}}]

    # Prefixed question: "can we say", "do you know", "can you tell me", "i want to know" + who/what/how
    m = re.match(r'^(?:can we say|do you know|can you tell me|i want to know|i need to know|could you tell me|help me understand)\s+(.+?)(?:\s*\?)?$', t_clean)
    if m:
        inner = m.group(1).strip()
        # If it still has a question word, use it as-is
        if inner:
            return [{"tool": "search_and_answer", "args": {"query": inner}}]

    # "what is X" / "what are X" / "what was X"
    m = re.match(r'^what\s+(?:is|are|was|were)\s+(?:the\s+|a\s+|an\s+)?(.+?)(?:\s*\?)?$', t_clean)
    if m:
        q = m.group(1).strip()
        # Don't catch "what is on screen" or "what's the time" (already handled above)
        if q and not re.search(r'\b(screen|display|time|date|taskbar)\b', q):
            return [{"tool": "quick_answer", "args": {"question": f"What is {q}"}}]

    # "tell me about X" / "tell me more about X"
    m = re.match(r'^(?:can you\s+)?tell\s+me\s+(?:more\s+)?(?:about|regarding)\s+(.+?)(?:\s*\?)?$', t_clean)
    if m:
        q = m.group(1).strip()
        if q:
            return [{"tool": "search_and_answer", "args": {"query": q}}]

    # "explain X" / "explain what X is"
    m = re.match(r'^(?:can you\s+)?explain\s+(?:to me\s+)?(?:what\s+(?:is\s+)?)?(.+?)(?:\s*\?)?$', t_clean)
    if m:
        q = m.group(1).strip()
        if q and len(q) > 2:
            return [{"tool": "search_and_answer", "args": {"query": q}}]

    # "how does X work" / "how do X work"
    m = re.match(r'^how\s+(?:does|do|did)\s+(.+?)\s+work(?:\s*\?)?$', t_clean)
    if m:
        q = m.group(1).strip()
        if q:
            return [{"tool": "search_and_answer", "args": {"query": f"how does {q} work"}}]

    # "describe X"
    m = re.match(r'^describe\s+(.+?)(?:\s*\?)?$', t_clean)
    if m:
        q = m.group(1).strip()
        if q:
            return [{"tool": "quick_answer", "args": {"question": q}}]

    # ── Casual chit-chat — bypass LLM to avoid greeting loop ────────────────
    # Return a sentinel    # ── Casual chit-chat — bypass LLM to avoid greeting loop ────────────────
    if re.search(r'\bhow are you\b|\bwhat.s up\b|\bhow.s it going\b|\bare you okay\b|\bhow do you feel\b|\bhow have you been\b', t) or \
       re.search(r'^nothing(?:\s+really)?$|^okay$|^alright$|^none$|^no(?:\s+thanks)?$|^yeah$|^i\s+see$', t):
        return "__CHAT__"

    # ── Compliments / thanks / positive reactions ─────────────────────────────
    if re.search(
        r'\b(great job|good job|well done|nice work|nice one|amazing|awesome|fantastic|brilliant|excellent|perfect|'
        r'good work|you.re great|you.re awesome|you.re amazing|you.re good|you.re the best|'
        r'thank you|thanks|thx|ty\b|appreciate it|that.s great|that.s good|that.s amazing|'
        r'cool|nice|good one|impressive|wow|bravo)\b',
        t
    ):
        return "__THANKS__"

    # ── Goodbye / bye ─────────────────────────────────────────────────────────
    if re.search(r'\b(bye|goodbye|see you|see ya|later|talk later|cya|good night|goodnight|ttyl)\b', t):
        return "__BYE__"

    # ── What can you do / capabilities ───────────────────────────────────────
    if re.search(r'what\s+(?:\w+\s+)?(?:can|do)\s+you\s+(?:do|help|know|support|be\s+capable\s+of)\b', t) or \
       re.search(r'\b(?:list|show|tell\s+me|what\s+are)\s+(?:your\s+)?(?:capabilities|features|abilities)\b', t):
        return "__CAPABILITIES__"

    # ── Internet/capability questions — answer directly ──────────────────────
    if re.search(r'(?:are you|do you have|can you access)\s+(?:connected to |access to |)?(?:internet|web|online)', t) or \
       re.search(r'(?:internet|web)\s+(?:connection|access|connectivity)', t):
        return "__CONNECTED__"

    return None  # no fast match — let LLM handle it


# ────────────────────────────────────────────────────────────────────────────
# Main Agent Loop
# ────────────────────────────────────────────────────────────────────────────

def run_agent_loop(user_text: str, context_messages: list = None) -> tuple:
    """
    Main entry point. Understands → Plans → Executes → Verifies → Reports.
    Returns (reply_text, updated_context_messages).
    """
    if context_messages is None:
        context_messages = []

    # Store in raw session history BEFORE any processing
    memory.add_session_history(user_text)

    try:
        # Load long-term context
        memories = memory.recall(user_text, limit=3)
        past_msgs = [{"role": "system", "content": f"Past memory: {m['action']} -> {m['result']}"} for m in memories]
        
        # Inject dynamic short-term memory to resolve pronouns
        sys_prompt = SYSTEM_PROMPT
        act_ctx = memory.get_action_context()
        if act_ctx["last_target"] or act_ctx["last_typed_text"]:
            sys_prompt += f"\n\n[SHORT-TERM CONTEXT]\nLast Target Handled: '{act_ctx['last_target']}'\nLast Text Typed: '{act_ctx['last_typed_text']}'\nIf the user says 'click it' or 'open it', they mean the Last Target."

        system_found = False
        for m in context_messages:
            if m.get("role") == "system":
                m["content"] = sys_prompt
                system_found = True
                break
                
        if not system_found:
            context_messages = [{"role": "system", "content": sys_prompt}] + past_msgs + context_messages
            
        context_messages.append({"role": "user", "content": user_text})

        # Split compound commands (e.g. "open X and play Y")
        commands = [user_text]
        if " and " in user_text.lower() or " then " in user_text.lower():
            commands = re.split(r'\s+(?:and|then)\s+', user_text, flags=re.IGNORECASE)
            log("info", f"Splitting compound command into: {commands}")

        all_replies = []
        for cmd in commands:
            cmd = cmd.strip()
            if not cmd: continue
            
            # 🐞 BUG FIX: Capture updated context_messages so memory is preserved
            reply, context_messages = _process_single_command(cmd, context_messages)
            all_replies.append(reply)

        final_reply = " ".join(all_replies)
        return final_reply, context_messages

    except Exception as e:
        log_error("run_agent_loop", e)
        return "My brain hit an error. Check horizon.log for details.", context_messages

def _process_single_command(user_text: str, context_messages: list) -> tuple:
    """Internal helper to process a single split command."""
    try:
        # ── Step 0: Fast intent match (bypasses LLM) ────────────────────────
        fast_actions = _fast_intent(user_text)

        # ── Step 0a: Casual chat sentinel — use LLM with clean context ───────
        if fast_actions == "__CHAT__":
            chat_messages = [
                {"role": "system", "content": "You are HORIZON, an AI assistant made by Sangeeth. Reply to the user's casual message in 1-2 natural sentences. Be warm and friendly. No greetings like 'Hey Sangeeth'."},
                {"role": "user", "content": user_text}
            ]
            chat_reply = _call_model(chat_messages, max_tokens=128)
            chat_reply = sanitize_response(chat_reply) or "I'm doing great, thanks for asking!"
            context_messages.append({"role": "assistant", "content": chat_reply})
            return chat_reply, context_messages

        # ── Step 0b: Compliments / thanks ────────────────────────────────────
        if fast_actions == "__THANKS__":
            import random as _rand
            thanks_replies = [
                "Glad I could help! Let me know if there's anything else.",
                "Thanks! Always happy to help.",
                "Appreciate it! What else can I do for you?",
                "Happy to help! Just say the word.",
                "That means a lot! What's next?",
            ]
            reply = _rand.choice(thanks_replies)
            context_messages.append({"role": "assistant", "content": reply})
            return reply, context_messages

        # ── Step 0c: Goodbye ─────────────────────────────────────────────────
        if fast_actions == "__BYE__":
            reply = "Take care! Come back anytime you need help."
            context_messages.append({"role": "assistant", "content": reply})
            return reply, context_messages

        # ── Step 0d: Capabilities question ──────────────────────────────────
        if fast_actions == "__CAPABILITIES__":
            reply = (
                "I can open and close apps, search the web, answer questions, "
                "play music, check the weather, read your screen, control volume "
                "and brightness, move the cursor, type text, manage files and folders, "
                "and much more. Just tell me what you need!"
            )
            context_messages.append({"role": "assistant", "content": reply})
            return reply, context_messages

        # ── Step 0b: Internet connectivity check ─────────────────────────────
        if fast_actions == "__CONNECTED__":
            import requests as _req
            try:
                _req.get("https://www.google.com", timeout=3)
                reply = "Yes, I'm connected to the internet and fully online. I can search the web, get weather, news, and answer questions in real time."
            except Exception:
                reply = "I seem to be offline right now. Web search and live data won't work until the connection is restored."
            context_messages.append({"role": "assistant", "content": reply})
            return reply, context_messages

        if fast_actions:
            log("info", f"Fast intent matched: {fast_actions}")
            tool_results = _execute_tools(fast_actions)

            # Raw data tools — return as-is (already formatted, no LLM needed)
            raw_bypass = {"read_screen", "read_taskbar", "fetch_page"}
            is_raw = any(a.get("tool") in raw_bypass for a in fast_actions)
            if is_raw:
                raw = tool_results[0] if tool_results else "No results."
                context_messages.append({"role": "assistant", "content": raw})
                return raw, context_messages

            # Knowledge tools — summarize naturally via LLM
            knowledge_tools = {"search_and_answer", "quick_answer", "get_news", "get_weather"}
            is_knowledge = any(a.get("tool") in knowledge_tools for a in fast_actions)
            if is_knowledge:
                raw = tool_results[0] if tool_results else "No results."
                know_messages = [
                    {"role": "system", "content": KNOWLEDGE_PROMPT},
                    {"role": "user", "content": raw}
                ]
                summary = _call_model(know_messages, max_tokens=CTX_KNOWLEDGE)
                summary = sanitize_response(summary) or raw
                context_messages.append({"role": "assistant", "content": summary})
                return summary, context_messages

            final_messages = [
                {"role": "system", "content": CONFIRMATION_PROMPT},
                {"role": "user", "content": "Results: " + " | ".join(tool_results)}
            ]
            final_text = _call_model(final_messages, max_tokens=CTX_CONFIRM)
            final_text = sanitize_response(final_text)
            if not final_text:
                final_text = tool_results[-1].split(": ", 1)[-1]
            context_messages.append({"role": "assistant", "content": final_text})
            return final_text, context_messages

        # ── Step 1: Understand + Route via LLM ───────────────────────────────
        response = _call_model(context_messages, max_tokens=CTX_MAIN)
        content = response

        actions_json = _extract_json_array(content)

        # ── Step 2a: Tool-based execution path ────────────────────────────
        if actions_json:
            # Normalize hallucinated tool names before filtering
            normalized = [_normalize_action(a) for a in actions_json]
            valid_actions = [a for a in normalized if a.get("tool") in KNOWN_TOOLS]

            if not valid_actions:
                # Still all unknown after normalization — treat as conversation
                context_messages.append({"role": "assistant", "content": content})
                clean = sanitize_response(content)
                return clean or "Sure, what else can I do?", context_messages

            tool_results = _execute_tools(valid_actions)

            # Raw data tools — return as-is
            raw_bypass = {"read_screen", "read_taskbar", "fetch_page"}
            is_raw = any(a.get("tool") in raw_bypass for a in valid_actions)
            if is_raw:
                raw = tool_results[0] if tool_results else "No results."
                if ": " in raw:
                    raw = raw.split(": ", 1)[-1]
                context_messages.append({"role": "assistant", "content": raw})
                return raw, context_messages

            # Knowledge tools — summarize naturally via LLM
            knowledge_tools = {"search_and_answer", "quick_answer", "get_news", "get_weather"}
            is_knowledge = any(a.get("tool") in knowledge_tools for a in valid_actions)
            if is_knowledge:
                raw = tool_results[0] if tool_results else "No results."
                if ": " in raw:
                    raw = raw.split(": ", 1)[-1]
                know_messages = [
                    {"role": "system", "content": KNOWLEDGE_PROMPT},
                    {"role": "user", "content": raw}
                ]
                summary = _call_model(know_messages, max_tokens=CTX_KNOWLEDGE)
                summary = sanitize_response(summary) or raw
                context_messages.append({"role": "assistant", "content": summary})
                return summary, context_messages

            # ── Step 3: Confirm action result ─────────────────────────────
            final_messages = [
                {"role": "system", "content": CONFIRMATION_PROMPT},
                {"role": "user", "content": "Results: " + " | ".join(tool_results)}
            ]
            context_messages.append({"role": "assistant", "content": content})

            final_text = _call_model(final_messages, max_tokens=CTX_CONFIRM)
            final_text = sanitize_response(final_text)
            if not final_text:
                final_text = tool_results[-1].split(": ", 1)[-1]

            context_messages.append({"role": "assistant", "content": final_text})
            return final_text, context_messages

        # ── Step 2c: Pure conversational reply ────────────────────────────
        context_messages.append({"role": "assistant", "content": content})
        clean = sanitize_response(content)

        # Safety net: if LLM replied with a greeting for a non-greeting input, it's confused
        # Override with a web search instead
        greeting_hallucination = re.search(r'^\s*(hey sangeeth|hello sangeeth|hi sangeeth|hey!|hello!)', clean.lower())
        if greeting_hallucination:
            log("warning", f"LLM greeting hallucination detected for: '{user_text}' — overriding with search")
            from horizon.os_control import TOOLS_REGISTRY
            search_result = TOOLS_REGISTRY["search_and_answer"](query=user_text)
            if "No results" not in search_result and search_result:
                know_messages = [
                    {"role": "system", "content": KNOWLEDGE_PROMPT},
                    {"role": "user", "content": search_result}
                ]
                clean = _call_model(know_messages, max_tokens=CTX_KNOWLEDGE)
                clean = sanitize_response(clean) or search_result
            else:
                clean = "I'm not sure about that. Could you rephrase the question?"

        return clean or "Sure, what else can I do?", context_messages

    except Exception as e:
        log_error("_process_single_command", e)
        return "Internal processing error.", context_messages

