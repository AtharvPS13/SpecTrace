"""One streaming transport for worker, critic and local model experiments."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import random
import time

import httpx2
import openai

from .pricing import Ledger
from .streaming import DELTA_FIELDS, Reply, extra_fields, merged


class IncompleteStream(RuntimeError):
    """Provider stopped before completing the assistant turn."""


def marked(messages, claude):
    if not claude:
        return messages
    result = list(messages)
    marked_indexes = set()
    for i in [0] + list(range(len(messages) - 1, -1, -1)):
        if i in marked_indexes:
            continue
        msg = copy.deepcopy(messages[i])
        content = msg.get("content")
        if isinstance(content, str) and content:
            msg["content"] = [
                {
                    "type": "text",
                    "text": content,
                    "cache_control": {"type": "ephemeral"},
                }
            ]
        elif isinstance(content, list) and any(
            b.get("type") == "text" for b in content
        ):
            next(b for b in reversed(content) if b.get("type") == "text")[
                "cache_control"
            ] = {"type": "ephemeral"}
        else:
            continue
        result[i] = msg
        marked_indexes.add(i)
        if len(marked_indexes) == 2:
            break
    return result


def count(value):
    return min(2**53 - 1, max(0, int(value or 0)))


def input_reservation(params: dict) -> int:
    """Use a conservative text estimate and spatial admission estimate for PNGs."""
    import base64
    import math
    import struct

    size = (
        len(json.dumps(params, ensure_ascii=False).encode())
        + 2048
        + 16 * len(params["messages"])
    )
    for message in params["messages"]:
        blocks = message.get("content")
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if block.get("type") != "image_url":
                continue
            url = block["image_url"]["url"]
            prefix = "data:image/png;base64,"
            if url.startswith(prefix):
                header = base64.b64decode(url[len(prefix) : len(prefix) + 32])
                if len(header) == 24 and header[:8] == bytes.fromhex(
                    "89504e470d0a1a0a"
                ):
                    w, h = struct.unpack(">II", header[16:24])
                    size += (
                        4096 + 2048 * math.ceil(w / 512) * math.ceil(h / 512) - len(url)
                    )
    return size


class Model:
    def __init__(self, session):
        self.session = session
        self.name = os.environ["MODEL_NAME"]
        self.client = openai.AsyncOpenAI(max_retries=0, timeout=1500)
        self.budget = Ledger(self.name)
        self.trace = None
        self.latencies = []
        self.unsupported = set()
        self.claude = "claude" in self.name.lower()
        self.send_effort = (
            "gemini" in self.name.lower()
            or self.claude
            or os.getenv("LOCAL_SEND_EFFORT", "false").lower() == "true"
        )

    async def turn(
        self,
        messages: list[dict],
        tools: list[dict],
        phase: str,
        effort: str,
        deadline: float,
    ) -> dict:
        start = time.monotonic()
        if effort not in {"low", "medium", "high", "xhigh"}:
            raise ValueError("unsupported reasoning effort")
        if effort in self.unsupported:
            effort = "high"
        params = dict(
            model=self.name,
            stream=True,
            stream_options={"include_usage": True},
            messages=marked(messages, self.claude),
            tools=tools,
        )
        upper_input = input_reservation(params)
        for attempt in range(4):
            reply = Reply()
            max_out = self.budget.admit(
                upper_input, int(os.getenv("MAX_OUTPUT_TOKENS", "32000"))
            )
            if self.send_effort:
                params["reasoning_effort"] = effort
            params["max_tokens" if self.claude else "max_completion_tokens"] = max_out
            if time.monotonic() >= deadline:
                raise TimeoutError("phase deadline")
            attempt_start = time.monotonic()
            succeeded = False
            retry = False
            unknown_bill = False
            try:
                async with asyncio.timeout_at(deadline):
                    stream = await self.client.chat.completions.create(**params)
                    unknown_bill = True
                    async with stream:
                        async for chunk in stream:
                            if chunk.usage:
                                reply.usage = chunk.usage
                            if not chunk.choices:
                                continue
                            choice = chunk.choices[0]
                            if choice.finish_reason:
                                reply.finish = choice.finish_reason
                            delta = choice.delta
                            if delta is None:
                                continue
                            reply.text += delta.content or ""
                            reply.reasoning += (
                                getattr(delta, "reasoning_content", None)
                                or getattr(delta, "reasoning", None)
                                or ""
                            )
                            reply.extra = merged(
                                reply.extra, extra_fields(delta, DELTA_FIELDS)
                            )
                            for call in delta.tool_calls or []:
                                reply.add_call(call)
                if reply.finish not in {"stop", "tool_calls", "length"}:
                    raise IncompleteStream("incomplete or unsuccessful model stream")
                if reply.finish == "length" and reply.calls:
                    raise IncompleteStream("tool arguments truncated")
                self.latencies.append(time.monotonic() - start)
                message = reply.message()
                ids = [call["id"] for call in message.get("tool_calls", [])]
                if any(not i for i in ids) or len(ids) != len(set(ids)):
                    raise IncompleteStream("tool call IDs absent or duplicated")
                succeeded = True
                return message
            except openai.BadRequestError as exc:
                problem = str(exc).lower()
                if effort == "xhigh" and (
                    "effort" in problem or "thinking" in problem or "xhigh" in problem
                ):
                    self.unsupported.add(effort)
                    effort = "high"
                    await self.session.log(
                        "Endpoint rejected xhigh. Using high for subsequent xhigh requests."
                    )
                    retry = True
                else:
                    raise
            except (
                httpx2.TransportError,
                openai.APIConnectionError,
                openai.RateLimitError,
                openai.InternalServerError,
                IncompleteStream,
                TimeoutError,
            ):
                retry = True
            except openai.APIError as exc:
                if not (
                    getattr(exc, "status_code", 0) == 429
                    or (getattr(exc, "status_code", 0) or 0) >= 500
                ):
                    raise
                retry = True
            finally:
                u = reply.usage
                inp, out, cached = (
                    count(getattr(u, "prompt_tokens", 0)),
                    count(getattr(u, "completion_tokens", 0)),
                    count(
                        getattr(
                            getattr(u, "prompt_tokens_details", None),
                            "cached_tokens",
                            0,
                        )
                    ),
                )
                writes = count(getattr(u, "cache_creation_input_tokens", 0))
                estimated = u is None and unknown_bill
                # Missing provider usage is unobservable. Debit a conservative reservation locally.
                self.budget.charge(
                    phase,
                    upper_input if estimated else inp,
                    max_out if estimated else out,
                    cached,
                    writes,
                    estimated=estimated,
                )
                record = self.budget.records[-1]
                record["source"] = (
                    "reservation"
                    if estimated
                    else "provider"
                    if u is not None
                    else "unavailable"
                )
                if self.trace is not None:
                    self.trace.record(
                        phase,
                        "model",
                        "ok" if succeeded else "error",
                        elapsed=time.monotonic() - attempt_start,
                        usage=record,
                    )
                if not self.session.cancelled.is_set():
                    await self.session.usage(self.name, inp, out, min(inp, cached))
            if retry and attempt < 3:
                delay = random.uniform(0.1, 0.6) * 2**attempt
                if time.monotonic() + delay >= deadline:
                    raise TimeoutError("retry would exceed phase deadline")
                await asyncio.sleep(delay)
        raise IncompleteStream("model retry limit reached")
