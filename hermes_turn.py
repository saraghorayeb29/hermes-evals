"""Run one Hermes session on one prompt, inside the sandbox, with the Hermes interpreter.

`hermes -z` and `hermes chat -q` switch the background skill review off (a one-shot turn exits before
the review can finish). This driver uses the documented Python interface, where the review runs, and
waits for the review thread before it exits.

usage: python hermes_turn.py <work_dir> <review: on|off> <max_iterations> [<memory: on|off> [<channel_dir>|-]]
The work directory holds prompt.txt. The driver writes response.txt, trace.json and turn.json there.
Memory defaults to off. With a channel folder (ctsubmit study, feedback arm), the driver writes turn1.done after the
task turn, waits for the harness to write feedback.txt, and sends it as a second message in the same conversation.
In that arm the review Hermes schedules is held until the feedback turn ends and then runs once on the whole
conversation: a new turn cancels a running review, and the skill counter is reset when the first review is scheduled.
"""
import json
import sys
import threading
import time
from pathlib import Path

REVIEW_THREAD = "bg-review"
REVIEW_WAIT_SECONDS = 900
FEEDBACK_WAIT_SECONDS = 600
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


def wait_for_feedback(channel: Path) -> str | None:
    """Signal the end of the task turn, then wait for the harness to write the pass/fail feedback."""
    (channel / "turn1.done").write_text("")
    deadline = time.monotonic() + FEEDBACK_WAIT_SECONDS
    while time.monotonic() < deadline:
        if (channel / "feedback.txt").exists():
            return (channel / "feedback.txt").read_text()
        time.sleep(1)
    return None


def main() -> int:
    work, review, max_iterations = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    memory = len(sys.argv) > 4 and sys.argv[4] == "on"
    channel = Path(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] != "-" else None
    from gateway.run import _resolve_gateway_model, _resolve_runtime_agent_kwargs
    from run_agent import AIAgent

    agent = AIAgent(model=_resolve_gateway_model(), **_resolve_runtime_agent_kwargs(), quiet_mode=True,
                    enabled_toolsets=TOOLSETS + (["memory"] if memory else []), max_iterations=max_iterations,
                    skip_context_files=True, skip_memory=not memory, skip_background_review=review == "off")
    held = []
    if channel is not None and review == "on":  # record the review Hermes would spawn instead of spawning it
        agent._spawn_background_review = lambda **kwargs: held.append(kwargs)
    started = time.monotonic()
    result = agent.run_conversation((work / "prompt.txt").read_text())
    turn_seconds = round(time.monotonic() - started, 1)
    messages, feedback_usage, feedback = result.get("messages") or [], None, None
    if channel is not None and (feedback := wait_for_feedback(channel)) is not None:
        second = agent.run_conversation(feedback, conversation_history=messages)
        messages, feedback_usage = second.get("messages") or messages, {key: second.get(key) for key in USAGE_KEYS}
    if channel is not None and review == "on":
        del agent._spawn_background_review
        if held:
            agent._spawn_background_review(messages_snapshot=list(messages),
                                           review_memory=any(k.get("review_memory") for k in held),
                                           review_skills=any(k.get("review_skills") for k in held))
    review_seconds = wait_for_review()
    calls = tool_calls(messages)
    (work / "response.txt").write_text(result.get("final_response") or "")
    (work / "trace.json").write_text(json.dumps(messages, indent=1, default=str))
    record = {"usage": {key: result.get(key) for key in USAGE_KEYS},
              "tool_calls": len(calls), "skill_tool_calls": [name for name in calls if name.startswith("skill")],
              "turn_seconds": turn_seconds, "review": review, "review_started": review_seconds is not None,
              "review_seconds": review_seconds, "skill_review_interval": agent._skill_nudge_interval}
    if memory or channel is not None:
        record.update(memory=memory, feedback_usage=feedback_usage, feedback_received=feedback,
                      held_reviews=[{k: v for k, v in kw.items() if k != "messages_snapshot"} for kw in held])
    (work / "turn.json").write_text(json.dumps(record, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
