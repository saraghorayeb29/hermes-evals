"""Run one Hermes session on one prompt, inside the sandbox, with the Hermes interpreter.

`hermes -z` and `hermes chat -q` switch the background skill review off (a one-shot turn exits before
the review can finish). This driver uses the documented Python interface, where the review runs, and
waits for the review thread before it exits.

usage: python hermes_turn.py <work_dir> <review: on|off> <max_iterations>
The work directory holds prompt.txt. The driver writes response.txt, trace.json and turn.json there.
"""
import json
import sys
import threading
import time
from pathlib import Path

REVIEW_THREAD = "bg-review"
REVIEW_WAIT_SECONDS = 900
TOOLSETS = ["terminal", "file", "skills"]
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_tokens", "reasoning_tokens", "total_tokens",
              "api_calls", "model", "provider", "completed", "partial", "interrupted", "failed",
              "turn_exit_reason")


def tool_calls(messages: list) -> list[str]:
    """Names of the tools the agent called, in order."""
    return [call["function"]["name"] for message in messages if message.get("role") == "assistant"
            for call in message.get("tool_calls") or []]


def wait_for_review() -> float | None:
    """Join the background review thread. Returns its duration in seconds, or None when no review started."""
    threads = [thread for thread in threading.enumerate() if thread.name == REVIEW_THREAD]
    if not threads:
        return None
    started = time.monotonic()
    for thread in threads:
        thread.join(REVIEW_WAIT_SECONDS)
    return round(time.monotonic() - started, 1)


def main() -> int:
    work, review, max_iterations = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    from gateway.run import _resolve_gateway_model, _resolve_runtime_agent_kwargs
    from run_agent import AIAgent

    agent = AIAgent(model=_resolve_gateway_model(), **_resolve_runtime_agent_kwargs(), quiet_mode=True,
                    enabled_toolsets=TOOLSETS, max_iterations=max_iterations, skip_context_files=True, skip_memory=True,
                    skip_background_review=review == "off")
    started = time.monotonic()
    result = agent.run_conversation((work / "prompt.txt").read_text())
    turn_seconds = round(time.monotonic() - started, 1)
    review_seconds = wait_for_review()
    messages = result.get("messages") or []
    calls = tool_calls(messages)
    (work / "response.txt").write_text(result.get("final_response") or "")
    (work / "trace.json").write_text(json.dumps(messages, indent=1, default=str))
    record = {"usage": {key: result.get(key) for key in USAGE_KEYS},
              "tool_calls": len(calls), "skill_tool_calls": [name for name in calls if name.startswith("skill")],
              "turn_seconds": turn_seconds, "review": review, "review_started": review_seconds is not None,
              "review_seconds": review_seconds, "skill_review_interval": agent._skill_nudge_interval}
    (work / "turn.json").write_text(json.dumps(record, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
