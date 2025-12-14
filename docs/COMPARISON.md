# Claude Code Bash Hook Comparison

**Python (Quote Escaping) vs Go (Base64 Encoding)**

> Two approaches to fixing Claude Code's bash preprocessing bugs.
>
> Tested: December 11, 2025

---

## Executive Summary

| Metric | Python | Go base64 |
|--------|:------:|:---------:|
| Approach | Selective wrapping | Wrap everything |
| Robustness to pattern changes | Requires modification | Robust |
| Hook invocation (incl. interpreter) | ~20ms | ~2ms |
| Code complexity | ~130 lines | ~75 lines |
| Escape markers | Yes | Yes |
| Debug logging | Yes | Yes |

**Bottom line:** Both hooks fix Claude Code's preprocessing bugs. Choose based on your priorities.

---

## Architectural Comparison

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           PYTHON HOOK                                       │
├─────────────────────────────────────────────────────────────────────────────┤
│  Input: echo $(date)                                                        │
│                                                                             │
│  1. Detect: Has $()? → YES                                                  │
│  2. Escape: ' → '\''                                                        │
│  3. Wrap: bash -c 'echo $(date)'                                            │
│                                                                             │
│  Philosophy: Selective wrapping based on pattern detection                  │
└─────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│                             GO HOOK (base64)                                │
├─────────────────────────────────────────────────────────────────────────────┤
│  Input: echo $(date)                                                        │
│                                                                             │
│  1. Detect: Is it empty or already wrapped? → NO                            │
│  2. Encode: base64("echo $(date)") → "ZWNobyAkKGRhdGUp"                     │
│  3. Wrap: bash -c "$(echo 'ZWNobyAkKGRhdGUp' | base64 -d)"                  │
│                                                                             │
│  Philosophy: Wrap everything, let base64 handle all edge cases              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Key Design Differences

| Aspect | Python | Go base64 |
|--------|--------|-----------|
| Trigger | Only wraps commands matching known patterns | Wraps all commands |
| Encoding | Quote escaping (`'` → `'\''`) | Base64 encoding |
| Robustness | Must be updated when new patterns found | Handles all patterns automatically |

---

## Correctness

Both hooks fix Claude Code's bash preprocessing bugs. The key difference is robustness to pattern changes:

| Aspect | Python | Go |
|--------|--------|-----|
| Approach | Selective wrapping | Wrap everything |
| New bug patterns | Requires code update | Automatically handled |
| Anthropic changes preprocessing | May need update | Robust |

The Go hook's wrap-everything strategy means it will handle any future preprocessing bugs without modification. The Python hook must be updated whenever a new problematic pattern is discovered (e.g., PR #1 added `$VAR | pipe` detection).

---

## Performance Testing

### Hook Invocation Time

The most relevant metric is total hook invocation time, including interpreter/binary startup:

| Hook | Invocation Time |
|------|-----------------|
| Python | ~20ms |
| Go | ~2ms |

---

## Summary

Both hooks solve the same problem. Key differences:

| Metric | Python | Go base64 |
|--------|:------:|:---------:|
| Approach | Selective wrapping | Wrap everything |
| Robustness to pattern changes | Requires modification | Robust |
| Hook invocation | ~20ms | ~2ms |
| Code complexity | ~130 lines | ~75 lines |
| Escape markers | Yes | Yes |
| Debug logging | Yes | Yes |

---

## References

- [Go Hook Repository](https://github.com/binaryphile/claude-code-bash-tool-hook)
- [Python Hook Repository](https://github.com/smconner/claude-code-bash-hook)
- [GitHub Issue #11225](https://github.com/anthropics/claude-code/issues/11225) - Command substitution mangled
- [GitHub Issue #11182](https://github.com/anthropics/claude-code/issues/11182) - Newlines stripped
- [GitHub Issue #8318](https://github.com/anthropics/claude-code/issues/8318) - Loop variables cleared
- [GitHub Issue #10014](https://github.com/anthropics/claude-code/issues/10014) - For-loop issues
