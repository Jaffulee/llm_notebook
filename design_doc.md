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

This means a database query evidence block may contain real user-visible results while the model-visible partition contains only the query, row count, column-level metadata, safe aggregate summaries, and a visibility note.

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

## 20. Initial Test Cases

### 20.1 Wiki Citation Creator

Purpose:

- demonstrate direct evidence citation
- prove quote provenance workflow
- show minimized quote plus metadata in an evidence block
- demonstrate broader intermediate reading before selecting final evidence

Typical evidence:

- minimized quote evidence from `wiki_quote_span` or `wiki_quote_search`
- broad context evidence from `wiki_fetch_page`, `wiki_read_context`, or `wiki_char_span` for intermediate reasoning
- URL
- character offsets
- combined source ranges when one evidence block contains multiple quotes

Typical response:

- short natural-language answer or paraphrase with inline evidence links and support IDs

Current local implementation:

- `wiki_search_pages` ranks local page fixtures and returns candidate span offsets.
- `wiki_fetch_page` exposes page metadata and a capped prefix.
- `wiki_find_relevant_spans` ranks sentence-level spans inside one page.
- `wiki_read_context` and `wiki_char_span` provide broader intermediate context.
- `wiki_quote_span` minimizes a requested source range to the smallest supporting sentence or adjacent sentence group.
- `wiki_quote_search` searches across pages for one or more minimized quote spans, including array queries and combined citations.

### 20.2 MCP Documentation Explorer

Purpose:

- demonstrate quote-grounded navigation over uploaded or local documents
- reuse the same source-text evidence pattern as the wiki and future web search examples
- test both prose documents and line-oriented documentation such as profiles, config notes, and structured text
- prove that broad reads and context windows remain intermediate while final answers cite minimized document quotes

Typical evidence:

- minimized quote evidence from `docs_quote_span` or `docs_quote_search`
- broad context evidence from `docs_read`, `docs_read_context`, or `docs_char_span` for intermediate reasoning
- document path
- character offsets into normalized document text
- combined source ranges when one evidence block contains multiple quotes

Typical response:

- short natural-language answer or paraphrase with inline evidence links and support IDs

Current local implementation:

- `docs_search` searches filenames and document text, returning ranked documents with candidate span offsets.
- `docs_read` exposes a capped document prefix.
- `docs_find_relevant_spans` ranks candidate answer spans inside one document.
- `docs_read_context` and `docs_char_span` provide broader intermediate context or manual paging.
- `docs_quote_span` minimizes known offsets to a final-evidence quote.
- `docs_quote_search` searches across documents for one or more minimized quote spans, including array queries and combined citations.

Manual simulation checks should include:

- a prose document query that avoids selecting Markdown headings as final evidence;
- a line-oriented document query that selects exact field lines rather than unrelated prose;
- a multi-quote answer spanning more than one document;
- confirmation that broad reads are not used as final support when a quote tool is available.

### 20.3 Future Basic Data Visualizer

Purpose:

- demonstrate code and artifact transparency
- expose generated plotting code and resulting chart
- use a predetermined dataset

Typical evidence:

- chart image
- generated code
- selected data preview
- metadata about filters or aggregation

### 20.4 Database Explorer

Purpose:

- demonstrate model-safe restricted visibility
- show SQL or dataframe operations plus results
- serve as the flagship long-term demo

Typical evidence:

- query text
- result preview such as `head(5)`
- execution metadata
- optional full result table in expanded view

Recommended database visibility:

- user sees real output preview and query
- model sees developer-selected projections such as schema, row counts, safe summaries, or obfuscated values
- UI states clearly that the model did not see all row-level data

Current database explorer test case:

- use a local SQL database file stored outside Git tracking
- generate test data using a committed Python script
- commit schema metadata, data dictionary, and generator code
- do not commit generated database files or generated data exports
- run all model-triggered query work in an isolated local SQL environment
- expose the database explorer as its own isolated `ToolSuite`

Current local SQL environment:

- use DuckDB for local analytical SQL and CTE-heavy query plans
- keep generated database files under `examples/database_explorer/data/`
- add generated database files, journals, and exports to `.gitignore`
- provide `python -m examples.database_explorer.cli generate-db` to rebuild the local database

Recommended generated dataset:

- create a synthetic business dataset with no real personal data
- include enough relationships to make multi-step analysis meaningful
- start with tables such as `customers`, `customer_segments`, `orders`, `order_items`, `products`, `regions`, and `refunds`
- include a data dictionary with column descriptions, semantic categories, sensitivity labels, and allowed operations
- include deterministic seeds so test runs can be reproduced

Model interaction policy:

- the database toolbox should be usable by a human operator without relying on hidden model behavior
- each tool should correspond to a clear, bite-sized restructuring operation that a human could choose, inspect, undo by branching, and combine with other blocks
- complex analysis should emerge from chaining transparent blocks, not from a single opaque "answer my question" tool
- the model should primarily interact through packaged reusable query blocks rather than free-form SQL
- examples of reusable blocks include select columns, filter rows, sort, aggregate, group by, pivot, join, limit, and preview query plan
- these blocks should resemble common Alteryx-style workflow steps
- each block should produce or update a query plan object
- the model should be encouraged to compose simpler blocks into a more complex query
- the model may see the generated SQL query text
- the model should not see raw query result rows unless a future explicit developer mode allows it

Recommended database tool set:

- `db_schema`: returns tables, columns, types, row counts, relationship hints, and data dictionary summaries
- `db_describe_table`: returns detailed metadata for one table, including column descriptions and sensitivity labels
- `db_start_query`: creates an empty query plan for a base table or approved join template
- `db_select`: chooses columns for a query plan
- `db_filter`: adds validated filters to a query plan
- `db_join`: adds one validated relationship join to an existing query plan and can be called repeatedly for custom multi-table paths
- `db_distinct`: returns a distinct list of selected columns
- `db_derive_column`: creates a new named column from a documented SQL function or operator
- `db_aggregate`: adds group-by and aggregate expressions to a query plan
- `db_pivot`: creates a pivot-style grouped result from approved dimensions and measures
- `db_sort`: adds ordering to a query plan
- `db_limit`: applies a row cap to a query plan
- `db_preview_sql`: renders the generated SQL without executing it
- `db_run_query`: validates and executes a query plan, returning user-visible results and model-visible metadata only
- `db_list_query_nodes`: lists or searches reusable query nodes created during the current tool-suite session
- `db_use_query_node`: creates a new branch query plan from a previously saved query node
- `db_search_results`: searches prior result metadata by user question, query purpose, tables, columns, and tags

Query-plan transformation tools should include a deterministic SQL preview in their model-visible output when the plan is renderable. Explicit `db_preview_sql` remains useful for audit and manual inspection, but it should not be required before `db_run_query` if the latest query-plan output already exposed the generated SQL.

Optional future tools:

- `db_write_sql`: accepts full SQL from the model behind stricter validation and disabled-by-default configuration
- `db_save_result`: persists a result artifact with question, query, metadata, and visibility policy
- `db_profile_column`: returns safe column summaries without exposing raw values
- `db_compare_results`: compares saved result artifacts
- `db_summarize_columns`: computes configured aggregate summaries across many columns, such as count, count null, count distinct, min, max, and average
- `db_union`: combines compatible query nodes or plans
- `db_materialize_node`: materializes a query node as a temporary table or view with an explicit expiry policy
- `db_save_view`: saves a vetted reusable query/view definition for later sessions

Query guardrails:

- allow only read-only SQL in v1
- require single-statement execution
- block `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `ATTACH`, `DETACH`, and unsafe pragmas
- apply default row and time limits
- allow only approved tables and columns from the data dictionary
- validate generated SQL with a parser where practical, falling back to conservative string checks only as a secondary defense
- store the generated SQL and validation outcome in evidence metadata
- block duplicate identical query executions when an existing result artifact can be reused

Result visibility:

- user-visible evidence should show query text, result preview, row count, column names, and execution metadata
- expanded user-visible details may include fuller results up to configured caps
- model-visible evidence should include the query text, table and column metadata, row count, result schema, safe aggregates if configured, and result artifact ID
- model-visible evidence should not include raw result rows by default
- every database evidence block should state which result parts the model did and did not see

Result artifact persistence:

- v1 may store result artifacts in session memory first
- the next step should persist result metadata locally, not necessarily full result rows
- each saved result should include the user question it was intended to answer, generated SQL, source tables, selected columns, row count, timestamp, evidence ID, and visibility policy
- saved metadata should be searchable by the model through a dedicated tool
- long-term persistence should be local-first and move to database-backed session storage later

Current implementation learning:

- packaged query blocks are easier to audit than full free-form SQL
- models need fully qualified column names or deterministic alias resolution
- model-visible tool errors must include safe recovery hints
- staged tool discovery reduces invalid tool calls
- generated database maintenance tools should be CLI/developer tools, not LLM tools
- database evidence benefits strongly from table renderers at the top level
- strict join templates are useful as safe starting points but become a capability trap when the answer requires crossing template boundaries
- model-facing query tools should expose the currently available tables and possible next joins after each planning step
- aggregate tools should avoid carrying stale raw selected columns into grouped SQL
- result rows hidden from the model protect visibility boundaries, but final responses may become vague if the model has no safe deterministic summary of the visible result
- repeated evidence-flagging should be treated as a controller issue and converted or blocked instead of spending more model turns
- node IDs are useful but not self-explanatory; query nodes need labels, parent IDs, source tool names, and enough graph context for the model to choose the right branch point

The database explorer now creates framework-level `query_result` artifacts from executed query plans. These artifacts can later be searched, embedded for RAG, or represented in a graph with nodes for questions, tables, columns, query plans, evidence blocks, and result artifacts.

Current database toolbox state:

- The current implementation supports schema inspection, table description, optional gated column statistics, query-plan creation, column selection, distinct lists, filters, repeated validated joins, grouped aggregation, pivot-as-aggregation, sorting, limiting, SQL preview, query execution, result metadata search, query-node listing, and query-node branching.
- Count, count-distinct, min, and max are available broadly by default. `sum` and `avg` remain metadata-guided. Developers can enable strict aggregation validation for tighter suites.
- Join templates can be treated as executable shortcuts or disabled as execution shortcuts while remaining useful documentation/examples.
- Query-plan tools emit executable CTE SQL and directed query graph metadata for audit and model reasoning.
- Query nodes persist in memory for the current tool-suite instance and record the tool plus arguments that created each node.
- `db_use_query_node` lets the model go back to a previous node and create a new query-plan branch with a fresh plan ID.
- Query execution now uses the CTE renderer, so the SQL shown in evidence is the same block-structured SQL that is executed.
- Query node persistence is session-memory metadata by default. An expiry timestamp can be attached through configuration, but physical temporary views/tables and cross-process persistence are future work.

Human-composability principle:

- Every model-facing data tool should also make sense as a human-facing block in a workflow builder.
- Tool outputs should explain what changed, what tables/columns are now available, what SQL would be generated, what node was created, and where the user/model can branch next.
- Tests should include realistic multi-step workflows rather than only unit-style single-tool checks. Example workflows should cover top-N product analysis, latest-period filtering, refund-to-product joins, branching from an earlier node, and reusing prior nodes.
- A human should be able to reproduce the LLM's work by reading the evidence blocks and replaying the same tool calls with the same arguments.

Known database toolbox pitfalls:

- **Template anchoring**: models may over-trust an initial join template and conclude a task is impossible when `db_join` could extend the plan. Tool documentation should emphasize "templates are starting points, not the full capability boundary."
- **Wrong branch point**: models may branch from the latest node even when they need to go back before a filter, aggregation, sort, or limit. Query-node lists should make parentage and transform labels obvious.
- **Late-node carryover**: branching from a node after sort/limit can accidentally preserve those constraints. The model needs clear guidance that `db_use_query_node` copies the whole plan state at that node.
- **Opaque node IDs**: IDs alone are not enough. The model needs labels, source tools, arguments, graph nodes, SQL, and parent links in the node summary.
- **Hidden result rows**: because the model cannot see raw rows, it can answer only from row count, schema, SQL, and deterministic summaries. If the final answer requires actual values, the tool should provide a model-safe projection such as top-N labels, aggregate values, or an explicit "values hidden from model" warning.
- **Aggregation expressiveness**: common questions require `count distinct`, date buckets, multi-stage aggregation, window functions, and aggregation over every numeric column. The current block set is useful but still below an Alteryx/dbt-style analytical toolbox.
- **Filter expressiveness**: users will ask for null checks, date ranges, latest periods, "contains", "starts with", and multi-condition logic. Filters should support these through structured operators rather than model-authored SQL strings.
- **Duplicate column names**: broad joins and `SELECT *` produce duplicate column labels. Selection, aliasing, and result display should avoid ambiguous output whenever possible.
- **Evidence/tool loops**: evidence flagging, duplicated tool calls, and repeated "continue" thoughts should be controller-guarded so weak models cannot spend the run budget on no-op state changes.
- **CTE verbosity**: executable CTE SQL is more faithful to the workflow graph but can be verbose. The UI should make graph nodes easy to scan and keep raw SQL in evidence details.

Recommended database toolbox roadmap:

1. Make the query plan internally node-native: every transform produces an immutable node whose SQL can be rendered as a CTE referencing parent CTE aliases.
2. Separate logical graph rendering from execution rendering, then make execution rendering optionally use the same CTE graph.
3. Add branch-safe transform tools: clone, rename, drop columns, derive columns, distinct, summarize, union, join nodes, and reset sort/limit/filter from a branch.
4. Add multi-stage aggregation support by allowing an aggregate node to become the parent of a later aggregate, filter, join, or derive node.
5. Add materialization controls: session temp view/table by default, configurable expiry, optional persisted view definition, and explicit developer policy for storing row-level results.
6. Add deterministic model-safe result summaries for common answers so the model can answer values without seeing arbitrary raw rows.
7. Add graph retrieval: list relevant nodes by question, table, column, source tool, branch ancestry, result artifact, or SQL fragment.
8. Add a SQL AST layer for more complex expressions and validation. `sqlglot` is a strong candidate if the project grows beyond simple renderers.

Developer configuration principles:

- `DB_STRICT_AGGREGATIONS=true` should enforce data-dictionary aggregation permissions exactly.
- With strict aggregation disabled, `count`, `count_distinct`, `min`, and `max` should be broadly available because they are core restructuring and deduplication tools.
- `DB_ENABLE_JOIN_TEMPLATES=false` should let templates act as documentation/examples while requiring the workflow to add joins explicitly with `db_join`.
- Future database suites with rich schemas should be able to choose between shortcut-heavy guided mode and freer Alteryx-style block composition.

Derived-column and function-tool design:

- Add a function catalog that is separate from the data dictionary. The catalog should list allowed SQL functions/operators, their descriptions, supported dialects, argument schemas, return type rules, examples, and safety notes.
- The model should not write arbitrary function SQL. It should call a structured tool such as `db_derive_column` with a function ID, typed arguments, and an output alias.
- Function arguments should support typed references:
  - `{"type": "column", "value": "orders.order_date"}`
  - `{"type": "literal", "value": "month"}`
  - `{"type": "number", "value": 7}`
  - `{"type": "expression_ref", "value": "derived_alias"}` for later multi-step expressions.
- Example function catalog entries:
  - `date_trunc(part, date_column)`: returns a bucketed date/time value.
  - `date_add(part, amount, date_column)`: returns a shifted date/time value.
  - `concat(values...)`: returns a string.
  - `lower(text_column)`, `upper(text_column)`, `trim(text_column)`: string cleanup.
  - `safe_divide(numerator, denominator)`: numeric ratio with null-on-zero behavior.
  - arithmetic operators such as `add`, `subtract`, `multiply`, and `divide`.
  - conditional `case_when` for controlled branching logic.
- `db_derive_column` should create a new query node and make the output alias available to later `db_select`, `db_filter`, `db_aggregate`, `db_sort`, and additional derive calls.
- Function docs should be available through model tools:
  - `db_list_functions`: compact list by category and input/output types.
  - `db_describe_function`: full documentation, argument schema, examples, and dialect rendering.
- Function rendering should be deterministic and dialect-aware. For DuckDB, `date_trunc('month', orders_order_date)` is valid; another backend may require different syntax.
- Function validation should check source column availability, argument types, literal enums, alias safety, and whether the function is allowed in the current suite.
- The graph should render derive nodes explicitly with the function name and output alias, and hover details should include the function arguments.
- Tests should include realistic derived workflows:
  - derive `order_month = date_trunc('month', orders.order_date)`, aggregate revenue by `order_month`
  - derive margin or ratio columns from existing numeric measures
  - derive normalized strings with `lower`/`trim`, then distinct or group by the result
  - derive a shifted date with `date_add`, then filter against it

## 20. Search Evidence Explorer

The search evidence explorer should be a separate example tool suite that demonstrates web retrieval with quote-grounded answers. The intended result is similar to an AI search summary, but every final answer must be supported by a genuine source quote displayed as evidence.

Core principle:

- the model should not answer from its own knowledge
- the model should not use search-result snippets as final evidence
- the model should answer only from quoted spans extracted from fetched source pages
- the quoted span should be as short as possible while still directly supporting the answer
- each quote should carry source URL, title, and stable character offsets into normalized extracted text

Recommended tool set:

- `web_search`: searches the web for the user question and returns ranked metadata. Inputs should include `query` and optional `num_results`, defaulting to 2.
- `web_fetch_page`: fetches a result URL, extracts readable text, normalizes it, and stores stable character indices.
- `web_find_relevant_spans`: ranks candidate passages within fetched page text for the current question.
- `web_quote_span`: accepts `page_id`, `start_char`, and `end_char`, then returns the smallest valid quote span. This should be the only evidence type accepted for final answer support.

Provider model:

- define a `SearchProvider` interface so the suite can swap providers without changing the evidence workflow
- support `GoogleJsonSearchProvider` for Google Programmable Search JSON API
- support `BraveSearchProvider` or `TavilySearchProvider` as alternate API-backed options if configured
- support `ManualSeedProvider` where the user or tests provide URLs directly
- support `MockSearchProvider` for deterministic tests
- optionally support `ExperimentalGoogleHtmlProvider`, disabled by default, for local experiments only

Direct Google result scraping should not be the default. It is technically possible, but brittle: Google result markup changes, bot detection is common, CAPTCHA and consent interstitials can appear, and automated scraping may violate terms. For no-key development, use `ManualSeedProvider` and `MockSearchProvider`. Those providers still prove the important workflow: fetch pages, extract text, select minimal spans, create quote evidence, and force final answers to cite quote evidence.

Quote minimization should be enforced by tools or controller rules, not only by prompt wording:

- default `max_quote_chars`, such as 500
- reject or shrink quotes that include unrelated neighboring paragraphs
- return a smaller candidate when the requested span is too broad
- require final support IDs to refer to `web_quote_span` evidence, not search or fetch evidence
- store full fetched text in raw/user-visible evidence details while giving the model only capped projections and candidate spans
- preserve exact character offsets against the normalized extracted text

Typical final evidence block:

```json
{
  "source_title": "Example source title",
  "url": "https://example.com/page",
  "page_id": "page_abc123",
  "start_char": 1842,
  "end_char": 1927,
  "quote": "minimal quoted text here",
  "quote_char_count": 85
}
```

The top-level renderer should show the source title, domain or URL, quote, and character range. Expanded evidence should show search metadata, fetch metadata, extraction diagnostics, candidate spans, and raw audit details.

Search API options:

- Google Programmable Search JSON API is the cleanest Google-backed path and has a small free daily quota.
- Brave Search and Tavily may be easier to configure depending on current pricing and quotas.
- SerpAPI is convenient but usually mainly paid.
- Manual and mock providers should be included even when an API provider exists, because they make tests deterministic and keep the quote-evidence pipeline usable without external credentials.

Suggested dependencies for a proof of concept:

- `httpx` for fetching
- `beautifulsoup4` as a simple fallback extractor
- `trafilatura` or `readability-lxml` for better article extraction
- optional `rank-bm25` or a simple deterministic lexical scorer for span candidates

Acceptance tests:

- search defaults to two results
- manual/mock provider works without credentials
- fetched text has stable character indices
- `web_quote_span` returns text exactly matching the normalized source substring
- over-broad quote requests are rejected or minimized
- final response is blocked when no quote evidence is flagged, if `force_evidence` is enabled
- search snippets cannot be flagged as final answer evidence
- multiple quote spans can support synthesis, but each quote remains minimal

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

The database explorer should move from a mutable query-plan object toward an immutable directed graph of query nodes.

Near-term:

- persist query-node metadata beyond a single tool-suite instance
- store node lineage, source tool, tool arguments, generated executable CTE SQL, graph metadata, expiry, and visibility policy
- let the model list, search, reuse, and branch from previous query nodes
- make query-node summaries compact enough for model context but detailed enough to avoid wrong-branch selection
- avoid showing duplicate SQL blocks when executable CTE SQL is already the SQL used

Medium-term:

- continue tightening parity between executable CTE SQL and the displayed directed graph
- optionally materialize selected nodes as DuckDB temporary views or temporary tables
- expire materialized nodes at session end by default
- support developer-configured longer expiry for selected views or metadata
- add view-definition persistence without automatically persisting row-level results
- add node-level cache invalidation when source data, schema metadata, or visibility policy changes

Longer-term:

- support joining two existing query graphs by selected nodes
- support reusable query/view libraries similar to dbt models
- support graph-level optimization, such as pruning unused nodes and merging compatible transforms
- allow controlled promotion from temporary node to named reusable view
- expose lineage from final answer claims to response support, evidence, result artifact, query node, source columns, and source tables

The default safety posture should remain local-first and read-only. Physical materialization should be an explicit tool behavior with visible metadata, not a silent side effect of every planning step.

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

### 25.1 Wiki Example

User asks:

```text
What does differential geometry study? Give me a minimal quote.
```

Possible loop:

1. User input block is created.
2. Progress summary says the model is looking for the relevant page and quote.
3. The compact tool cards show available wiki tools.
4. If needed, `search_tools` returns full wiki tool docs and examples.
5. `call_tool` runs `wiki_search_pages` with short search terms such as `differential geometry smooth manifolds`.
6. The model uses candidate span offsets to choose whether to read broader context with `wiki_char_span` or quote directly.
7. `call_tool` runs `wiki_quote_span` or `wiki_quote_search`.
8. Evidence block is created with minimized quote text, URL, character range, and citation metadata.
9. Model emits `respond` with support IDs and optional inline evidence markers.

Rendered result:

- evidence block with minimized quote, URL, character range, and metadata expansion
- response block with short natural-language answer and evidence links

The user can compare the model's answer against the quote.

### 25.2 Database Example

User asks:

```text
Which customer segment had the highest revenue last quarter?
```

Possible loop:

1. User input block is created.
2. Progress summary updates.
3. `search_tools` inspects the database tool group.
4. `call_tool` runs `db_schema` or `db_describe_table` to inspect model-safe metadata.
5. `call_tool` composes a query plan using reusable blocks such as `db_start_query`, `db_filter`, `db_aggregate`, and `db_sort`.
6. Each query-plan tool output includes a reusable query node with parentage, source tool, arguments, generated executable CTE SQL, and graph metadata.
7. If the model needs to revise the workflow, it can call `db_list_query_nodes` and `db_use_query_node` to branch from a previous node.
8. The latest query-plan tool output includes generated SQL; optionally `call_tool` runs `db_preview_sql` for an explicit audit step.
9. `call_tool` runs `db_run_query`, which validates the generated SQL and executes it in the isolated local database.
10. Evidence block stores query text, execution metadata, user-visible result preview, and model-visible result metadata.
11. Tool exposes only a model-safe projection to the model; raw result rows remain hidden from the model.
12. Optional result metadata is saved for later search.
13. Model flags evidence and responds.

Rendered result:

- visible evidence with query text and preview table
- expanded evidence with full details and intermediate steps
- response with natural-language answer
- visibility note that the model saw a restricted data projection

Expected model-visible result after query execution:

- generated SQL text
- query plan ID and result artifact ID
- source tables and columns used
- result row count
- result schema
- validation status
- optional deterministic safe summaries
- explicit note that raw row-level values were not visible to the model

Expected user-visible result after query execution:

- generated SQL text
- query validation details
- preview table
- row count and execution metadata
- expanded result table up to configured caps
- result artifact metadata and intended user question
- reusable query-node ID and parent node ID

### 25.3 Search Evidence Example

User asks:

```text
What changed in the latest Python release?
```

Possible loop:

1. User input block is created.
2. Progress summary says the model is searching for source-backed evidence.
3. `call_tool` runs `web_search` with `num_results=2`.
4. `call_tool` runs `web_fetch_page` for one or more result URLs.
5. `call_tool` runs `web_find_relevant_spans` to locate candidate answer passages.
6. `call_tool` runs `web_quote_span` with the smallest character range that directly supports the answer.
7. Controller or tool marks the quote evidence as eligible final evidence.
8. Model responds using only the quoted evidence.

Rendered result:

- final evidence block with source title, URL, minimal quote, and character range
- expandable evidence details with search result metadata, fetch/extraction metadata, candidate spans, and raw audit data
- response block with a concise answer and support link to the quote evidence

Expected model-visible quote evidence:

- source title
- source URL or domain
- normalized quote text
- start and end character offsets
- visibility note explaining that the quote is the supportable source text

Expected model-invisible or compacted data:

- full fetched page text after initial extraction, except through quote or candidate-span tools
- raw HTML by default
- search-result snippets as final support

## 26. Minimal Implementation Plan

### Phase 1: Framework Skeleton

- define Pydantic schemas
- define block models
- implement session store
- implement controller loop
- implement Groq adapter
- implement tool base classes
- create Jinja2 notebook UI shell

### Phase 2: Wiki Test Case

- implement wiki evidence tools
- validate quote provenance workflow
- test evidence promotion
- test progress summary behavior

### Phase 3: Visualization Test Case

- add fixed dataset tool
- add plotting tool
- render chart evidence
- expose generated code and data preview

### Phase 4: Database Test Case

- add a generated local SQL fixture database
- commit the generator script, schema metadata, and data dictionary
- keep generated database files and query exports out of Git
- add schema-aware database tools
- add Alteryx-style reusable query-building blocks
- add query-plan objects and SQL rendering
- add directed query-node metadata and branch-from-node tooling
- add read-only SQL validation and execution guardrails
- add restricted model visibility projections that hide raw result rows
- add user-visible result previews and expanded result evidence
- add duplicate/equivalent query detection where practical
- add session-memory result artifact metadata with a search tool
- test query transparency, visibility partitioning, and evidence drill-down
- defer full free-form SQL writing until packaged query blocks are stable

### Phase 5: Search Evidence Test Case

- add a `search_evidence_explorer` tool suite
- implement `ManualSeedProvider` and `MockSearchProvider` first so the quote workflow can be tested without external credentials
- add optional API-backed providers such as Google Programmable Search JSON API, Brave Search, or Tavily
- implement web page fetching and readable text extraction
- normalize extracted text and preserve stable character offsets
- implement candidate span ranking
- implement `web_quote_span` with quote minimization and max-length enforcement
- require quote-span evidence for final answers when `force_evidence` is enabled
- render quote evidence with source title, URL, quote, and character range
- test that search snippets and broad fetched pages cannot be used as final evidence

### Phase 6: Internal Refinement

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
- isolated example tool suites for wiki, visualization, and database use cases

This approach keeps the familiar behavior of tool-enabled LLMs while adding the audit layer that makes the framework distinct. The highest-risk contract is the one between tools, visibility partitions, evidence blocks, logs, and model-visible context. That contract should be implemented and tested before expanding the tool suite.
