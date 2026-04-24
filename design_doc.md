# Audited Tool-Agent Framework - v1 Design Document

## 1. Purpose

This document defines the v1 design for a local-first audited agent framework.

The framework sits on top of tool-enabled LLMs and adds a notebook-style audit layer. Users interact through a familiar chat-like input, while the application renders a sequence of inspectable blocks that separate:

- user inputs
- model-authored responses
- model progress summaries
- deterministic tool outputs
- controller status events

The central product idea is simple: the framework does not try to prove that every LLM sentence is correct. Instead, it exposes the tool evidence clearly enough that a human can inspect what was produced, what the model could see, and where the final response may have gone beyond the available evidence.

## 2. Product Statement

A notebook-style audited agent framework where every tool action can be exposed as readable evidence, every model response is visually separate from the evidence it relies on, and tool outputs may be partially or fully hidden from the LLM while remaining visible to the user.

## 3. Core Value

The primary value is **auditability through tool transparency**.

Secondary benefits:

- lower hallucination risk through visible provenance
- easier debugging of tool-enabled LLM systems
- clearer separation between deterministic tool output and model-authored language
- more reproducible deterministic session components
- human-in-the-loop inspection with less friction than a raw chat transcript

Core development principle:

- every addition should be manually testable without paid LLM calls;
- a developer or AI coding agent should be able to run the full app loop as both the user and the LLM;
- each suite should provide a CLI-runnable or pytest-runnable manual path that exercises the real controller loop;
- manual testing must use the same controller, tool registry, evidence rendering, and audit log as real provider-backed runs.

The framework should preserve normal tool-enabled LLM behavior as much as possible. It should not force every response into a rigid proof format or block useful inference and explanation.

## 4. Source Intent

The design is based on the following product intent:

- Build a concrete localhost proof of concept first.
- Use a generic tool-agent shell that can support different tool suites.
- Start with a wiki citation demo, then use the same shell for documentation and database examples.
- Keep future suites, such as data visualization and web search, isolated behind the same `ToolSuite` contract.
- Use notebook-style output blocks instead of a pure chat transcript.
- Show final evidence blocks inline by default.
- Keep intermediate evidence available through expansion or drill-down.
- Allow tools to define separate user-visible and model-visible outputs.
- Let developers hide raw or sensitive tool output from the model.
- Make the user aware when the model saw a restricted view.
- Keep the architecture object-oriented and provider-agnostic.
- Keep the LLM adapter replaceable across real providers, deterministic demos, and manual drivers.

## 5. Goals and Non-Goals

### 5.1 Goals

- Provide a general framework for developer-defined tools.
- Preserve the normal experience of using a tool-enabled LLM.
- Expose tool outputs as immutable audit artifacts.
- Keep LLM response text visually separate from tool evidence.
- Allow tools to define separate visibility layers for users, models, logs, and internal data.
- Support modular replacement of the LLM provider, tool sets, and hosting model.
- Support object-oriented tool composition and nested tool implementations.
- Provide a localhost-first proof of concept for internal developer use.
- Make later hosted deployment possible without changing the core abstractions.

### 5.2 Non-Goals for v1

- Full external MCP server integration. The current documentation explorer is a local tool-suite example inspired by an MCP docs workflow, not a full MCP runtime.
- Full multi-user support.
- Persistent accounts or long-term user memory.
- User-editable replay or rerun of prior steps.
- Automatic unsupported-claim scoring.
- Automatic fact verification.
- Production-grade deployment.
- Full export pipeline.
- Framework-level security beyond the developer's chosen tools and runtime environment.

### 5.3 Manual-Testability Principle

All additions should be testable by a human or coding agent without calling an external LLM provider.

This means every new tool suite, controller feature, and response/evidence behavior should be able to run through the normal application loop with a manual LLM driver:

- submit a normal user message;
- inspect the exact model-visible request assembled for the next model turn;
- choose a structured framework action such as `call_tool`, `think`, `flag_tool_output_as_evidence`, or `respond`;
- execute the real registered tools;
- produce normal evidence, response, status, and audit-log blocks.

The manual path must be available in two forms:

- a human-friendly manual UI for exploratory testing;
- a code-driven or CLI-runnable path that Codex, Claude Code, pytest, or another local driver can use to simulate complete conversations.

Manual helpers may make action selection easier, for example with prefilled JSON templates and clickable tool metadata, but they must be derived from the same model-visible context a real provider receives. They must not depend on hidden raw tool output, internal-only session state, or provider-specific behavior.

This principle is intended to keep the framework auditable. If a feature only works when an external model happens to choose the right action, it is too difficult to debug and should not be considered fully integrated.

### 5.4 Principles That Emerged From Manual Testing

The manual adapter changed the design standard from "the LLM can probably use this" to "a human can inspect the exact model context and drive the same loop by hand." This exposed several framework principles:

- **Model-visible context must be inspectable**: if the model receives it, the manual cockpit should be able to show it. If the manual cockpit shows a helper, it should be derived from model-visible context rather than hidden audit data.
- **Tool documentation is part of the product**: tools need short descriptions, argument schemas, return schemas, examples, output examples, and workflow guidance. Missing or stale descriptions create real model failures.
- **Compact context first, searchable detail second**: every turn should include compact tool cards, while `search_tools` acts as the documentation explorer for full descriptions, examples, output examples, and requirements.
- **Intermediate context is different from final evidence**: broad page reads, document prefixes, database schemas, and query-building steps help reasoning, but final answers should cite the smallest relevant evidence block.
- **Visible thinking is not private reasoning**: `think` creates a concise progress or planning note. It is visible to the user and replayed into model context as a note, so it should be safe, short, and useful.
- **One normal completion action is enough**: `respond` is the standard final action. A separate `finish` action added confusion and should not be advertised to models, even if older traces remain parseable.
- **Manual and code-driven tests are design gates**: each new suite or feature should include a manual-adapter flow that can be run by pytest or a CLI-style script, allowing Codex, Claude Code, or a human to act as both user and model.
- **Manual simulations are diagnostic, not just confirmatory**: a useful manual run should inspect whether the final evidence is actually the right evidence. If a simulation returns an irrelevant quote, a heading-only quote, a broad context block, or the wrong source, that is an implementation finding that should be fixed and covered by a regression test.
- **Example-specific instructions should stay example-specific**: wiki prompts should not contain database warnings, and database prompts should not contain wiki citation rules. Cross-suite leakage bloats context and can increase the chance of irrelevant behavior.

Implementation improvements made after introducing manual mode:

- added `ManualAdapter` and `ManualDecisionStore` for code-driven model-turn simulation;
- added `/dev/manual` as a human cockpit for pending model requests;
- added `test_script.md` with manual flow examples across wiki, docs, and database suites;
- added inline evidence markers rendered as numbered links;
- added evidence unflagging and duplicate-flag protection;
- made progress notes visible in model context;
- split automatic compact tool cards from full documentation returned by `search_tools`;
- added `auto_context`, `output_examples`, and richer tool metadata;
- improved wiki search with candidate span offsets, broader read tools, multi-quote search, adjacent sentence quoting, and combined citations.
- aligned the MCP documentation explorer with the wiki source-text pattern: document search, candidate span ranking, broader context reads, minimized quote spans, multi-quote search, and final-evidence eligibility.
- hardened source-text extraction after manual simulations exposed bad evidence choices, including line-oriented profile fields and heading-only quote candidates.

### 5.5 Manual Simulation Feedback Cycle

Manual testing should be run as a full conversation loop, not only as isolated tool unit tests.

The expected development cycle is:

1. Choose a realistic user request for the active suite.
2. Start the real `AgentController` with `ManualAdapter`.
3. Inspect the exact model-visible request for each turn.
4. Act as the model by choosing `think`, `search_tools`, `call_tool`, evidence flagging, and `respond` actions.
5. Inspect the resulting notebook blocks, especially final evidence text, inline support links, source offsets, and audit details.
6. Treat poor evidence selection as a product bug, even if the code path technically succeeds.
7. Patch the tool, renderer, instructions, or metadata that caused the failure.
8. Add a focused regression test and, when useful, a reusable manual flow in `test_script.md`.

Recent examples of this cycle:

- a documentation-profile query revealed that line-oriented documents were not segmented well, causing quote search to select unrelated prose from another document;
- a design-spec query revealed that the quote minimizer could select a Markdown heading instead of substantive prose;
- the same heading and line-oriented source-text safeguards were then applied to both the wiki and documentation examples.

The goal is to make every source-text suite behave like a navigable evidence explorer: broad reads support understanding, but final answers rely on short, relevant, source-offset quote evidence.

### 5.6 Manual Investigation Methodology

Manual simulation should include deliberately skeptical operator passes, not only successful scripted flows.

This methodology emerged from database-style investigations where the operator inspects the exact model-visible request, tries to use the product as a human would, and records where the system is technically functional but operationally confusing.

The general principles are:

- **Test the product surface, not only the execution path**: a feature is not adequately tested if the backend works but the model-visible documentation, UI wording, or evidence structure makes the correct action hard to discover.
- **Treat context size as a first-class quality dimension**: model-visible context should be tested for duplication, stale repeated payloads, and token-heavy structures. Repeated SQL, query plans, schema blocks, or observation payloads are product defects, not harmless verbosity.
- **Test exact model-visible semantics**: if the product claims the model saw obfuscated data, real data, or no row-level data, the model-visible note and payload must match the actual execution mode.
- **Test with adversarial but reasonable operator behavior**: the operator should be allowed to make plausible mistakes based on the presented docs and metadata. If the system makes the wrong thing look reasonable, that is a design bug.
- **Check consistency across all model-facing surfaces**: tool summaries, full tool docs, examples, function catalogs, evidence payloads, and UI labels must agree on argument names, field names, and mental model.
- **Prefer logical references over internal renderer aliases**: if internal SQL aliases differ from the public workflow language, tests should verify that users and models are not pushed toward the internal alias layer by the evidence UI.
- **Test discoverability, not only availability**: it is not enough that a tool or field exists. The operator should be able to find the right tool quickly through exact-name search, compact summaries, and branch/node descriptions.
- **Use manual tests to find stale documentation**: mismatches such as `kind` vs `type`, `name` vs `tool_name`, or table-centric wording in a node-native system should be treated as regressions.
- **Check that graph renderings match the conceptual model**: if the system is node-native and branchable, the visible graph and node summaries should make reuse and branching obvious rather than looking like a mostly linear transcript.
- **Record failed human attempts as test inputs**: when a human or coding agent tries a plausible argument and fails because the product was unclear, that failed attempt should inform new regression tests and doc changes.
- **Test malformed-action recovery, not only success paths**: after a malformed tool submission, the next model-visible request should include targeted documentation for the attempted tool, the expected wrapper shape, and concrete examples rather than only a generic validation error.
- **Distinguish model-facing fixes from human-facing manual-tooling fixes**: improving the model-visible request is necessary but not sufficient. If the manual cockpit remains hard for a human operator to use, that is a separate product gap that should be documented and tested directly.
- **Treat the manual cockpit as a first-class product surface**: when a workflow is expected to be testable through manual mode, the cockpit should present enough structured help to reproduce the task without reading hidden code or internal metadata.

Recommended manual investigation loop:

1. Run a realistic task through the real controller with the manual adapter.
2. Inspect the full model-visible request, including tool summaries, session blocks, recent observations, and evidence details.
3. Attempt the task using only the information the model actually has.
4. Note places where the operator has to infer hidden conventions, reverse-engineer internal aliases, or scroll through excessive repeated context.
5. Classify each issue as one of:
   - execution bug
   - model-context bug
   - stale documentation
   - UI/evidence design bug
   - missing tool capability
6. Fix the product surface, not only the narrow failing call.
7. Add a regression test when practical, and update the design doc when the finding changes the expected methodology or tool contract.

Manual-cockpit usability requirements:

- The manual cockpit should clearly distinguish framework actions such as `call_tool` from tool names such as `db_derive_column`.
- When a tool is selected, the cockpit should show:
  - the exact `tool_name`
  - required and optional arguments
  - a valid example payload
  - the most relevant tool-specific guidance for common tasks
- For tools with nested argument structures, such as function calls or structured joins, the cockpit should show the nested shape explicitly rather than only dumping the raw JSON schema.
- When the active suite includes a function catalog, the cockpit should expose a direct path to the relevant function documentation for tools such as `db_derive_column`.
- The cockpit should surface current evidence ids, recent observations, and active budget, but it should not require the operator to reverse-engineer the request from hidden or duplicate payloads.
- If malformed-action recovery injects targeted tool documentation into the model-visible request, the manual cockpit should make that guidance easy for a human operator to notice as well.
- Manual-mode UX should be evaluated separately from the main evidence UI. Improvements to evidence display do not automatically solve cockpit usability.

Database-style manual investigation checklist:

1. Start from only the pending manual request and cockpit helpers.
2. Verify that the next valid tool is discoverable without repo knowledge.
3. Verify that required argument shape is inferable from the surfaced docs.
4. Verify that current node outputs and logical column references are visible before attempting downstream transforms.
5. Verify that malformed submissions produce actionable recovery guidance.
6. Verify that prompt/context size remains low enough for multi-step workflows.
7. Verify that the human operator can finish the workflow without needing renderer-internal SQL aliases.

This methodology is intended to stop a recurring failure mode where tests prove that an internal abstraction works while manual investigation shows that the abstraction is still hard for a real operator or model to use correctly.

## 6. Initial Users and Rollout

### 6.1 Initial Users

The first users are two developers running the framework locally.

### 6.2 Near-Term Rollout

After internal testing, the framework may be exposed to a small group of general users.

### 6.3 User Expectations

Users should feel like they are using a familiar LLM chat interface, but with:

- notebook-style output instead of a plain transcript
- visible evidence blocks
- optional click-through to technical detail
- visible progress summaries while the model works
- the ability to stop a running loop

## 7. v1 Product Scope

### 7.1 Delivery Mode

v1 runs locally:

- localhost web app
- single active session
- in-memory session state
- optional lightweight structured logging
- selectable LLM provider, including real providers, deterministic demo mode, and manual mode for human/code-driven testing

Manual mode is a first-class development path. It lets a human, Codex, Claude Code, or another driver inspect the exact model-visible request and submit structured framework actions without calling an external provider.

### 7.2 Application Shape

The user sees one application of the framework at a time. The UI should not present multiple demo modes as equal product choices.

Internally, the framework supports separate example suites:

1. **Wiki citation creator**: local Wikipedia fixtures, search, broad reads, and minimized quote evidence.
2. **MCP documentation explorer**: local document search, candidate span ranking, broader context reads, and minimized quote evidence.
3. **Database explorer**: local DuckDB data, reusable query nodes, CTE SQL, and model-safe projections.
4. **Future data visualizer**: fixed dataset, generated code, chart evidence.

These tool suites should remain isolated internally but reuse the same framework contracts.

### 7.3 UI Shape

The UI contains:

- light branding and app explanation at the top
- notebook-style output canvas in the middle
- CLI-style chat input at the bottom

Users submit messages through the bottom input. User messages, evidence, responses, progress summaries, and status events appear in the notebook canvas.

### 7.4 v1 Interaction Limits

Users can:

- submit messages
- inspect visible evidence
- expand evidence details
- stop a running loop

Users cannot in v1:

- rerun individual tool calls
- edit prior steps
- replay or branch from prior steps
- directly configure visibility rules
- directly edit notebook cells

## 8. Trust Model

### 8.1 Evidence and Response Separation

The framework separates two core artifact types:

- **Evidence blocks**: tool-produced records of execution and output.
- **Response blocks**: LLM-authored natural language or markdown.

This separation is foundational. Evidence is not model prose. Response text is not treated as deterministic evidence.

### 8.2 What the Framework Guarantees

The framework guarantees that:

- displayed evidence blocks are created from tool outputs
- evidence blocks are immutable after creation
- response blocks are visually separate from evidence blocks
- tools can provide different user-visible and model-visible outputs
- the model never receives tool content marked as hidden from the model
- session logs can record the deterministic parts needed for later inspection

### 8.3 What the Framework Does Not Guarantee

The framework does not guarantee that:

- all model claims are supported
- all model inferences are correct
- unsupported claims are automatically detected
- tools are used optimally
- tool implementations are safe or correct by default

Tool correctness, permissions, and data access remain the responsibility of the developer.

### 8.4 Inference and Speculation Policy

Inferred claims are allowed. Speculation is allowed when appropriate. The framework should encourage the model to distinguish quoted fact, inference, and speculation, but it should not destroy the normal usefulness of an LLM by enforcing an overly rigid answer format.

## 9. Architecture

### 9.1 Principles

The framework should be:

- object-oriented
- modular
- provider-agnostic
- tool-agnostic
- transport-agnostic
- local-first
- easy to adapt to hosted deployment later

### 9.2 Main Subsystems

#### UI Layer

Responsibilities:

- render notebook blocks
- accept chat input
- show evidence inspection panels
- show visibility notes
- expose stop control

#### Controller / Orchestrator

Responsibilities:

- receive user input
- assemble model-visible context
- request structured model actions
- validate model actions
- execute tools
- create immutable evidence blocks
- create response/status blocks
- update progress summaries
- enforce loop budgets
- write session logs

#### LLM Adapter Layer

Responsibilities:

- wrap provider SDKs or REST APIs behind a common interface
- expose a provider-neutral interface
- request structured JSON actions
- normalize provider responses
- handle retries and malformed outputs where safe
- provide a lightweight connection test for the selected provider and model

Current provider notes:

- Groq uses native chat-completion tool calls for framework actions.
- Gemini v1 uses the synchronous `generateContent` endpoint and maps Gemini function calls back into framework actions.
- Manual mode exposes the same model-visible request to a human or code driver and accepts structured framework actions back through the same adapter interface.
- Gemini Live API support should be a later adapter because it has different session, streaming, and tool-response semantics than the current request/response controller loop.
- Provider/model options should be presented in the UI as a two-stage selection: provider first, then model IDs known to work or worth testing for that provider.

Manual adapter requirements:

- preserve the same `LLMProviderAdapter` contract as real providers;
- expose no more than the assembled model-visible request;
- allow tests or scripts to wait for a pending model turn and submit the next action;
- support complete end-to-end flows across wiki, documentation, database, and future suites;
- record normal audit events so manual traces are inspectable in the existing UI.

#### Tool Framework

Responsibilities:

- register tools and tool groups
- expose tool metadata
- validate tool arguments
- execute tools
- return visibility-aware results
- support reusable nested tool logic

#### Session Store / Log Layer

Responsibilities:

- store blocks for the active session
- store structured events
- avoid redundant storage where practical
- retain enough data to recreate deterministic session parts

### 9.3 Deterministic vs Model-Driven Responsibilities

Deterministic components:

- controller logic
- tool execution
- block construction
- visibility partitioning defined by tools
- UI rendering
- logging
- budget enforcement

Model-driven components:

- tool selection
- free-text response content
- progress summary text
- advisory evidence flagging
- clarification wording

## 10. Core Abstractions

v1 should define interfaces or abstract base classes for:

- `LLMProviderAdapter`
- `Tool`
- `ToolRegistry`
- `Controller`
- `SessionStore`
- `BlockRenderer`
- `ArtifactStore`
- `ArtifactRecord`
- `ToolAvailabilityPolicy`
- `EvidenceRenderer`

Recommended implementation stack:

- Python
- FastAPI
- Jinja2
- Pydantic
- Groq API adapter
- Gemini API adapter
- JSON structured actions

## 11. Action Model

### 11.1 Supported Actions

The model emits one structured action at a time:

- `respond`
- `think`
- `search_tools`
- `call_tool`
- `flag_tool_output_as_evidence`
- `unflag_tool_output_as_evidence`
- `clarification`

JSON is the preferred v1 action format because it is easy to validate, log, replay, and map into UI blocks.

### 11.2 Action Definitions

#### `respond`

Free-text output intended for the user. Rendered as a response block.

#### `think`

A model-authored progress or planning summary. In v1 this should not be treated as private chain-of-thought. It should be concise text that can be safely shown or summarized in the UI.

Best v1 rule:

- `think` does not execute tools directly.
- `think` may lead to later `search_tools` or `call_tool`.
- repeated `think` actions should be blocked after a small configurable limit.
- progress blocks should be visible to users and replayed into model context as visible notes.
- on the final model turn, `think` should be treated as an invalid use of the remaining budget.

#### `search_tools`

Requests summarized metadata for a tool group or set of available tools. Used to avoid stuffing all tool metadata into the model context at once.

Each ordinary model turn should include compact tool cards only: name, group, short description, argument schema, and return schema. `search_tools` is the tool documentation explorer. Empty search returns all currently available full tool docs. Targeted search should match tool name, capability, description, schema, examples, or output examples. Developers should be able to tune which tools are automatically listed and which require explicit documentation lookup. `exposed_to_model=False` hides a tool entirely; `auto_context=False` keeps it out of the automatic compact list while still allowing discovery through `search_tools` when otherwise available.

#### `call_tool`

Requests execution of a tool using a schema-conforming payload. This action requires the strongest validation in v1.

#### `flag_tool_output_as_evidence`

Marks prior evidence blocks as used or final evidence for response rendering. This is advisory. The controller still applies deterministic display rules.

#### `clarification`

Asks the user for clarification and pauses the loop.

### 11.3 v1 State Machine

Recommended loop:

1. User submits input.
2. Controller creates a user input block.
3. Controller assembles model-visible context.
4. Model emits one structured action.
5. Controller validates the action.
6. If `think`, update the live progress summary and continue.
7. If `search_tools`, append summarized tool metadata to model-visible context and continue.
8. If `call_tool`, execute the tool, create an immutable evidence block, append the model-visible projection, and continue.
9. If `flag_tool_output_as_evidence`, mark valid referenced evidence blocks and continue.
10. If `unflag_tool_output_as_evidence`, remove mistaken evidence support markers and continue.
11. If `clarification`, create a clarification block and pause for user input.
12. If `respond`, create a response block and terminate the loop.
13. The controller also terminates on developer-defined budget limits or user force-stop.

### 11.4 Malformed Action Handling

If the model emits malformed structured output:

- attempt safe parsing recovery when straightforward
- otherwise return a structured validation error to the model
- allow a limited number of correction attempts
- never include model-hidden data in validation feedback
- create a status block if the failure becomes user-visible

## 12. Tool Framework

### 12.1 Tool Design Goals

Tools should be:

- independently testable
- manually drivable through the full controller loop
- composable
- visibility-aware
- metadata-rich
- reusable across providers and controllers
- capable of returning both human-readable and raw outputs

Every new tool should have at least one manual-adapter flow that proves a caller can:

1. submit a user request;
2. inspect the exact model-visible request;
3. choose the relevant tool action;
4. receive model-visible tool output;
5. complete the loop with evidence-backed response text.

### 12.2 Required Tool Metadata

Each tool should expose:

- `name`
- `short_description`
- `full_description`
- `args_schema`
- `return_schema`
- `side_effects`
- `visibility_model`
- `examples`
- `output_examples`
- `tests`
- `group`
- `read_only`
- `streaming_supported`
- `exposed_to_model`
- `auto_context`
- `exposed_to_ui`
- `exposed_to_cli`
- `requires_successful_tools`
- `requires_any_successful_tool`
- `requires_artifact_kinds`

Optional metadata:

- `developer_notes`
- `nested_tools`
- `ui_renderer_hint`
- `cost_hint`
- `expected_latency`

### 12.2.1 Tool Exposure and Availability

The framework now distinguishes tool implementation from tool exposure.

A tool can exist in code without being visible to the model. This is important for tools such as database regeneration, fixture setup, maintenance, export, or migration commands. These tools may be appropriate for CLI or developer workflows but should not be advertised as model-callable tools.

Recommended metadata:

- `exposed_to_model`: whether the controller may show or execute the tool for the LLM.
- `auto_context`: whether a compact card for this tool should appear automatically in every model turn when available.
- `exposed_to_ui`: whether the top-level UI should list the tool as part of the user-facing suite.
- `exposed_to_cli`: whether command-line wrappers may expose the tool.

The framework should also support stage-gated tools. A downstream tool should only appear in `available_tool_summaries` when its prerequisites are satisfied.

Recommended v1 prerequisite fields:

- `requires_successful_tools`: all listed tools must have produced successful evidence.
- `requires_any_successful_tool`: at least one listed tool must have produced successful evidence.
- `requires_artifact_kinds`: at least one artifact of each listed kind must exist.

This makes the database explorer easier for weaker models because it can reveal tools in the intended order:

1. schema tools
2. query-plan creation
3. query transformations
4. SQL preview
5. query execution
6. artifact search/reuse

### 12.3 Tool Documentation Discovery

To reduce context use:

1. each model turn includes compact cards for currently available `auto_context` tools;
2. compact cards include tool name, group, short description, argument schema, and return schema;
3. `search_tools` exposes full tool documentation for currently available tools;
4. an empty `search_tools` query returns all available full docs;
5. a targeted `search_tools` query can match tool name, capability, description, schema, examples, or output examples.

The current implementation also filters tool summaries through the active availability policy. The model should normally see only tools it can validly call next. Manual UI helpers must mirror this same model-visible documentation path rather than reading hidden tool metadata directly.

### 12.4 Nested Tools

Nested tools are supported primarily as an implementation and grouping pattern in v1.

Examples:

- `transform_table` may expose aggregate, pivot, and derive-column capabilities.
- `top_aggregation` may internally reuse filtering and aggregation logic.

The external action interface should remain manageable. Internal code reuse should not require exposing every helper tool to the model.

### 12.5 Tool Permissions

The framework does not enforce strong capability restrictions in v1.

Examples:

- wiki citation tools are read-only
- database tools may persist query outputs or derived tables

The developer is responsible for security, credentials, and access control.

For the database explorer v1, database tools should run against a local isolated SQL environment. The database file itself should be generated locally and ignored by Git. The data-generation script, schema definition, data dictionary, and seed configuration should be committed so the test dataset is reproducible without committing the generated data.

The default database tool permissions should be conservative:

- model-facing tools should not expose raw row-level query results
- SQL execution tools should be read-only by default
- generated SQL should be validated before execution
- arbitrary write operations should be blocked unless a future explicit persistence feature enables them
- query result persistence should store controlled result artifacts and metadata, not silently mutate source tables

### 12.6 Tool Result Contract

Every tool should return a structured result with:

- user-visible output
- model-visible output
- raw output for logs and audit
- metadata
- zero or more artifact records
- safe error information if execution fails

The controller should not mutate raw tool output. Derived projections should be produced by the tool or tool-owned code.

Tool failures should still produce model-visible recovery information when safe. A failed tool call with an empty model-visible payload makes recovery difficult and encourages repeated bad calls. Recommended safe failure projection:

```json
{
  "failed_tool": "db_select",
  "error": "Column segment_name is ambiguous. Use one of: customer_segments.segment_name.",
  "recovery_hint": "Correct the arguments and call a materially different valid next tool."
}
```

### 12.7 Artifact Records

Evidence blocks describe what happened in the notebook. Artifact records describe durable outputs that may be searched, reused, embedded, graphed, exported, or persisted later.

Examples:

- quote span
- document snippet
- rendered chart
- generated SQL query result
- data profile
- saved query plan
- derived table metadata
- graph node/edge extraction
- RAG retrieval chunk

Recommended artifact schema:

```json
{
  "artifact_id": "art_001",
  "artifact_kind": "query_result",
  "title": "Which customer segment had the highest revenue?",
  "summary": "Query result from orders and order_items with 4 rows.",
  "source_tool": "db_run_query",
  "evidence_id": "ev_001",
  "created_at": "2026-04-20T12:00:00Z",
  "metadata": {},
  "model_visible": {},
  "user_visible": {},
  "raw_payload": {},
  "tags": ["orders", "revenue"]
}
```

Artifacts are intentionally broader than evidence. Evidence is the audit trail; artifacts are reusable knowledge products.

## 13. Visibility Model

### 13.1 Purpose

The visibility model controls what is visible to:

- the user
- the model
- logs
- neither user nor model

This enables cases where the user can inspect real outputs but the model only sees safe summaries, schemas, obfuscated data, or aggregate projections.

### 13.2 Principles

- The controller must not mutate raw tool output.
- Tools produce their own visibility partitions.
- The model should know when it is seeing a restricted projection.
- The UI should indicate when data was hidden from the model.
- Visibility rules are developer-defined in v1.

### 13.3 Recommended v1 Visibility Layers

Each tool result may contain:

- `displayed_text`: short top-level human-readable summary or artifact description
- `user_visible`: content visible to the user
- `model_visible`: content visible to the model
- `raw_output`: raw result stored for audit/logging
- `hidden_from_all`: optional developer-only internal data

### 13.4 Derived Projections

Derived model-safe views are allowed.

Example:

- user sees query, result preview, and full row-level output in expansion
- model sees schema, row count, aggregates, or obfuscated values

Derived projections must be generated by the tool or tool-owned code. The generic controller should only route partitions, not transform them.

For the database explorer, the default v1 projection rule is stricter:

- the model may see table names, column names, column descriptions, data dictionary entries, data types, relationship hints, row counts, query text, and execution metadata
- the model should not see raw SQL result rows by default
- the user may inspect real query results in evidence details, subject to UI and output caps
- query outputs may include model-visible safe summaries only when they are generated by deterministic tool-owned projection code
- obfuscation should be deterministic where practical, so repeated values remain comparable without exposing the original values

This means a database query evidence block may contain real user-visible results while the model-visible partition contains the query, row count, column-level metadata, safe aggregate summaries, and optionally tool-owned model-visible result rows generated from fake or placeholder data. Raw real result rows remain hidden unless a suite explicitly opts into exposing them. The database explorer now also supports joining the current branch to a prior query-node output for self-join style comparisons such as month-over-month change.

### 13.5 Context Projection Policy

The first multi-suite tests showed that full evidence context grows quickly. Schema metadata, document chunks, raw logs, and result metadata can consume the model context even when only a small portion is relevant.

The framework should support separate projections for:

- top-level user display
- detailed user inspection
- model-visible active context
- compact model-visible memory
- raw developer audit logs
- reusable artifacts

The controller should prefer compact model-visible projections once an artifact has been created. For example, a database query result artifact can remain searchable by title, source tables, selected columns, tags, row count, and SQL without repeatedly injecting all evidence details into every model turn.

### 13.6 User-Facing Visibility Explanation

The UI should include a static explanation panel for the active tool suite.

Example database text:

> The model does not see raw row-level data. It may see only schema, statistics, or obfuscated projections. You can inspect the full user-visible evidence directly.

## 14. Block Model

### 14.1 Block Types

The notebook UI should render:

- user input block
- progress summary block
- evidence block
- response block
- clarification block
- status block

### 14.2 Evidence Block

Evidence is a user-auditable artifact created from a tool result.

Evidence blocks are immutable after creation. They may be displayed inline or kept available through expansion depending on display policy.

Recommended schema:

```json
{
  "block_id": "ev_001",
  "block_type": "evidence",
  "created_at": "2026-04-20T12:00:00Z",
  "tool_name": "wiki_quote_span",
  "tool_group": "wiki",
  "displayed_text": "Differential geometry is a mathematical discipline that studies the geometry of smooth shapes and smooth spaces, otherwise known as smooth manifolds.",
  "context": {
    "model_visible": {
      "quote": "Differential geometry is a mathematical discipline that studies the geometry of smooth shapes and smooth spaces, otherwise known as smooth manifolds.",
      "url": "https://en.wikipedia.org/wiki/Differential_geometry",
      "start_char": 0,
      "end_char": 149,
      "visibility_note": "The model saw the minimized quote, source URL, and source offsets."
    },
    "user_visible": {
      "quote": "Differential geometry is a mathematical discipline that studies the geometry of smooth shapes and smooth spaces, otherwise known as smooth manifolds.",
      "url": "https://en.wikipedia.org/wiki/Differential_geometry",
      "start_char": 0,
      "end_char": 149,
      "line_numbers": null,
      "metadata_link": "inline"
    }
  },
  "raw_output": {
    "url": "https://en.wikipedia.org/wiki/Differential_geometry",
    "start_char": 0,
    "end_char": 149,
    "quote": "Differential geometry is a mathematical discipline that studies the geometry of smooth shapes and smooth spaces, otherwise known as smooth manifolds."
  },
  "metadata": {
    "args": {
      "page_id": "differential_geometry",
      "start_char": 0,
      "end_char": 149
    },
    "visibility_model": "minimal_quote_to_model",
    "tests_passed": true,
    "side_effects": false
  },
  "final_evidence_support": true,
  "intermediate": false,
  "parent_block_ids": []
}
```

### 14.3 Response Block

Response blocks contain LLM-authored output. They should remain broadly unrestricted, but they may include advisory support links to evidence blocks.

Recommended schema:

```json
{
  "block_id": "resp_001",
  "block_type": "response",
  "created_at": "2026-04-20T12:00:05Z",
  "content_format": "markdown",
  "content": "Differential geometry studies smooth manifolds {{ev:ev_001}}.",
  "support_ids": ["ev_001"],
  "metadata": {
    "action": "respond",
    "model_provider": "groq"
  }
}
```

### 14.4 Progress Summary Block

Progress summaries provide user-visible status while the model is working.

Recommended v1 behavior:

- maintain one live progress summary block during an active loop
- update it in place
- include progress notes in later model-visible context as visible notes
- store raw progress events in deeper logs if useful
- do not treat it as private chain-of-thought

### 14.5 Status Block

Status blocks record controller-level events such as:

- user stopped the loop
- loop budget reached
- tool validation failed
- provider request failed
- model output could not be repaired

Status blocks should be concise by default, with full details available through expansion.

## 15. Evidence Display Policy

### 15.1 Inline Display

The framework should always display:

- the latest evidence block
- evidence blocks flagged by the model as final or used evidence
- evidence blocks explicitly marked as important by the controller or tool

### 15.2 Intermediate Evidence

Intermediate evidence should be stored and accessible but not always shown inline.

Recommended v1 rule:

- latest evidence always displays
- `final_evidence_support = true` displays
- intermediate evidence appears in expansion or drill-down

### 15.3 Tool Execution Records vs Evidence Blocks

To avoid overloading the word "evidence", implementation should distinguish:

- **tool execution record**: the complete internal record of a tool call
- **evidence block**: the user-auditable block created from a tool result
- **promoted evidence**: an evidence block shown inline because it is latest, flagged, or controller-promoted

For v1, a tool execution may create exactly one evidence block by default. Later versions may allow one tool call to create multiple evidence blocks.

### 15.4 Evidence Renderer Hints

Evidence rendering should be driven by structured data and renderer hints rather than one-off UI conditionals.

Recommended renderer hints:

- `schema_table`
- `result_preview_table`
- `citation_block`
- `document_snippet`
- `query_plan`
- `sql_text`
- `chart`
- `json_summary`

The default renderer can still show `displayed_text`, labels, visibility notes, and raw audit expansion. Specialized renderers should make high-value evidence readable before the user opens deep audit details.

## 16. UI Specification

### 16.1 UI Principles

- low-friction use similar to chat
- notebook-style visual organization
- readable default presentation
- deeper technical details on click
- strong separation between response and evidence
- clear indication of model visibility limits

### 16.2 Main Layout

Top:

- app name
- short explanation of the active tool suite and visibility rules

Center:

- notebook-style output canvas

Bottom:

- CLI-style chat input
- stop control when a loop is running

### 16.3 Notebook Cell Hierarchy

Always visible:

- user input block
- current or final response block
- final or latest evidence block
- live progress summary when active

One click deeper:

- intermediate evidence
- code used
- code arguments
- tool names
- visibility notes

Final click or future export:

- full tool calls
- full tool metadata
- intermediate model/controller events
- model-visible context for each query
- complete session event log

### 16.4 Evidence Labels

Evidence blocks should show labels such as:

- `Exact tool output`
- `Model saw full data`
- `Model saw restricted view`
- `User-visible raw evidence`
- `Intermediate evidence`

### 16.5 Force Stop

The UI should expose a stop control.

On stop:

- controller ends the active loop
- existing blocks remain visible
- status block records that the user stopped the session

## 17. Controller Loop and Orchestration

### 17.1 Responsibilities

The controller:

- receives user input
- creates user input blocks
- assembles model-visible context
- requests model actions
- validates action schema
- routes tool metadata requests
- executes tools
- creates evidence blocks
- creates response blocks
- updates progress summaries
- enforces loop budgets
- stores structured logs

### 17.2 Loop Budget Controls

Developer-defined controls should include:

- max model turns
- max tool calls
- tool restrictions or forced tools
- max clarification turns
- max repeated failed tool calls
- timeout seconds
- input size limits
- output size limits

The framework should not enforce "insufficient evidence" failure modes as core behavior.

For database tools, budget controls should also include:

- max query executions per run
- max generated SQL length
- max returned rows visible to the user
- max result artifact size
- max query runtime
- max repeated equivalent query executions
- optional timeout cancellation for long-running local SQL

### 17.3 Context Assembly

For each model turn, the model may receive:

- prior user messages
- prior response blocks as text
- model-visible projections of evidence blocks
- relevant tool metadata summaries
- visibility notes
- applicable system/developer instructions

The model must not receive raw content that tools marked as hidden from the model.

## 18. Prompting Strategy

### 18.1 System Prompt Goals

The system prompt should explain:

- the action structure
- the notebook-style user experience
- that tool outputs are visible to the user
- that some data may be hidden from the model
- that the model should use tools and logic rather than unsupported deduction
- that quoted facts, inference, and speculation should be distinguished when practical

### 18.2 Developer Prompt Extension

Developers should be able to add framework-level system context.

Users should not be able to inject framework-level control instructions directly.

### 18.3 Prompting Philosophy

The prompt should preserve normal tool-enabled LLM behavior while making the audit model explicit:

- the user can inspect evidence
- tool outputs may differ between user and model visibility
- the model should double-check tool usage logic
- the model should avoid implying that restricted projections are full raw data

## 19. Session Model and Logging

### 19.1 Session Model for v1

v1 sessions are:

- single-user
- ephemeral
- stored in runtime memory
- free of persistent user preferences
- free of cross-session memory

The in-memory session now includes an artifact store. The artifact store records reusable outputs separately from notebook blocks.

### 19.2 Logging Goals

Logs should store enough non-redundant information to recreate deterministic parts of a session.

At minimum, logs should capture:

- user inputs
- model action outputs
- parsing corrections
- tool call inputs
- raw tool outputs
- visibility partitions
- evidence and response block IDs
- loop budget events
- user stop events

### 19.3 Later Persistence

Future versions may add:

- database-backed session storage
- export bundles
- replay
- deterministic rebuild tools
- evidence hashes or signatures
- persistent artifact storage
- artifact embedding indexes for RAG
- artifact graph indexes for entity, source, and lineage exploration

### 19.4 Artifact Store Direction

The artifact store should remain local-first in v1 but be designed for persistence.

Near-term persistence targets:

- SQLite or DuckDB table for artifact metadata
- local file store for large payloads
- JSON export bundle for session sharing

Future integration targets:

- RAG indexes over artifact summaries, document snippets, query results, and evidence text
- graph stores linking user questions, tools, evidence, artifacts, tables, columns, documents, entities, and citations
- lineage views from final answer claims back to evidence and artifacts
- cross-session search over prior generated results and retrieved context

The artifact store should not assume a single retrieval backend. A result artifact may later be indexed into a vector store, a graph, a SQL catalog, or all three.

## 20. Example Design Documents

Detailed example-specific designs live with each example suite so the root design document can stay focused on framework contracts.

Current and planned example design documents:

- `examples/wiki/design.md`: local wiki/source-quote example, candidate span ranking, broad context reads, minimized quote evidence, and wiki manual flows.
- `examples/mcp_docs_explorer/design.md`: local documentation explorer, document search, context reads, line-oriented documents, and minimized document quote evidence.
- `examples/database_explorer/design.md`: SQL database explorer, CTE query graph, reusable query nodes, database visibility policy, stress-test findings, ordered late-stage CTE filters, and obfuscated model-safe execution.
- `examples/search_evidence_explorer/design.md`: future web-search evidence explorer with search providers, page fetching, candidate span ranking, and minimal source quotes.
- `examples/data_visualizer/design.md`: future chart/code artifact example.

Shared framework lessons from these examples remain in this root document, especially tool metadata, visibility, evidence rendering, manual testing, controller behavior, and artifact persistence.

## 21. Error Handling

### 21.1 Tool Failures

Tool failures should create inspectable status or evidence blocks with:

- tool name
- safe error summary
- retry status
- expansion details where appropriate

### 21.2 Model Correction Loop

If tool calls are invalid:

- return safe validation feedback to the model
- avoid leaking hidden data
- allow limited correction attempts
- surface concise failure information to the user if correction fails

### 21.3 User Experience

Errors should be visible enough for trust but not noisy for ordinary users.

Recommended v1 default:

- concise inline failure summary
- full details on expansion

## 22. Security and Responsibility Model

The framework sits on top of an existing AI pipeline. Security, data access, and tool permissions are the responsibility of the implementer.

Therefore:

- tools may access whatever the developer permits
- framework-level security is intentionally light in v1
- visibility restrictions are trusted developer-side choices
- user-facing documentation should explain the trust boundary

This is especially important for database tools. The framework can prevent model access to hidden partitions if implemented correctly, but it cannot make unsafe tool code safe.

## 23. Future Plans

### 23.1 Future Product Features

- hosted deployment
- persistent session storage
- session export
- replay and rerun
- user-controlled tool visibility selection
- better evidence filtering
- richer support visualization
- multiple block output formats
- multi-user support

### 23.2 Future Framework Features

- MCP integration
- local model support
- streaming tool outputs
- richer nested tool browsing
- session diffing and comparison
- deterministic replay utilities
- evidence hash/signature support
- declarative tool workflow state machines
- renderer registry for structured evidence
- persistent artifact store
- artifact-to-RAG indexing pipeline
- artifact-to-graph indexing pipeline

### 23.3 Future Database Explorer Features

Database-specific future plans now live in `examples/database_explorer/design.md`.

Framework-level requirements that remain relevant here:

- query/result artifacts should be persistable, searchable, and linkable from final evidence;
- example suites should be able to define richer graph metadata without changing the core block model;
- physical materialization, temporary views, and row-level result persistence should be explicit tool behavior with visible metadata;
- future lineage views should connect final answer claims to response support, evidence, result artifacts, query nodes, source columns, and source tables.

### 23.4 Future UX Features

- user-defined tool parameter controls
- editable or branchable sessions
- richer graph and dashboard evidence rendering
- downloadable raw audit bundles

### 23.5 v2 Context Retrieval and Memory

The first database runs showed that raw session replay does not scale as model context. Full schema evidence, repeated tool summaries, repeated observations, and prior response blocks can quickly consume token budget even when most of the content is no longer decision-critical.

v1 mitigation:

- keep full user-visible and raw audit data in evidence blocks
- add compact model-context projections for repeated evidence
- keep fresh tool outputs detailed in recent observations
- limit repeated observation context to the latest useful items
- expose slimmer model-facing tool summaries than UI-facing tool summaries

v2 should replace most repeated context stuffing with retrieval.

Recommended v2 direction:

- index evidence blocks, artifacts, tool calls, schemas, query plans, document snippets, and response summaries
- retrieve only context relevant to the active user request and current workflow state
- keep deterministic links from retrieved context back to full audit records
- let tools define both `model_visible` and `retrieval_summary` projections
- support recency, artifact kind, tool group, source, and semantic filters
- support explicit “load full evidence” or “load detailed schema” tools when the model needs more than a retrieved summary

Candidate retrieval backends:

- local SQLite or DuckDB FTS for keyword retrieval
- vector embeddings for semantic RAG over evidence/artifact summaries
- graph indexing for lineage and relationships between users, questions, tools, evidence, artifacts, tables, columns, documents, and citations
- hybrid retrieval combining keyword, vector, graph neighborhood, recency, and workflow state

The v2 context builder should operate in tiers:

1. **Always include**: current user request, active budget, active tool-suite instructions, currently available tool summaries.
2. **Recent context**: last few observations and current run state.
3. **Pinned context**: final evidence, active query plan, active artifact, or user-pinned evidence.
4. **Retrieved context**: relevant compact evidence/artifact summaries selected by RAG/graph/FTS.
5. **On-demand detail**: full evidence or raw details only after a tool call explicitly retrieves them.

The design goal is not to hide history. The goal is to stop resending the whole notebook when a smaller, linked, auditable projection is enough.

### 23.6 Provider Adapters and Streaming Models

The first provider switch showed that the framework adapter boundary is useful, but provider APIs do not all map to the same runtime shape.

v1 provider direction:

- keep the controller provider-neutral by requiring one `next_action(messages)` style adapter contract
- support provider/model dropdowns in the UI
- default provider and model from the active dotenv or shell environment
- include a provider connection test before a long audited run
- keep provider-specific tool-call formats inside each adapter
- retry transient provider failures such as rate limits or temporary high-demand responses with configurable retry count and delay
- treat unsupported models and other non-retryable provider failures as provider errors, not model action-format errors

Gemini-specific v1 decision:

- use `generateContent` for the first Gemini adapter because it fits the existing synchronous controller loop
- expose only text-oriented Gemini free-tier model IDs that are reasonable candidates for `generateContent` function calling
- exclude Live API, audio, video, TTS, deprecated, and known-missing preview aliases from the v1 model dropdown
- make the connection test exercise the same function-calling path used by normal audited runs

v2 provider direction:

- add a separate session-oriented adapter contract for Live API, realtime audio, streaming responses, and asynchronous tool calls
- support provider capability metadata such as `supports_function_calling`, `supports_streaming`, `supports_async_tool_calls`, `supports_audio`, and `supports_generate_content`
- filter model dropdown options by active app mode and provider capability
- decide whether non-blocking tool calls become framework-level jobs, provider-level async calls, or both
- preserve the audit contract for Live API tool responses by recording each function call, function response, scheduling behavior, and resulting model output as linked blocks

## 24. Open Questions

These areas should remain flexible until the first prototype is tested:

- exact density of progress summaries
- exact visual policy for final evidence vs intermediate evidence
- whether a tool call can emit multiple evidence blocks
- whether support mapping should later become sentence-level instead of block-level
- how much tool metadata should be exposed automatically during `call_tool`
- how much result metadata should persist beyond the active session
- whether and when to enable full model-authored SQL
- whether query-node metadata should persist by default or only when explicitly saved
- whether physical CTE nodes should be implemented as DuckDB temp views, temp tables, or generated CTE SQL only
- how to represent node expiry across process restarts, browser refreshes, and resumed sessions
- how to prevent the model from branching from a stale or overly late node without removing useful freedom
- whether model-safe result summaries should be automatic for all executed results or opt-in per tool

The architecture should make these decisions easy to revise.

## 25. Example Flows

Detailed example flows live in the example design docs and `test_script.md`.

Canonical flow locations:

- Wiki/source quote flow: `examples/wiki/design.md`
- MCP documentation explorer flow: `examples/mcp_docs_explorer/design.md`
- Database explorer flow: `examples/database_explorer/design.md`
- Search evidence flow: `examples/search_evidence_explorer/design.md`
- Manual stress-test scripts: `test_script.md`

The framework-level flow invariant is unchanged:

1. User input creates a user block.
2. Controller assembles model-visible context.
3. The LLM adapter emits one structured action.
4. Tools create immutable evidence blocks with explicit visibility partitions.
5. Final responses cite valid evidence blocks through `support_ids` and optional inline evidence links.
6. Audit logs preserve deterministic events, tool calls, visibility projections, and response support mappings.

## 26. Minimal Implementation Plan

### Phase 1: Framework Skeleton

- define Pydantic schemas
- define block models
- implement session store
- implement controller loop
- implement Groq adapter
- implement tool base classes
- create Jinja2 notebook UI shell

### Phase 2: Example Suites

Example-specific implementation plans live with the examples:

- Wiki source evidence: `examples/wiki/design.md`
- MCP documentation explorer: `examples/mcp_docs_explorer/design.md`
- Database explorer: `examples/database_explorer/design.md`
- Search evidence explorer: `examples/search_evidence_explorer/design.md`
- Future data visualizer: `examples/data_visualizer/design.md`

Each example should still satisfy the framework-wide acceptance bar:

- isolated `ToolSuite` contract;
- manually drivable through `ManualAdapter`;
- documented flow in `test_script.md`;
- focused suite-specific tests;
- no cross-suite prompt leakage;
- clear user-visible and model-visible evidence partitions.

### Phase 3: Internal Refinement

- reduce UI friction
- refine progress summaries
- refine logs and block schemas
- identify assumptions that need revision

## 27. Final Recommendation

Build v1 as a local, modular, FastAPI-based audited agent shell with:

- notebook-style UI
- structured JSON model actions
- immutable evidence blocks
- free-form response blocks
- developer-controlled visibility rules
- grouped tool metadata
- reusable nested tool implementations
- Groq-backed provider adapter
- isolated example tool suites for wiki, documentation, database, search-evidence, and visualization use cases

This approach keeps the familiar behavior of tool-enabled LLMs while adding the audit layer that makes the framework distinct. The highest-risk contract is the one between tools, visibility partitions, evidence blocks, logs, and model-visible context. That contract should be implemented and tested before expanding the tool suite.
