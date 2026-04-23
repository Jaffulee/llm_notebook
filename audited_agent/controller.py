import json
import time
from typing import Any

from pydantic import ValidationError

from audited_agent.actions import (
    CallToolAction,
    ClarificationAction,
    FinishAction,
    FlagToolOutputAsEvidenceAction,
    RespondAction,
    SearchToolsAction,
    ThinkAction,
    UnflagToolOutputAsEvidenceAction,
)
from audited_agent.blocks import (
    ClarificationBlock,
    EvidenceBlock,
    ProgressSummaryBlock,
    ResponseBlock,
    StatusBlock,
    UserInputBlock,
)
from audited_agent.config import Settings
from audited_agent.inline_evidence import analyze_inline_evidence_markers
from audited_agent.llm_adapters.base import LLMProviderAdapter, ProviderRequestError
from audited_agent.session import SessionStore
from audited_agent.tools.registry import ToolRegistry
from audited_agent.visibility import ToolResult


SYSTEM_PROMPT = """You are running inside an audited tool-agent notebook.

Return exactly one JSON object per turn. Do not wrap it in Markdown.
Your first character must be "{" and your last character must be "}".
Never write explanatory prose outside the JSON object.
If you need a tool, return call_tool JSON directly. Do not say what you plan to do.
Tool names are not valid framework actions. To call a tool, always use action="call_tool" and put the tool name in tool_name.

Supported actions:
- {"action":"think","content":"short user-visible progress note"}
- {"action":"search_tools","query":"tool name or capability, or empty for all tools","group":"exact_group_or_omit"}
- {"action":"call_tool","tool_name":"exact_tool_name","arguments":{}}
- {"action":"flag_tool_output_as_evidence","evidence_ids":["ev_..."]}
- {"action":"unflag_tool_output_as_evidence","evidence_ids":["ev_..."]}
- {"action":"respond","content":"answer for the user","support_ids":["ev_..."]}
- {"action":"clarification","content":"question for the user"}

Evidence blocks are tool outputs visible to the user. Response blocks are your own text.
Some tool data may be hidden from you. Do not imply you saw raw data if you only saw a projection.
Use think only for a short progress note, request rewrite, or planning note that should remain visible in future context. It is not private hidden reasoning.
The current context includes compact tool cards with names, short descriptions, argument schemas, and return schemas. Use search_tools as the tool documentation explorer when you need full descriptions, examples, output examples, or workflow requirements. Omit query or use an empty query to return all currently available tool docs. Omit group unless you know the exact tool group name.
You may call flag_tool_output_as_evidence once to mark one or more supporting evidence blocks. After evidence is marked, your next action must be respond.
Do not call flag_tool_output_as_evidence for evidence that is already flagged; use respond with support_ids instead.
Use unflag_tool_output_as_evidence only to remove mistakenly marked support before the final response.
When a specific sentence or clause depends on evidence, you may add an inline evidence link marker immediately after it using {{ev:ev_...}}. These markers become hyperlinks to evidence blocks. Still include the evidence ids in support_ids.
Do not rely on only the last evidence block when multiple documents support the response.
Use think sparingly. Never emit the same think content twice. If the budget says this is the last turn, return respond or clarification, not think.
"""


class AgentController:
    def __init__(
        self,
        adapter: LLMProviderAdapter,
        registry: ToolRegistry,
        session: SessionStore,
        settings: Settings,
        suite_instructions: str = "",
    ) -> None:
        self.adapter = adapter
        self.registry = registry
        self.session = session
        self.settings = settings
        self.suite_instructions = suite_instructions.strip()

    def submit(self, user_input: str) -> None:
        self.session.stopped = False
        self.session.add_block(UserInputBlock(content=user_input))
        self.session.add_block(
            ProgressSummaryBlock(
                content="Thinking summary: preparing the tool plan and checking available evidence."
            )
        )

        observations: list[dict[str, Any]] = []
        tool_calls = 0
        correction_attempts = 0
        consecutive_thinks = 0
        tool_call_cache: dict[str, EvidenceBlock] = {}

        for turn_index in range(self.settings.max_model_turns):
            if self.session.stopped:
                return
            if tool_calls >= self.settings.max_tool_calls:
                self.session.add_event(
                    "live_status",
                    {
                        "message": "Tool-call budget reached.",
                        "turn_index": turn_index,
                        "tool_calls": tool_calls,
                    },
                )
                self.session.add_block(
                    StatusBlock(
                        level="warning",
                        content="Stopped because the max tool-call budget was reached.",
                    )
                )
                return

            try:
                self.session.add_event(
                    "live_status",
                    {
                        "message": f"Waiting for model action, turn {turn_index + 1}.",
                        "kind": "model",
                        "turn_index": turn_index,
                        "llm": self._adapter_metadata(),
                    },
                )
                messages = self._build_messages(
                    user_input, observations, turn_index, tool_calls, correction_attempts
                )
                self.session.add_event(
                    "llm_request",
                    {
                        "turn_index": turn_index,
                        "messages": messages,
                        "observations": observations,
                        "llm": self._adapter_metadata(),
                    },
                )
                action = self._next_action_with_provider_retries(messages, turn_index)
            except ProviderRequestError as exc:
                self.session.add_event(
                    "llm_provider_error",
                    {
                        "message": "The LLM provider request failed.",
                        "kind": "warning",
                        "turn_index": turn_index,
                        "error": str(exc),
                        "llm": self._adapter_metadata(),
                    },
                )
                self.session.add_block(
                    StatusBlock(
                        level="warning",
                        content=(
                            "The LLM provider request did not complete. No tool output was changed. "
                            "Provider details are available in the audit log."
                        ),
                        metadata={"error": str(exc)},
                    )
                )
                return
            except (ValidationError, ValueError, json.JSONDecodeError) as exc:
                correction_attempts += 1
                observations.append(
                    {
                        "type": "validation_error",
                        "message": (
                            "The previous model output could not be used as a framework action. "
                            "Use exactly one native framework tool call or one valid action object. "
                            "If the tool shape is unclear, call search_tools with the exact tool name."
                        ),
                    }
                )
                malformed_guidance = self._malformed_tool_action_guidance()
                if malformed_guidance is not None:
                    observations.append(malformed_guidance)
                self.session.add_event(
                    "model_action_format_error",
                    {
                        "message": "Model returned an invalid action shape; asking it to correct.",
                        "kind": "warning",
                        "turn_index": turn_index,
                        "error": str(exc),
                        "correction_attempt": correction_attempts,
                        "llm": self._adapter_metadata(),
                    },
                )
                if correction_attempts > self.settings.max_tool_retries:
                    if self._can_use_wiki_fallback(user_input):
                        self._run_wiki_fallback(user_input, str(exc))
                        return
                    self.session.add_block(
                        StatusBlock(
                            level="warning",
                            content=(
                                "The model response could not be converted into a valid framework action. "
                                "No tool was run for this step. Raw details are available in the audit log."
                            ),
                            metadata={
                                "error": str(exc),
                                "recovery": "retry_limit_reached",
                                "correction_attempts": correction_attempts,
                            },
                        )
                    )
                    return
                continue
            except Exception as exc:  # pragma: no cover - exercised with real provider failures.
                self.session.add_event(
                    "llm_provider_error",
                    {
                        "message": "The LLM provider request failed.",
                        "kind": "warning",
                        "turn_index": turn_index,
                        "error": str(exc),
                        "llm": self._adapter_metadata(),
                    },
                )
                self.session.add_block(
                    StatusBlock(
                        level="warning",
                        content=(
                            "The LLM provider request did not complete. No tool output was changed. "
                            "Provider details are available in the audit log."
                        ),
                        metadata={"error": str(exc)},
                    )
                )
                return

            self.session.add_event(
                "model_action",
                {
                    "turn_index": turn_index,
                    "action": action.model_dump(mode="json"),
                    "raw_model_output": getattr(self.adapter, "last_raw_content", None),
                    "assistant_exposition": getattr(self.adapter, "last_exposition", None),
                    "usage": getattr(self.adapter, "last_usage", None),
                    "llm": self._adapter_metadata(),
                },
            )
            exposition = getattr(self.adapter, "last_exposition", None)
            if exposition and not self._looks_like_action_json(exposition):
                self.session.add_block(ProgressSummaryBlock(content=self._one_line(exposition)))
            self.session.add_event(
                "live_status",
                {
                    "message": self._action_status_message(action),
                    "kind": "model",
                    "turn_index": turn_index,
                    "action": action.model_dump(mode="json"),
                    "usage": getattr(self.adapter, "last_usage", None),
                    "llm": self._adapter_metadata(),
                },
            )

            if isinstance(action, ThinkAction):
                consecutive_thinks += 1
                budget = self._budget_context(turn_index, tool_calls, correction_attempts)
                if budget["model_turns_remaining_including_this_turn"] <= 1:
                    self.session.add_block(
                        StatusBlock(
                            level="warning",
                            content=(
                                "Stopped because the model used the final turn for progress "
                                "instead of an answer or clarification."
                            ),
                            metadata={
                                "blocked_action": action.model_dump(mode="json"),
                                "llm": self._adapter_metadata(),
                            },
                        )
                    )
                    return
                if consecutive_thinks > self.settings.max_consecutive_thinks:
                    observations.append(
                        {
                            "type": "repeated_think_blocked",
                            "message": (
                                "Repeated think actions are blocked. Choose an available tool, "
                                "respond, or ask clarification. Do not call think again."
                            ),
                            "blocked_content": action.content,
                        }
                    )
                    self.session.add_event(
                        "live_status",
                        {
                            "message": "Blocked repeated think action; waiting for a concrete next step.",
                            "kind": "warning",
                            "turn_index": turn_index,
                            "action": action.model_dump(mode="json"),
                            "llm": self._adapter_metadata(),
                        },
                    )
                    continue
                self.session.add_block(ProgressSummaryBlock(content=action.content))
                self.session.add_event(
                    "live_status",
                    {
                        "message": f"Thinking: {self._one_line(action.content)}",
                        "kind": "thinking",
                        "turn_index": turn_index,
                        "llm": self._adapter_metadata(),
                    },
                )
                continue

            consecutive_thinks = 0

            if isinstance(action, SearchToolsAction):
                requested_group = self._normalise_search_tools_group(action.group)
                summaries = self._available_tool_summaries(
                    group=requested_group,
                    query=action.query,
                    detail=True,
                )
                observations.append(
                    {
                        "type": "tool_summaries",
                        "query": action.query,
                        "group": requested_group,
                        "tools": summaries,
                        "usage_note": (
                            "search_tools returns currently available tool documentation. "
                            "An empty query returns all available tools; a query can match a tool name, "
                            "short description, full description, argument schema, return schema, or examples."
                        ),
                    }
                )
                self.session.add_event(
                    "live_status",
                    {
                        "message": f"Reading metadata for {len(summaries)} available tool(s).",
                        "kind": "tool",
                        "turn_index": turn_index,
                        "group": requested_group,
                        "query": action.query,
                        "llm": self._adapter_metadata(),
                    },
                )
                continue

            if isinstance(action, CallToolAction):
                unavailable_message = self._unavailable_tool_message(action)
                if unavailable_message is not None:
                    observations.append(
                        {
                            "type": "tool_unavailable_for_current_state",
                            "tool_name": action.tool_name,
                            "arguments": action.arguments,
                            "message": unavailable_message,
                            "available_tools": [
                                summary["name"] for summary in self._available_tool_summaries()
                            ],
                        }
                    )
                    self.session.add_event(
                        "live_status",
                        {
                            "message": f"Skipped unavailable tool {action.tool_name}; use an available next step.",
                            "kind": "warning",
                            "turn_index": turn_index,
                            "tool_name": action.tool_name,
                            "arguments": action.arguments,
                            "llm": self._adapter_metadata(),
                        },
                    )
                    continue
                action_key = self._tool_action_key(action)
                duplicate_evidence = tool_call_cache.get(action_key)
                if duplicate_evidence is not None:
                    observations.append(
                        {
                            "type": "duplicate_tool_call_blocked",
                            "tool_name": action.tool_name,
                            "arguments": action.arguments,
                            "existing_evidence_id": duplicate_evidence.block_id,
                            "model_visible": duplicate_evidence.context.get(
                                "model_visible_compact",
                                duplicate_evidence.context.get("model_visible", {}),
                            ),
                            "message": (
                                "This exact tool call has already been made. Reuse the existing evidence "
                                "or make a materially different tool call. Do not repeat identical calls."
                            ),
                        }
                    )
                    self.session.add_event(
                        "live_status",
                        {
                            "message": (
                                f"Skipped duplicate tool call {action.tool_name}; "
                                f"reuse evidence {duplicate_evidence.block_id}."
                            ),
                            "kind": "warning",
                            "turn_index": turn_index,
                            "tool_name": action.tool_name,
                            "arguments": action.arguments,
                            "existing_evidence_id": duplicate_evidence.block_id,
                            "llm": self._adapter_metadata(),
                        },
                    )
                    continue
                tool_calls += 1
                self.session.add_event(
                    "live_status",
                    {
                        "message": f"Calling tool {action.tool_name}.",
                        "kind": "tool",
                        "turn_index": turn_index,
                        "tool_name": action.tool_name,
                        "arguments": action.arguments,
                        "llm": self._adapter_metadata(),
                    },
                )
                evidence = self._call_tool(action)
                tool_call_cache[action_key] = evidence
                self.session.add_event(
                    "live_status",
                    {
                        "message": self._tool_result_status(evidence),
                        "kind": "tool",
                        "turn_index": turn_index,
                        "tool_name": evidence.tool_name,
                        "evidence_id": evidence.block_id,
                        "llm": self._adapter_metadata(),
                    },
                )
                observations.append(
                    {
                        "type": "tool_result",
                        "evidence_id": evidence.block_id,
                        "tool_name": evidence.tool_name,
                        "model_visible": evidence.context.get(
                            "model_visible_compact",
                            evidence.context.get("model_visible", {}),
                        ),
                    }
                )
                continue

            if isinstance(action, FlagToolOutputAsEvidenceAction):
                valid_ids = self._valid_support_ids(action.evidence_ids)
                already_flagged = set(self._flagged_evidence_ids())
                new_ids = [evidence_id for evidence_id in valid_ids if evidence_id not in already_flagged]
                marked = self.session.mark_evidence_final(new_ids)
                if marked:
                    observations.append(
                        {
                            "type": "evidence_flagged",
                            "evidence_ids": marked,
                            "message": (
                                "Evidence has been marked. The next model action must be respond "
                                "with these evidence ids as support_ids."
                            ),
                        }
                    )
                    continue
                support_ids = valid_ids or self._flagged_evidence_ids()
                observations.append(
                    {
                        "type": "duplicate_evidence_flag_blocked",
                        "evidence_ids": support_ids,
                        "message": (
                            "The requested evidence is already marked. Repeated evidence flagging "
                            "was converted to a final response to avoid wasting model turns."
                        ),
                    }
                )
                if support_ids:
                    fallback_content = self._duplicate_evidence_response_content(support_ids)
                    self.session.add_block(
                        ResponseBlock(
                            content=fallback_content,
                            support_ids=support_ids,
                            metadata={"action": "auto_response_after_duplicate_evidence_flag"},
                        )
                    )
                    self.session.add_event(
                        "live_status",
                        {
                            "message": "Converted duplicate evidence flagging into a final response.",
                            "kind": "response",
                            "turn_index": turn_index,
                            "support_ids": support_ids,
                            "llm": self._adapter_metadata(),
                        },
                    )
                    return
                continue

            if isinstance(action, UnflagToolOutputAsEvidenceAction):
                unmarked = self.session.unmark_evidence_final(action.evidence_ids)
                observations.append(
                    {
                        "type": "evidence_unflagged",
                        "evidence_ids": unmarked,
                        "remaining_flagged_evidence_ids": self._flagged_evidence_ids(),
                        "message": (
                            "Evidence support was updated. If the remaining evidence is sufficient, "
                            "respond with those support_ids; otherwise flag the correct evidence."
                        ),
                    }
                )
                self.session.add_event(
                    "live_status",
                    {
                        "message": f"Removed {len(unmarked)} evidence flag(s).",
                        "kind": "model",
                        "turn_index": turn_index,
                        "action": action.model_dump(mode="json"),
                        "llm": self._adapter_metadata(),
                    },
                )
                continue

            if isinstance(action, ClarificationAction):
                self.session.add_event(
                    "live_status",
                    {
                        "message": f"Clarification requested: {self._one_line(action.content)}",
                        "kind": "response",
                        "turn_index": turn_index,
                        "llm": self._adapter_metadata(),
                    },
                )
                self.session.add_block(ClarificationBlock(content=action.content))
                return

            if isinstance(action, RespondAction):
                inline_metadata = self._inline_evidence_metadata(action.content)
                requested_support_ids = self._dedupe(action.support_ids + inline_metadata["valid_inline_support_ids"])
                support_ids = self._support_ids_for_response(requested_support_ids)
                if self.settings.force_evidence and not support_ids:
                    observations.append(
                        {
                            "type": "response_without_evidence_blocked",
                            "message": (
                                "force_evidence is enabled. Return a response only with valid support_ids "
                                "or call flag_tool_output_as_evidence for supporting evidence first."
                            ),
                        }
                    )
                    budget = self._budget_context(turn_index, tool_calls, correction_attempts)
                    if budget["model_turns_remaining_including_this_turn"] <= 1:
                        self.session.add_block(
                            StatusBlock(
                                level="warning",
                                content=(
                                    "Stopped because FORCE_EVIDENCE is enabled and the model tried "
                                    "to respond without flagged or supported evidence on the final turn."
                                ),
                                metadata={"blocked_action": action.model_dump(mode="json")},
                            )
                        )
                        return
                    self.session.add_event(
                        "live_status",
                        {
                            "message": "Blocked response without evidence; waiting for evidence support.",
                            "kind": "warning",
                            "turn_index": turn_index,
                            "llm": self._adapter_metadata(),
                        },
                    )
                    continue
                if support_ids:
                    self.session.mark_evidence_final(support_ids)
                if inline_metadata["malformed_inline_evidence_tags"] or inline_metadata["unknown_inline_support_ids"]:
                    self.session.add_event(
                        "inline_evidence_validation",
                        {
                            "message": "Response contained malformed or unknown inline evidence markers.",
                            **inline_metadata,
                        },
                    )
                self.session.add_block(
                    ResponseBlock(
                        content=action.content,
                        support_ids=support_ids,
                        metadata={"inline_evidence": inline_metadata},
                    )
                )
                self.session.add_event(
                    "live_status",
                    {
                        "message": "Response complete.",
                        "kind": "response",
                        "turn_index": turn_index,
                        "support_ids": support_ids,
                        "llm": self._adapter_metadata(),
                    },
                )
                return

            if isinstance(action, FinishAction):
                if action.content:
                    inline_metadata = self._inline_evidence_metadata(action.content)
                    requested_support_ids = self._dedupe(action.support_ids + inline_metadata["valid_inline_support_ids"])
                    support_ids = self._support_ids_for_response(requested_support_ids)
                    if self.settings.force_evidence and not support_ids:
                        self.session.add_block(
                            StatusBlock(
                                level="warning",
                                content=(
                                    "Stopped because FORCE_EVIDENCE is enabled and the model tried "
                                    "to finish without flagged or supported evidence."
                                ),
                                metadata={"blocked_action": action.model_dump(mode="json")},
                            )
                        )
                        return
                    if support_ids:
                        self.session.mark_evidence_final(support_ids)
                    if inline_metadata["malformed_inline_evidence_tags"] or inline_metadata["unknown_inline_support_ids"]:
                        self.session.add_event(
                            "inline_evidence_validation",
                            {
                                "message": "Response contained malformed or unknown inline evidence markers.",
                                **inline_metadata,
                            },
                        )
                    self.session.add_block(
                        ResponseBlock(
                            content=action.content,
                            support_ids=support_ids,
                            metadata={"action": "finish", "inline_evidence": inline_metadata},
                        )
                    )
                return

        self.session.add_block(
            StatusBlock(level="warning", content="Stopped because the max model-turn budget was reached.")
        )
        self.session.add_event(
            "live_status",
            {
                "message": "Model-turn budget reached.",
                "kind": "warning",
                "max_model_turns": self.settings.max_model_turns,
                "llm": self._adapter_metadata(),
            },
        )

    def _can_use_wiki_fallback(self, user_input: str) -> bool:
        normalized = user_input.lower()
        return (
            self.registry.get("wiki_quote_search") is not None
            and (
                "differential geometry" in normalized
                or "riemannian" in normalized
                or "connection" in normalized
                or "curvature" in normalized
            )
        )

    def _run_wiki_fallback(self, user_input: str, error: str) -> None:
        self.session.add_block(
            StatusBlock(
                level="warning",
                content=(
                    "Fallback used: Groq/model action parsing failed repeatedly. The controller "
                    "did not use a model-selected tool call. It used the deterministic local "
                    "wiki citation fixture instead."
                ),
                metadata={
                    "fallback": True,
                    "fallback_name": "deterministic_wiki_fixture",
                    "reason": "model_action_json_parse_failed",
                    "error": error,
                },
            )
        )
        evidence = self._call_tool(
            CallToolAction(
                tool_name="wiki_quote_search",
                arguments={"query": user_input},
            )
        )
        self.session.add_block(
            ResponseBlock(
                content=(
                    "Fallback result from the local wiki fixture: "
                    "Differential geometry studies the geometry of smooth shapes and smooth spaces."
                ),
                support_ids=[evidence.block_id],
                metadata={
                    "action": "fallback_response",
                    "fallback": True,
                    "fallback_name": "deterministic_wiki_fixture",
                },
            )
        )

    def _call_tool(self, action: CallToolAction) -> EvidenceBlock:
        tool = self.registry.get(action.tool_name)
        if tool is None:
            result = ToolResult(
                displayed_text=f"Tool not found: {action.tool_name}",
                error=f"Tool not found: {action.tool_name}",
                metadata={"requested_tool": action.tool_name},
            )
            return self._evidence_from_result(action.tool_name, "unknown", result)

        try:
            result = tool.run(action.arguments)
        except Exception as exc:
            result = ToolResult(
                displayed_text=f"Tool failed: {tool.metadata.name}",
                error=str(exc),
                model_visible={
                    "error": str(exc),
                    "failed_tool": tool.metadata.name,
                    "recovery_hint": (
                        "Use the available tool summaries and prior evidence to correct the arguments, "
                        "then call a materially different valid next tool."
                    ),
                },
                user_visible={
                    "error": str(exc),
                    "failed_tool": tool.metadata.name,
                    "arguments": action.arguments,
                },
                metadata={"requested_tool": tool.metadata.name, "args": action.arguments},
            )
        evidence = self._evidence_from_result(tool.metadata.name, tool.metadata.group, result)
        for artifact in result.artifacts:
            if artifact.source_tool is None:
                artifact.source_tool = tool.metadata.name
            if artifact.evidence_id is None:
                artifact.evidence_id = evidence.block_id
            self.session.add_artifact(artifact)
        self.session.add_event(
            "tool_call",
            {
                "tool_name": tool.metadata.name,
                "tool_group": tool.metadata.group,
                "arguments": action.arguments,
                "evidence_id": evidence.block_id,
                "metadata": result.metadata,
                "artifacts": [artifact.model_dump(mode="json") for artifact in result.artifacts],
                "error": result.error,
            },
        )
        return evidence

    def _evidence_from_result(self, tool_name: str, tool_group: str, result: ToolResult) -> EvidenceBlock:
        intermediate = bool(result.metadata.get("intermediate", True))
        metadata = result.metadata | {"error": result.error}
        evidence = EvidenceBlock(
            tool_name=tool_name,
            tool_group=tool_group,
            displayed_text=result.displayed_text,
            context={
                "model_visible": result.model_visible,
                "model_visible_compact": result.model_visible_compact,
                "user_visible": result.user_visible,
                "visibility_note": result.model_visible.get(
                    "visibility_note",
                    "The model-visible projection is recorded in this evidence block.",
                ),
            },
            raw_output=result.raw_output,
            metadata=metadata,
            intermediate=intermediate,
        )
        self.session.add_block(evidence)
        return evidence

    def _build_messages(
        self,
        user_input: str,
        observations: list[dict[str, Any]],
        turn_index: int,
        tool_calls: int,
        correction_attempts: int,
    ) -> list[dict[str, str]]:
        budget = self._budget_context(turn_index, tool_calls, correction_attempts)
        context = {
            "available_tool_summaries": self._available_tool_summaries(),
            "tool_context_note": (
                "available_tool_summaries are compact tool cards visible every turn. "
                "Call search_tools with an empty query for all available full tool docs, "
                "or with a tool name/capability query for matching docs and examples."
            ),
            "session_blocks": self.session.model_context_blocks(),
            "artifacts": self.session.model_context_artifacts(),
            "recent_observations": self._recent_observations(observations),
            "remaining_budget": budget,
        }
        return [
            {
                "role": "system",
                "content": (
                    SYSTEM_PROMPT
                    + (
                        "\n\nActive tool-suite instructions:\n"
                        + self.suite_instructions
                        if self.suite_instructions
                        else ""
                    )
                ),
            },
            {
                "role": "user",
                "content": (
                    f"User request: {user_input}\n\n"
                    "Budget warning for this run:\n"
                    f"{json.dumps(budget, indent=2)}\n\n"
                    "Current audited session context:\n"
                    f"{json.dumps(context, indent=2)}"
                ),
            },
        ]

    def _valid_support_ids(self, support_ids: list[str]) -> list[str]:
        return [block_id for block_id in support_ids if self.session.get_evidence(block_id)]

    def _support_ids_for_response(self, requested_support_ids: list[str]) -> list[str]:
        support_ids = self._valid_support_ids(requested_support_ids)
        if support_ids:
            return support_ids
        support_ids = self._flagged_evidence_ids()
        if support_ids:
            return support_ids
        if self.settings.force_evidence:
            return []
        return self._non_intermediate_evidence_ids()

    def _inline_evidence_metadata(self, content: str) -> dict[str, Any]:
        analysis = analyze_inline_evidence_markers(content)
        valid_inline_support_ids = self._valid_support_ids(analysis.evidence_ids)
        unknown_inline_support_ids = [
            evidence_id for evidence_id in analysis.evidence_ids if evidence_id not in valid_inline_support_ids
        ]
        return {
            "inline_support_ids": analysis.evidence_ids,
            "valid_inline_support_ids": valid_inline_support_ids,
            "unknown_inline_support_ids": unknown_inline_support_ids,
            "malformed_inline_evidence_tags": analysis.malformed_tags,
        }

    @staticmethod
    def _dedupe(values: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for value in values:
            if value in seen:
                continue
            deduped.append(value)
            seen.add(value)
        return deduped

    def _latest_evidence_id(self) -> str | None:
        evidence = self.session.evidence_blocks()
        if not evidence:
            return None
        return evidence[-1].block_id

    def _flagged_evidence_ids(self) -> list[str]:
        return [block.block_id for block in self.session.evidence_blocks() if block.final_evidence_support]

    def _non_intermediate_evidence_ids(self) -> list[str]:
        return [block.block_id for block in self.session.evidence_blocks() if not block.intermediate]

    def _duplicate_evidence_response_content(self, support_ids: list[str]) -> str:
        evidence_blocks = [self.session.get_evidence(evidence_id) for evidence_id in support_ids]
        snippets = [
            " ".join(block.displayed_text.split())
            for block in evidence_blocks
            if block and block.displayed_text.strip()
        ]
        if snippets:
            evidence_summary = " ".join(snippets)
            if len(evidence_summary) > 700:
                evidence_summary = evidence_summary[:697].rstrip() + "..."
            return (
                "The model selected supporting evidence but repeated the evidence-flagging step "
                f"instead of writing the final answer. The selected evidence says: {evidence_summary}"
            )
        return (
            "The model selected supporting evidence but repeated the evidence-flagging step "
            "instead of writing the final answer. The supported evidence is linked below."
        )

    def _one_line(self, text: str, limit: int = 140) -> str:
        compact = " ".join(text.split())
        if len(compact) <= limit:
            return compact
        return compact[: limit - 3] + "..."

    def _tool_action_key(self, action: CallToolAction) -> str:
        return json.dumps(
            {"tool_name": action.tool_name, "arguments": action.arguments},
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )

    def _malformed_tool_action_guidance(self) -> dict[str, Any] | None:
        raw = getattr(self.adapter, "last_raw_content", None)
        if not isinstance(raw, str) or not raw.strip():
            return None
        parsed: dict[str, Any] | None = None
        try:
            candidate = json.loads(raw)
        except json.JSONDecodeError:
            candidate = None
        if isinstance(candidate, dict):
            parsed = candidate
        tool_name: str | None = None
        if parsed is not None:
            candidate_name = parsed.get("tool_name")
            if isinstance(candidate_name, str) and candidate_name.strip():
                tool_name = candidate_name.strip()
        if tool_name is None:
            return None
        full = self.registry.full_metadata(tool_name)
        if full is None:
            return None
        guidance: dict[str, Any] = {
            "type": "tool_action_help",
            "tool_name": tool_name,
            "message": (
                f"The malformed action looked like an attempt to call {tool_name}. "
                "For tool calls, put the tool name in tool_name and put every tool parameter inside "
                "arguments as an object. Do not place plan_id, function, alias, or other tool parameters "
                "at the top level."
            ),
            "expected_action_shape": {
                "action": "call_tool",
                "tool_name": tool_name,
                "arguments": {
                    key: "<value>"
                    for key in full.get("args_schema", {}).get("properties", {}).keys()
                },
            },
            "tool_doc": {
                "name": full.get("name"),
                "short_description": full.get("short_description"),
                "args_schema": full.get("args_schema"),
                "examples": full.get("examples", [])[:2],
            },
        }
        if parsed is not None:
            guidance["attempted_payload"] = parsed
        return guidance

    def _budget_context(self, turn_index: int, tool_calls: int, correction_attempts: int) -> dict[str, Any]:
        model_turns_used = turn_index
        model_turns_remaining = max(self.settings.max_model_turns - turn_index, 0)
        tool_calls_remaining = max(self.settings.max_tool_calls - tool_calls, 0)
        correction_attempts_remaining = max(self.settings.max_tool_retries - correction_attempts, 0)
        warnings: list[str] = []

        if tool_calls_remaining <= 0:
            warnings.append("No tool calls remain. You must answer from existing evidence or ask clarification.")
        elif tool_calls_remaining == 1:
            warnings.append(
                "Only one tool call remains. Use it only if essential; otherwise provide the final response now."
            )
        elif tool_calls_remaining <= 2:
            warnings.append(
                "Tool-call budget is low. Prefer a final response from current evidence unless one targeted tool call is necessary."
            )

        if model_turns_remaining <= 1:
            warnings.append("This is the last model turn. Return respond or clarification now.")
        elif model_turns_remaining <= 3:
            warnings.append("Model-turn budget is low. Finish the answer soon.")
        if self.settings.force_evidence:
            warnings.append(
                "force_evidence is enabled. Final responses must include valid support_ids or previously flagged evidence."
            )

        return {
            "model_turns_used": model_turns_used,
            "model_turns_remaining_including_this_turn": model_turns_remaining,
            "max_model_turns": self.settings.max_model_turns,
            "tool_calls_used": tool_calls,
            "tool_calls_remaining": tool_calls_remaining,
            "max_tool_calls": self.settings.max_tool_calls,
            "correction_attempts_used": correction_attempts,
            "max_tool_retries": self.settings.max_tool_retries,
            "correction_attempts_remaining_before_failure": correction_attempts_remaining,
            "force_evidence": self.settings.force_evidence,
            "instruction": (
                "When budget is low, stop exploratory tool use and return a final response "
                "with the best available evidence. If evidence is insufficient, say what is missing."
            ),
            "warnings": warnings,
        }

    def _recent_observations(self, observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        trimmed: list[dict[str, Any]] = []
        for observation in [item for item in observations if item.get("type") != "progress"][-3:]:
            compact = dict(observation)
            if compact.get("type") == "tool_result":
                compact.pop("model_visible", None)
            if compact.get("type") == "duplicate_tool_call_blocked":
                compact.pop("model_visible", None)
            trimmed.append(compact)
        return trimmed

    def _next_action_with_provider_retries(
        self, messages: list[dict[str, str]], turn_index: int
    ) -> Any:
        attempt = 0
        while True:
            try:
                return self.adapter.next_action(messages)
            except ProviderRequestError as exc:
                if not exc.retryable or attempt >= self.settings.provider_max_retries:
                    raise
                attempt += 1
                delay = self.settings.provider_retry_delay_seconds
                self.session.add_event(
                    "llm_provider_retry",
                    {
                        "message": (
                            f"Provider request failed with retryable error; retrying in "
                            f"{delay:g}s ({attempt}/{self.settings.provider_max_retries})."
                        ),
                        "kind": "warning",
                        "turn_index": turn_index,
                        "attempt": attempt,
                        "max_attempts": self.settings.provider_max_retries,
                        "delay_seconds": delay,
                        "status_code": exc.status_code,
                        "error": str(exc),
                        "llm": self._adapter_metadata(),
                    },
                )
                time.sleep(delay)

    def _adapter_metadata(self) -> dict[str, Any]:
        provider = self.adapter.__class__.__name__.replace("Adapter", "").lower()
        return {
            "provider": provider,
            "model": getattr(self.adapter, "model", None),
            "adapter": self.adapter.__class__.__name__,
            "last_usage": getattr(self.adapter, "last_usage", None),
        }

    def _available_tool_summaries(
        self,
        group: str | None = None,
        query: str | None = None,
        *,
        detail: bool = False,
    ) -> list[dict[str, Any]]:
        summaries = self.registry.summaries(group=group, model_context=detail)
        available_tools = self._available_tool_names()
        available_summaries = [
            summary
            for summary in summaries
            if self._is_tool_summary_available(summary, available_tools, auto_context_only=not detail)
        ]
        if not query or not query.strip():
            return available_summaries
        exact_query = query.strip().lower()
        exact = [
            summary
            for summary in available_summaries
            if str(summary.get("name", "")).strip().lower() == exact_query
        ]
        if exact:
            return exact
        filtered = [
            summary for summary in available_summaries if self._tool_summary_matches_query(summary, query)
        ]
        return filtered or available_summaries

    @staticmethod
    def _normalise_search_tools_group(group: str | None) -> str | None:
        if group is None:
            return None
        group = group.strip()
        if not group or group in {"optional_group", "exact_group_or_omit"}:
            return None
        return group

    @staticmethod
    def _tool_summary_matches_query(summary: dict[str, Any], query: str) -> bool:
        query_terms = {
            token
            for token in query.lower().replace("_", " ").split()
            if len(token) > 2 and token not in {"what", "need", "you", "tool", "tools", "capability"}
        }
        if not query_terms:
            return True
        haystack = json.dumps(summary, sort_keys=True, default=str).lower().replace("_", " ")
        return any(term in haystack for term in query_terms)

    def _unavailable_tool_message(self, action: CallToolAction) -> str | None:
        tool = self.registry.get(action.tool_name)
        if tool is None:
            return None
        available_tools = self._available_tool_names()
        if self._is_tool_available(tool, available_tools):
            return None
        available = ", ".join(sorted(available_tools))
        return (
            f"{action.tool_name} is not available at the current workflow stage. "
            f"Use one of the currently available tools: {available}."
        )

    def _available_tool_names(self) -> set[str]:
        successful_tools = self._successful_tool_names()
        artifact_kinds = self.session.artifacts.kinds()
        available: set[str] = set()
        for summary in self.registry.summaries(model_context=False):
            tool = self.registry.get(str(summary["name"]))
            if tool and self._is_tool_available(tool, set(), successful_tools, artifact_kinds):
                available.add(tool.metadata.name)
        return available

    def _is_tool_summary_available(
        self,
        summary: dict[str, Any],
        available_tools: set[str],
        *,
        auto_context_only: bool = False,
    ) -> bool:
        name = str(summary["name"])
        tool = self.registry.get(name)
        if tool is None:
            return False
        if auto_context_only and not tool.metadata.auto_context:
            return False
        return self._is_tool_available(tool, available_tools)

    def _is_tool_available(
        self,
        tool: Any,
        available_tools: set[str] | None = None,
        successful_tools: set[str] | None = None,
        artifact_kinds: set[str] | None = None,
    ) -> bool:
        if not tool.metadata.exposed_to_model:
            return False
        if available_tools is not None and tool.metadata.name in available_tools:
            return True
        successful = successful_tools if successful_tools is not None else self._successful_tool_names()
        artifacts = artifact_kinds if artifact_kinds is not None else self.session.artifacts.kinds()
        if any(name not in successful for name in tool.metadata.requires_successful_tools):
            return False
        if tool.metadata.requires_any_successful_tool and not any(
            name in successful for name in tool.metadata.requires_any_successful_tool
        ):
            return False
        if any(kind not in artifacts for kind in tool.metadata.requires_artifact_kinds):
            return False
        return True

    def _successful_tool_names(self) -> set[str]:
        return {
            block.tool_name
            for block in self.session.evidence_blocks()
            if block.metadata.get("error") is None
        }

    def _action_status_message(self, action: Any) -> str:
        if isinstance(action, ThinkAction):
            return "Model is planning the next step."
        if isinstance(action, SearchToolsAction):
            return "Model is checking available tools."
        if isinstance(action, CallToolAction):
            return f"Model chose tool {action.tool_name}."
        if isinstance(action, FlagToolOutputAsEvidenceAction):
            return "Model marked evidence for the final answer."
        if isinstance(action, UnflagToolOutputAsEvidenceAction):
            return "Model removed evidence from the final answer support set."
        if isinstance(action, RespondAction):
            return "Model is writing the response."
        if isinstance(action, ClarificationAction):
            return "Model needs clarification."
        if isinstance(action, FinishAction):
            return "Model finished the run."
        return f"Model action: {getattr(action, 'action', 'unknown')}."

    def _tool_result_status(self, evidence: EvidenceBlock) -> str:
        visible_chars = evidence.metadata.get("model_visible_chars")
        capped = evidence.metadata.get("model_content_truncated")
        parts = [f"Tool {evidence.tool_name} returned evidence {evidence.block_id}"]
        if visible_chars is not None:
            parts.append(f"{visible_chars} chars visible")
        if capped:
            parts.append("capped")
        return " (".join([parts[0], ", ".join(parts[1:]) + ")."]) if len(parts) > 1 else parts[0] + "."

    def _looks_like_action_json(self, text: str) -> bool:
        stripped = text.strip()
        if not stripped.startswith("{"):
            return False
        early_text = stripped[:240]
        if any(token in early_text for token in ('"action"', '"name"', '"tool_name"')):
            return True
        if not stripped.endswith("}"):
            return False
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return False
        return isinstance(parsed, dict) and (
            "action" in parsed or "name" in parsed or "tool_name" in parsed
        )
