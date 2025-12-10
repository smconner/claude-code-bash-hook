# Claude Code Bash Hook

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.6+](https://img.shields.io/badge/python-3.6+-blue.svg)](https://www.python.org/downloads/)
[![Tests: 299 passing](https://img.shields.io/badge/tests-299%20passing-brightgreen.svg)](#test-results)

A PreToolUse hook that fixes Claude Code's bash preprocessing bugs by wrapping problematic commands in `bash -c '...'`.

## The Problem

Claude Code has preprocessing bugs that silently mangle bash commands:

| Bug | Example | Result |
|-----|---------|--------|
| [#11225](https://github.com/anthropics/claude-code/issues/11225) | `echo $(date)` | `$()` gets escaped/mangled |
| [#11182](https://github.com/anthropics/claude-code/issues/11182) | Multi-line commands | Newlines stripped |
| [#8318](https://github.com/anthropics/claude-code/issues/8318) | `for i in 1 2; do echo $i \| cat; done` | Loop variables cleared |
| [#10014](https://github.com/anthropics/claude-code/issues/10014) | For-loop variable expansion | Variables don't expand |

These bugs cause **silent failures** - commands appear to run but produce wrong output.

## The Solution

This hook intercepts bash commands before execution and wraps problematic ones:

```bash
# Before (broken):
result=$(echo "test" | tr a-z A-Z); echo "$result"

# After (works):
bash -c 'result=$(echo "test" | tr a-z A-Z); echo "$result"'
```

**Key features:**
- **Selective wrapping** - Only wraps commands that need it (not every command)
- **Continuation repair** - Fixes broken multi-line commands (adds missing `\` backslashes)
- **Zero token overhead** - Hooks run externally, don't consume context
- **299 tests passing** - Comprehensive test suite

## Installation

### 1. Download the hook

```bash
mkdir -p ~/.claude/hooks
curl -o ~/.claude/hooks/fix-bash-substitution.py \
  https://raw.githubusercontent.com/YOUR_USERNAME/claude-code-bash-hook/main/fix-bash-substitution.py
chmod +x ~/.claude/hooks/fix-bash-substitution.py
```

### 2. Configure Claude Code

Add to `~/.claude/settings.json` (create if doesn't exist):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python3 ~/.claude/hooks/fix-bash-substitution.py"
          }
        ]
      }
    ]
  }
}
```

Or use the `/hooks` command in Claude Code to add it interactively.

### 3. Restart Claude Code

```bash
# Exit and restart your Claude Code session
```

## How It Works

### Detection Logic

The hook wraps commands that match ANY of these patterns:

1. **Command substitution** `$(...)` outside single quotes
2. **Newlines** in the command (multi-line)
3. **Loops with pipes** (`for/while/until ... |`)

```python
def needs_wrapping(command):
    # 1. Has $(...) outside single quotes?
    # 2. Has newlines?
    # 3. Has loop with pipe?
    return any_match
```

### Wrapping Process

```
Input:  for i in 1 2 3; do echo $i | cat; done
         │
         ▼
┌─────────────────────────────────┐
│ 1. Detect: loop + pipe → WRAP  │
│ 2. Fix continuations (if any)  │
│ 3. Escape quotes: ' → '\''     │
│ 4. Wrap in bash -c '...'       │
└─────────────────────────────────┘
         │
         ▼
Output: bash -c 'for i in 1 2 3; do echo $i | cat; done'
```

### Continuation Repair (Unique Feature)

When Claude generates multi-line commands, preprocessing can strip the `\` backslashes:

```bash
# Claude generates:
curl https://api.example.com \
    -H 'Authorization: Bearer token' \
    -d '{"key": "value"}'

# After preprocessing (BROKEN):
curl https://api.example.com
    -H 'Authorization: Bearer token'
    -d '{"key": "value"}'

# This hook REPAIRS it:
curl https://api.example.com \
    -H 'Authorization: Bearer token' \
    -d '{"key": "value"}'
```

## Test Results

```
╔════════════════════════════════════════════════════════════════╗
║                      TEST SUMMARY                              ║
╠════════════════════════════════════════════════════════════════╣
║  Test Suite                    │ Pass   │ Total  │ Rate       ║
╠────────────────────────────────┼────────┼────────┼────────────╣
║  Core patterns (JSON)          │   26   │   26   │ 100%       ║
║  Execution tests               │   34   │   34   │ 100%       ║
║  Edge cases                    │   29   │   29   │ 100%       ║
║  Adversarial/security          │   60   │   60   │ 100%       ║
║  Comprehensive                 │  150   │  150   │ 100%       ║
╠────────────────────────────────┼────────┼────────┼────────────╣
║  TOTAL                         │  299   │  299   │ 100%       ║
╚════════════════════════════════╧════════╧════════╧════════════╝
```

### Running Tests

```bash
# Run all tests
python3 tests/run_all_tests.py

# Run specific test suite
python3 tests/test_execution.py
python3 tests/test_edge_cases.py
python3 tests/test_adversarial.py
```

## Comparison with Alternatives

See [docs/COMPARISON.md](docs/COMPARISON.md) for a detailed comparison with [binaryphile's Go hook](https://github.com/binaryphile/claude-code-bash-tool-hook).

**TL;DR:**

| Metric | This Hook (Python) | Go Hook (base64) |
|--------|:------------------:|:----------------:|
| Correctness | **100%** | 97% |
| Execution overhead | **+0.2ms** | +2.4ms |
| Character overhead | **+50 chars** | +550 chars |
| Wrapping speed | 86.9 µs | **7.0 µs** |
| Continuation repair | **Yes** | No |

## Troubleshooting

### Hook not running?

1. Check the path in `settings.json` matches your actual file location
2. Ensure the file is executable: `chmod +x ~/.claude/hooks/fix-bash-substitution.py`
3. Verify Python 3 is available: `python3 --version`

### Commands still failing?

The hook only wraps commands matching specific patterns. If a command fails:

1. Check if it matches a pattern (has `$()`, newlines, or loop+pipe)
2. You can force wrapping by adding a newline: `echo $(date)\n`
3. Or wrap manually: `bash -c 'your command here'`

### Debug mode

Add logging to see what the hook is doing:

```python
# At the top of fix-bash-substitution.py, add:
import logging
logging.basicConfig(filename='/tmp/bash-hook.log', level=logging.DEBUG)

# Then in needs_wrapping(), add:
logging.debug(f"Checking: {command[:50]}...")
logging.debug(f"Result: {result}")
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Add tests for your changes
4. Ensure all tests pass: `python3 tests/run_all_tests.py`
5. Submit a pull request

## License

MIT License - see [LICENSE](LICENSE)

## Acknowledgments

- Inspired by [binaryphile's Go implementation](https://github.com/binaryphile/claude-code-bash-tool-hook)
- Thanks to everyone who reported bugs on the Claude Code GitHub issues

## Related Issues

- [#11225](https://github.com/anthropics/claude-code/issues/11225) - Command substitution mangled
- [#11182](https://github.com/anthropics/claude-code/issues/11182) - Newlines stripped
- [#8318](https://github.com/anthropics/claude-code/issues/8318) - Loop variables cleared
- [#10014](https://github.com/anthropics/claude-code/issues/10014) - For-loop issues
