#!/usr/bin/env python3
"""
Claude Code Bash Hook - Fix preprocessing bugs

A PreToolUse hook that wraps problematic bash commands in `bash -c '...'`
to bypass Claude Code's preprocessing bugs.

Fixes:
  - Command substitution $(...) - GitHub Issue #11225
  - Multi-line commands (newlines) - GitHub Issue #11182
  - Loops with pipes (for/while + |) - GitHub Issue #8318
  - For-loop variable expansion - GitHub Issue #10014

Installation:
  1. Save to ~/.claude/hooks/fix-bash-substitution.py
  2. chmod +x ~/.claude/hooks/fix-bash-substitution.py
  3. Add to ~/.claude/settings.json:
     {
       "hooks": {
         "PreToolUse": [{
           "matcher": "Bash",
           "hooks": [{"type": "command", "command": "python3 ~/.claude/hooks/fix-bash-substitution.py"}]
         }]
       }
     }
  4. Restart Claude Code session

Debug logging:
  export CLAUDE_BASH_HOOK_DEBUG=1
  # Logs to ~/.claude/logs/bash-hook.log

Escape markers (skip wrapping):
  echo $(date) # no-wrap      → command runs unwrapped
  echo $(date) # bypass-hook  → same effect
  echo $(date) # skip-hook    → same effect

Version: 8 (2025-12-14)
License: MIT
Repository: https://github.com/smconner/claude-code-bash-hook
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# ============================================================================
# Configuration
# ============================================================================

# Escape markers - commands containing these are NOT wrapped
ESCAPE_MARKERS = [
    "# no-wrap",
    "# bypass-hook",
    "# skip-hook",
]

# Debug logging - enable with CLAUDE_BASH_HOOK_DEBUG=1
DEBUG_ENABLED = os.environ.get("CLAUDE_BASH_HOOK_DEBUG", "").lower() in ("1", "true", "yes")
LOG_FILE = Path.home() / ".claude" / "logs" / "bash-hook.log"

# Secret patterns for redaction in logs
SECRET_PATTERNS = [
    (re.compile(r'(api[_-]?key|apikey)[=:\s]+["\']?([a-zA-Z0-9_-]{16,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'(token|bearer)[=:\s]+["\']?([a-zA-Z0-9_.-]{16,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'(password|passwd|pwd)[=:\s]+["\']?([^\s"\']{8,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'(secret|auth)[=:\s]+["\']?([a-zA-Z0-9_-]{16,})["\']?', re.I), r'\1=[REDACTED]'),
    (re.compile(r'sk-[a-zA-Z0-9]{20,}'), '[OPENAI_KEY_REDACTED]'),  # OpenAI API keys
    (re.compile(r'ghp_[a-zA-Z0-9]{36,}'), '[GITHUB_TOKEN_REDACTED]'),  # GitHub PATs
    (re.compile(r'gho_[a-zA-Z0-9]{36,}'), '[GITHUB_TOKEN_REDACTED]'),  # GitHub OAuth
    (re.compile(r'github_pat_[a-zA-Z0-9_]{22,}'), '[GITHUB_TOKEN_REDACTED]'),  # GitHub fine-grained
]


# ============================================================================
# Logging
# ============================================================================

def redact_secrets(message: str) -> str:
    """Redact sensitive information from log messages."""
    result = message
    for pattern, replacement in SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def log_debug(message: str) -> None:
    """Write debug message to log file if debugging is enabled."""
    if not DEBUG_ENABLED:
        return

    try:
        # Ensure log directory exists
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

        # Redact secrets and format message
        safe_message = redact_secrets(message)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        log_line = f"[{timestamp}] {safe_message}\n"

        # Append to log file
        with open(LOG_FILE, "a") as f:
            f.write(log_line)
    except Exception:
        pass  # Never let logging break the hook


# ============================================================================
# Core Logic
# ============================================================================

def has_escape_marker(command: str) -> bool:
    """Check if command contains an escape marker to skip wrapping."""
    for marker in ESCAPE_MARKERS:
        if marker in command:
            return True
    return False


def needs_wrapping(command: str) -> tuple[bool, str]:
    """Detect commands that might be mangled by preprocessing.

    Returns (should_wrap, reason) tuple.
    """
    stripped = command.strip()

    # Already wrapped - skip
    if stripped.startswith("bash -c ") or stripped.startswith("bash -c'"):
        return False, "already wrapped"

    # Has escape marker - skip
    if has_escape_marker(command):
        return False, "has escape marker"

    # 1. Command substitution $(...) outside single quotes
    in_single_quote = False
    i = 0
    while i < len(command):
        char = command[i]
        if char == "'" and (i == 0 or command[i-1] != '\\'):
            in_single_quote = not in_single_quote
        elif not in_single_quote and char == '$' and i + 1 < len(command) and command[i+1] == '(':
            return True, "has $() substitution"
        i += 1

    # 2. Multi-line commands (newlines get stripped/mangled)
    if '\n' in command:
        return True, "has newlines"

    # 3. Loops with pipes (variables silently cleared)
    if re.search(r'\b(for|while|until)\b.*\|', command):
        return True, "has loop with pipe"
    if re.search(r'\|.*\b(while|until)\b', command):
        return True, "has pipe into loop"

    return False, "no problematic patterns"


def wrap_command(command: str) -> tuple[str, bool, str]:
    """Wrap command if needed. Returns (result, was_wrapped, reason)."""
    should_wrap, reason = needs_wrapping(command)

    if not should_wrap:
        log_debug(f"SKIP ({reason}): {command[:80]}...")
        return command, False, reason

    # Escape single quotes and wrap
    escaped = command.replace("'", "'\\''")
    wrapped = f"bash -c '{escaped}'"

    log_debug(f"WRAP ({reason}): {command[:60]}... → {wrapped[:60]}...")
    return wrapped, True, reason


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    """Main entry point - reads from stdin, outputs hook response."""
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        log_debug(f"ERROR: Failed to parse JSON input: {e}")
        sys.exit(1)

    tool_name = input_data.get("tool_name", "")
    command = input_data.get("tool_input", {}).get("command", "")

    # Only process Bash tool calls with a command
    if tool_name != "Bash":
        log_debug(f"SKIP: Not a Bash tool call (tool={tool_name})")
        sys.exit(0)

    if not command:
        log_debug("SKIP: Empty command")
        sys.exit(0)

    # Process the command
    result, was_wrapped, reason = wrap_command(command)

    if not was_wrapped:
        sys.exit(0)

    # Output the hook response
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": {"command": result}
        }
    }))
    sys.exit(0)


if __name__ == "__main__":
    main()
