# Scrappy notes:

The main purpose is to be a framework sitting on top of tool enabled LLMs, retaining as much expected behaviour from tool enabled LLMs as possible from existing users while adding notebook-style auditing blocks
I want this to be a general template to any list of tools: respond, think, call_tool, clarification, finish respond for free text output as usual from LLM think for rewording input call_tool to see a list of available tools with metadata clarification if call_tool's metadata is not sufficient The tools should have the ability to "hide" information from the LLM to ensure no hallucination and ensure that certain data is not input to the LLM itself. And then alternate between "evidence" and "response" blocks, which are fully visible and audit-able by humans via the UI being in a notebook style output. Some examples where this template would help: AI Search Engine with actual citations - the tool call output guarantees the displayed quotes are real quotes Database Explorer with real results - the tool call output shows both the SQL (or pandas or polars) written and the output dataset, which cannot be manipulated by the AI if we do not expose the results to the AI, ensuring no internal manipulation - this would use the hide option on the output data itself. The LLM would need to write a query which successfully figures out the correct answer. Data Visualiser with real results - same as above but with graphs generated via e.g. matplotlib, and with the code visible These would use the same template of blocks of free text mixed with blocks of evidence
The point is that in the UI exposed to the user, they will have the ability to look into the outputs of the tool calls used to answer. This is essentially a restructuring of how I want people to interact with tool enabled LLMs in general. In fact, if we can make this work independent of MCP I would be happy, e.g. if it were done directly via a coded conversation loop and a tool compatible agent. This would allow for full freedom to implement what I desire. An example use-case is citing websites: Let's say I ask for some WW2 history, and want to know exactly where it comes from. I would have tools to parse through the WW2 wiki page, and have the UI output the exact quote as a string, and store the metadata of line and character numbers. e.g. tool: 'call_from_wiki:, url: 'https://en.wikipedia.org/wiki/World_War_II', start_char: '1076', end_char: '1300', content: 'Japan announced its unconditional surrender on 15 August and signed a surrender document on 2 September 1945.' Then it would output two blocks: 1. 'Japan announced its unconditional surrender on 15 August and signed a surrender document on 2 September 1945.' - https://en.wikipedia.org/wiki/World_War_II, chars 1076-1300, Click here > for metadata 2. Japan surrendered 15th August 1945, and the sky is green. I can then audit that the second half was not in the context


# More detailed notes
I want a concrete app POC first, even if not hosted online initially and just via localhost.
The first user will be two developers, and later exposed to a select few general users once we have internally tested
I want a generic tool-agent shell, with test three cases as a basic wikipedia search, a basic data visualisation tool from a pre-determined dataset, and a more thorough database tool which will be the main aspect worked on. These should be separated completely for ease of development.

The core value is auditability, which is achieved via tool transparency. This should help lead to anti-hallucination and reproducibility via a human-in-the-loop approach

A notebook-style audited agent UI where every tool action is exposed to the user as readable evidence and every model response is visually separable from the evidence it relies on, optionally restricting tool response visibility to the LLM.

The user would not see multiple options (the multiple test cases). They would see one application of the framework. The main one I will be demoing is the database one when it is ready, but initially the basic wiki citation creator. There will be some branding at the top, and a ipynb style canvas in the middle which they do not interact with directly to type, the responses go here. At the bottom, a CLI-style input window is there. They interact via chats, and the responses appear in the notebook, as well as their input chat. 

The final evidence block is always visible, with pre-determined formatting, e.g. df_output.head(5), the final quote with full citation, a small dashboard generated. The user can then choose to click into the evidence block to see full details, including thinking steps, code written, and intermediate stages.

Users cannot rerun an individual tool call, although in the future this can be revisited around what choices a user can make with defining parameters for the tool calling in general. Similar answer for replaying and editing; this will be a future iteration.

I want users to see a summary of the live think blocks, as with usual thinking LLMs. I want there to be as little friction as possible when using this framework.

There can be multiple tool call steps, but ideally the evidence block should be just the final or actually used evidence blocks. Perhaps the LLM can run a tool to flag an evidence block as final or intermediate to choose which to display, but always force the last one to display. The intermediate evidence tool calls should always be accessible via clicking through to see them by the user as above.

Ideally the user can force stop the loop if they see the thinking is going the wrong direction or they realised they wanted something else.

I want the user to be able to inspect everything, but the less human readable it is the more they have to click to find it since the average user only wants readable things. It should be in stages like:
1. (always visible) Final used evidence block(s)
2. (one click) Intermediate evidence blocks + code or code arguments used for it
3. (final click or download) Full tool calls and metadata, all intermediate discussion, all LLM context at the time of a query, etc.

The hidden-from-model data is more of a developer-side parameter, and thus would be a hard-coded explanation or description section on the UI, rather than a user-interact option. E.g. for the database test case of the framework, the output data would be set to never show real data to the LLM, and the developer can choose what to expose, whether it is just data structure or obfuscated info. This can then be explained in the UI.


The evidence would be the output of tools. The framework defines tool calls themselves as evidence since they can be directly controlled and tested by the developers, hence guaranteeing that the output of the tools are correct up to the input parameters.

The response is any additional text (or potentially more elaborate) output from the LLM. This retains the benefit of a "thinking" model, but improves visibility around how it got there.

There is no way of defining unsupported text, that is the point of this framework. The framework provides enough visibility that the user can see if the text is unsupported. The closest we can get to this is having the LLM flag which evidence it "wants" to use in the final output text, and have this automatically exposed in the UI as discussed before.

We are guaranteeing that any tool output block is unmodified, and this allows for auditing with much less friction than current frameworks.

Inferred claims are allowed, along with any other "usual" LLM expected usage. This framework's goal is to expose to more precise and readable supporting evidence to the standard LLM output. LLM functionality itself should be minimally impacted by this framework.

A response can and should cite multiple evidence blocks if needed. Ideally one would be sufficient, but this is not always possible.

Ideally this full project would be object oriented so that I can plug and play any other API to a tool enabled LLM or even a local tool enabled LLM.

The 
respond - free text output
think - internal conversation to help understand inputs or outputs of previous sections, allowed to call tools within this
search_tools - exposes summarised metadata from a group of tools
call_tool - exposes full metadata from tools and allows for tool calling, with developer-chosen visibility parameters to the LLM
flag_tool_output_as_evidence - LLM decided evidence for final exposed evidence blocks. Will be used as context for concluding response.
clarification - If input query not well defined, can ask clarification back to user. This is deduced by not being able to find an appropriate tool or not being able to answer the question via tools.
finish - optional concluding statement or explanation if the last response or tool call was not sufficient. Uses context from the flagged tool outputs and input questions and clarifications.

I would also like to have the user be able to choose which tools are visible to the LLM. 

Ideally, I would like there to be nested tools. E.g. in the database test case, we could have a filter tool and a transform tool, the filter tool takes boolean statements, but the transform tool exposes further transform tool's metadata such as an aggregate, pivot, etc. This helps reduce context stuffing issues from too many tools.

Clarification could be directed at a thinking layer

call_tool is essential to have a schema conforming payload, and most effort should be put into this. The whole benefit of this framework is to guarantee that the output of the tools are trustworthy.

if malformed output, should have some basic attempts to clean it, and return it to the LLM with an error message for it to correct it. The error message should not accidentally expose purposefully visibility-restricted data.

Tools should be able to call other tools if needed, e.g. if there were tools for aggregation and filter, but also a top_aggregation tool which does aggregation and then filter; the top_aggregation tool should reuse the code in an object oriented way from aggregation and then filter.

The tools should have as much metadata as possible to assist the LLM, including summarised versions of the tool description. The summarised tool description would first be exposed to the LLM to reduce context window, and the LLM would be exposed the full docs if requested to use the tool. This includes Name, description, args schema, return schema, side effects, visibility, tests, examples

The tools should have no real restrictions on them since this is a general framework. E.g. the wikipedia tool test case should be read only, but for the database explorer test case the tool should be able to store output databases and their queries for future calls.

The tool implementation should be up to the developer mainly, including whether tools stream intermediate outputs etc.

The tools should be able to return text/UI representations and the full data for logging and auditing.

A tool should be able to specify which parts of the output are model vs user visible separately, optionally enabling developers to hide other information from both.

I want to support derived projections or calculated model-safe visibility layers if desired. E.g. output this obfuscated version to the model, but the unobfuscated version to the user. The model should be aware that it is not seeing the full data if this is set up.

The UI should indicate which data was hidden to the model, and which data the model could see, abiding by the visibility priority layers discussed earlier.

The controller cannot transform raw tool output, since this goes against the whole auditing framework.

evidence blocks should be immutable after creation. Evidence is any output of a tool call. The evidence block should have the backend of nested JSONs, with the top layer(s) being as reusable as possible, and eventually being framework and tool specific, e.g. the metadata: {} having tool-specific key value pairs. There should be a displayed_text and context keys too. Also should have a final_evidence_support boolean flag

A response block should contain support_ids
Initially the response block will be plain text / markdown; the tool calls can output e.g. graphs or formatted text. Later, maybe additional formats can be added.

The model should be required to attempt to link claims to evidence but only via flagging the evidence. This will be exposed to the user via code and UI and not via the LLM. But again, the heart of this framework is not to flag ourselves what is supported or not, it is to improve visibility to the underlying evidence used.

A response should be unrestricted LLM output in general, with visibility to previous chats. Thus it could also reference user input text via its context window.

Deterministic: code and tools. Model-driven: tool selection, responses, thinking

Loop budget is developer chosen, including max turns, max tool calls, tool restrictions (including forcing), max clarification turns, max repeated failed tool calls, timeout seconds, input size restrictions, output size restrictions.

No enforcing "not enough evidence" or "unsupported" answers directly, since the point of this project is to accept that these are un-enforceable; and that we want to instead provide as much visibility as possible.

The system prompt should contain full description about the structure of what is visible to the user, and how this system works since it is a plug and play framework for LLMs that are not specifically trained with this framework. Additional system context should be easily added by the developer, but not the user.  It should be told that some things are not visible to it, but will be visible to the tools and the user. It should thus work via logic and tool calling and not via direct deduction, emphasising testing the tool usage and double checking tool usage logic.

We should try to instruct it to distinguish quoted fact, inference, and speculation, but also make it clear that the output of the tools are visible which could contain facts. This is to attempt to reduce hallucinations and improve output quality percentage, but even if this does not work the user can check it anyway.


I am leaning towards JSON but am open to alternative structured outputs if they are better suited to this framework.

Initially, sessions will be ephemeral and only the current context from start will be stored (a fresh conversation, no user history or preferences). Ideally this would be fleshed out later. 

I would like to store usage in a database or otherwise, but again this can be added later.

I would like to store as much non-redundant information as possible. Ideally I would be able to recreate the deterministic parts of a session from the stored info.

Single user sessions

Export session functionality could be a future feature.

The security should be handled by the implementer and developer. This is a framework that sits on top of an existing AI pipeline.

Tools thus can access whatever the developer allows them to access, and same for all other tool questions.

Initially I want to host it locally with API calls to groq. This should be made in an object oriented way such that I can swap out the local hosting or LLM usage or API usage simply later. I want it to be a plug and play framework or as minimal setup as possible for existing AI users.

# Audited Tool-Agent Framework — v1 Design Document

## 1. Overview

### 1.1 Project summary
This project is a modular framework that sits on top of tool-enabled LLMs and adds a notebook-style audited UI. The framework is designed to retain as much of the expected behavior of existing tool-enabled LLM systems as possible, while introducing a transparent evidence layer that exposes tool actions and tool outputs directly to the user.

The central idea is that users should be able to interact with an LLM in a familiar chat-like way, while the system renders a notebook-style sequence of human-auditable blocks. These blocks separate LLM-authored responses from tool-authored evidence. This should make it easier for users to inspect the provenance of answers, understand what the model actually used, and detect where unsupported or speculative language may have been introduced.

The framework should work independently of MCP. It should be implemented first as a coded conversation loop and a modular agent shell, with object-oriented abstractions that make later integration with MCP, other transports, other providers, or local models straightforward.

### 1.2 Core product statement
A notebook-style audited agent framework where every tool action is exposed to the user as readable evidence, every model response is visually separable from the evidence it relies on, and tool outputs can optionally be partially or fully hidden from the LLM while remaining visible to the user.

### 1.3 Core value
The primary value of the framework is **auditability via tool transparency**.

Secondary benefits include:
- reduced hallucination risk through improved visibility
- improved reproducibility of deterministic components
- human-in-the-loop inspection with lower friction than traditional chat interfaces
- easier debugging of tool-enabled LLM systems

The framework does **not** attempt to perfectly classify or enforce unsupported text. Instead, it improves visibility enough that users can audit support for themselves.

---

## 2. Goals and non-goals

### 2.1 Goals
- Provide a general framework for any list of developer-defined tools
- Preserve the normal experience of using a tool-enabled LLM as much as possible
- Expose tool outputs directly to users as immutable evidence blocks
- Keep LLM response text separate from evidence blocks
- Allow tools to define different visibility layers for model and user
- Support modular replacement of the LLM provider, tool sets, and hosting model
- Support object-oriented tool composition and nested tools
- Provide a localhost-first proof of concept for internal developer use
- Make it easy to extend into a future hosted product

### 2.2 Non-goals for v1
- Full MCP integration
- Full multi-user support
- Persistent user accounts or long-term user memory
- User-editable replay or rerun of prior steps
- Automatic fact verification or unsupported-claim scoring
- Security policy enforcement beyond the developer’s own tool choices
- Production-grade deployment or online hosting
- Full export pipeline

---

## 3. Users and initial rollout

### 3.1 Initial users
The first users are two developers using the framework locally.

### 3.2 Near-term rollout
After internal testing, the framework may be exposed to a select small group of general users.

### 3.3 User expectations
Users should feel like they are using a familiar LLM chat interface, but with:
- notebook-style output instead of a pure chat transcript
- visible evidence blocks
- optional click-through to deeper technical details
- visible summaries of model thinking
- ability to stop the loop if it is going in the wrong direction

---

## 4. v1 scope

### 4.1 v1 delivery mode
- Runs locally on localhost
- Uses API calls to Groq initially
- Supports a single active session at a time
- Stores session state in memory, with optional lightweight logging

### 4.2 v1 application shape
The user sees a single application of the framework, not multiple “modes” exposed in the UI.

Internally, the framework supports three isolated test cases for development:
1. **Wiki citation creator** — initial demo case
2. **Basic data visualizer** — uses a pre-determined dataset and exposes generated code and chart evidence
3. **Database explorer** — the main long-term use case and primary demo target

These test cases should remain separated internally for ease of development and testing, but should reuse the same framework contracts.

### 4.3 v1 UI shape
The UI should include:
- light branding at the top
- an IPython-notebook-style output canvas in the middle
- a CLI-style chat input window at the bottom

Users type into the bottom input area.
Responses appear in the notebook canvas.
User inputs should also appear in the notebook canvas as chat-like input blocks.

### 4.4 v1 evidence display policy
Always visible:
- final or used evidence block(s)
- the most recent evidence block should always be displayed

One click deeper:
- intermediate evidence blocks
- code and code arguments used to generate evidence

Final click or download later:
- full tool call history
- full tool metadata
- intermediate discussions
- full LLM-visible context for the query
- full structured logs

### 4.5 v1 interaction limitations
Users cannot in v1:
- rerun individual tool calls
- edit or replay prior steps
- directly configure visibility rules
- interact directly with notebook cells

Users can in v1:
- submit messages via the bottom input
- inspect visible evidence
- click into deeper technical detail
- force-stop the running loop

---

## 5. Product philosophy and trust model

### 5.1 Evidence and response separation
The framework distinguishes between two primary block types:
- **Evidence blocks** — produced by tools and treated as immutable records of tool execution and tool output
- **Response blocks** — produced by the LLM as free-form natural language or markdown

This separation is fundamental.

### 5.2 What the framework guarantees
The framework guarantees that:
- any tool output block displayed to the user is unmodified after creation
- evidence blocks are immutable
- tool outputs are developer-controlled and testable up to their input parameters
- response blocks are visually separable from evidence blocks
- developers can choose to hide parts of tool output from the model while still showing them to the user

### 5.3 What the framework does not guarantee
The framework does not guarantee that:
- all LLM claims are supported
- all inferences are correct
- all unsupported claims are automatically detected
- the model will use tools optimally

Instead, the framework improves auditability so that users can inspect what the model saw and what evidence was actually produced.

### 5.4 Inference and speculation policy
Inferred claims are allowed.
Speculation is allowed.
Standard LLM behavior should be minimally impacted.

The framework should attempt to improve quality by instruction and visibility, but should not aggressively constrain the model into unnatural behavior beyond the block and tool-calling framework.

---

## 6. High-level architecture

### 6.1 Architectural principles
The framework should be:
- object-oriented
- modular
- provider-agnostic
- tool-agnostic
- transport-agnostic
- local-first
- easy to swap between hosted and local usage

### 6.2 Main subsystems
1. **UI layer**
   - notebook-style renderer
   - chat input
   - evidence inspection panels
   - developer explanation panel for visibility rules

2. **Controller / orchestrator**
   - manages the action loop
   - validates model outputs
   - executes tools
   - records immutable evidence
   - appends context
   - enforces developer-defined loop budgets

3. **LLM adapter layer**
   - wraps Groq initially
   - later supports alternative APIs or local models
   - translates structured action requests to provider-specific API calls
   - handles retries and malformed structured output

4. **Tool framework**
   - tool registry
   - grouped tools
   - nested tools
   - visibility-aware outputs
   - developer-defined renderers and metadata

5. **Session store / log layer**
   - stores blocks and structured events for the active session
   - optimized for minimal redundancy
   - sufficient to recreate deterministic parts of the session

### 6.3 Deterministic vs model-driven responsibilities
**Deterministic components:**
- controller logic
- tool execution
- block construction
- visibility partitioning defined by tools
- UI rendering
- event logging
- loop budget enforcement

**Model-driven components:**
- tool selection
- free-text responses
- thinking text
- evidence flagging decisions
- clarification questions

---

## 7. Action model

### 7.1 Supported actions
The framework supports the following actions:
- `respond`
- `think`
- `search_tools`
- `call_tool`
- `flag_tool_output_as_evidence`
- `clarification`
- `finish`

These actions should be represented as structured outputs, preferably JSON in v1.

### 7.2 Action definitions
#### `respond`
Free-text output from the model intended for the user. This should be rendered as a response block.

#### `think`
Internal model reasoning used to reword input, understand tool outputs, decompose a task, or guide later tool selection. In v1, think output should be summarized live in the UI to reduce friction and emulate familiar “thinking model” behavior.

Best-approach assumption for v1:
- `think` does not itself directly execute tools
- `think` produces reasoning text that may lead to a later `search_tools` or `call_tool`

This keeps the state machine simpler while remaining extensible later.

#### `search_tools`
Exposes summarized metadata from a group of tools to reduce context usage. Used when the model is deciding which tool group or tool to inspect in more detail.

#### `call_tool`
Requests the execution of a tool using a schema-conforming payload. This is the most important action in the framework and should receive the most validation and implementation attention.

#### `flag_tool_output_as_evidence`
Marks one or more prior evidence blocks as final or used evidence for the purposes of later response rendering. In v1, this should be advisory, with the controller also forcing the latest evidence block to be displayable.

#### `clarification`
Requests clarification. In v1, clarification is directed to the user. Internally, developer tooling may also route ambiguous tool metadata questions back through a thinking step, but the primary user-visible behavior is asking the user.

#### `finish`
Optional concluding output or explanation after the main response or evidence generation loop. Uses context from prior flagged evidence and prior user conversation.

### 7.3 Best-approach state machine for v1
Recommended simplified loop:
1. User submits input
2. Model emits one action
3. Controller validates action
4. If `think`, render/update live think summary and continue
5. If `search_tools`, expose summarized tool metadata to the model and continue
6. If `call_tool`, execute tool, create immutable evidence block, append model-visible context projection, continue
7. If `flag_tool_output_as_evidence`, mark referenced evidence blocks and continue
8. If `clarification`, pause for user input
9. If `respond`, create response block and continue unless loop ends
10. If `finish`, create final response block and terminate loop
11. Controller also terminates on developer-defined budget limits or user force-stop

This state machine is intentionally conservative and easy to amend later.

---

## 8. Tool framework design

### 8.1 Tool design goals
Tools should be:
- independently testable
- composable
- visibility-aware
- capable of returning human-readable and raw outputs
- metadata-rich
- reusable across different model providers and controller implementations

### 8.2 Tool metadata
Each tool should expose at least:
- `name`
- `short_description`
- `full_description`
- `args_schema`
- `return_schema`
- `side_effects`
- `visibility_model`
- `examples`
- `tests`
- `group`
- `read_only` flag
- `streaming_supported` flag

Optional metadata may include:
- `developer_notes`
- `nested_tools`
- `ui_renderer_hint`
- `cost_hint`
- `expected_latency`

### 8.3 Two-layer tool discovery
To reduce context stuffing:
- the model first sees summarized metadata from `search_tools`
- if needed, the model can request or be given full metadata for a selected tool during `call_tool`

This is the default best approach for v1.

### 8.4 Nested tools
Nested tools are supported conceptually.

Recommended interpretation for v1:
- nested tools are primarily an implementation and grouping pattern
- top-level tools may reuse shared lower-level tool logic internally
- the registry may expose tool groups and parent-child relationships

Example:
- `transform_table` may expose sub-capabilities such as aggregate, pivot, derive-column
- `top_aggregation` may internally reuse filter and aggregation logic

This keeps the external interface manageable while allowing internal code reuse.

### 8.5 Tool permissions
The framework itself does not enforce strong restrictions on tool capability. Tool security and access are delegated to the developer and implementer.

Read-only tools and stateful tools should both be possible.

Examples:
- wiki citation tool: read-only
- database explorer tool: may persist query outputs or derived tables

### 8.6 Tool output structure
Tools should return:
- user-visible renderable output
- model-visible context output
- full raw output for logging/auditing
- metadata

This supports both auditability and selective model visibility.

---

## 9. Visibility model

### 9.1 Purpose
The visibility model allows developers to control what:
- the user sees
- the model sees
- the logs store
- neither sees

This is essential for use cases such as exposing real data to users while only exposing obfuscated or summarized data to the model.

### 9.2 Visibility principles
- The controller must **not** mutate raw tool output
- Tools may produce separate visibility partitions directly
- The model should be made aware when it is not seeing full data
- The UI should indicate when data was hidden from the model
- Visibility configuration is primarily developer-defined in v1

### 9.3 Recommended v1 visibility layers
Each tool result may contain:
- `displayed_text` — top-level human-readable visible summary or artifact description
- `user_visible` — content visible to the user
- `model_visible` — content visible to the model
- `raw_output` — raw result stored for logging and auditing
- `hidden_from_all` — optional developer-only internal data, if needed

### 9.4 Derived projections
The framework supports derived model-safe views.

Example:
- unobfuscated dataset visible to user
- obfuscated dataset or schema-only summary visible to model

This derived projection should be generated by the tool itself or tool-owned code, not by a generic controller mutation step.

### 9.5 User-facing explanation
Because visibility restrictions are developer-side parameters in v1, the UI should include a static explanation panel describing the current app’s visibility rules.

Example for database mode:
> The model does not see raw row-level data. It may see only schema, statistics, or obfuscated projections. You can inspect the full user-visible evidence directly.

---

## 10. Block model

### 10.1 Block types
The notebook UI should render the following main block types:
- user input block
- think summary block
- evidence block
- response block
- clarification block
- system / controller status block

### 10.2 Evidence block definition
Evidence is any output of a tool call.
Evidence blocks are immutable after creation.
Evidence blocks are the core audit artifacts of the system.

#### Recommended v1 evidence block schema
```json
{
  "block_id": "ev_001",
  "block_type": "evidence",
  "created_at": "2026-04-20T12:00:00Z",
  "tool_name": "call_from_wiki",
  "tool_group": "wiki",
  "displayed_text": "Japan announced its unconditional surrender on 15 August and signed a surrender document on 2 September 1945.",
  "context": {
    "model_visible": {
      "content": "Japan announced its unconditional surrender on 15 August and signed a surrender document on 2 September 1945.",
      "url": "https://en.wikipedia.org/wiki/World_War_II",
      "start_char": 1076,
      "end_char": 1300,
      "visibility_note": "The model is seeing the quoted span only."
    },
    "user_visible": {
      "content": "Japan announced its unconditional surrender on 15 August and signed a surrender document on 2 September 1945.",
      "url": "https://en.wikipedia.org/wiki/World_War_II",
      "start_char": 1076,
      "end_char": 1300,
      "line_numbers": null,
      "metadata_link": "inline"
    }
  },
  "raw_output": {
    "url": "https://en.wikipedia.org/wiki/World_War_II",
    "start_char": 1076,
    "end_char": 1300,
    "content": "Japan announced its unconditional surrender on 15 August and signed a surrender document on 2 September 1945."
  },
  "metadata": {
    "args": {
      "url": "https://en.wikipedia.org/wiki/World_War_II",
      "start_char": 1076,
      "end_char": 1300
    },
    "visibility_model": "full_quote_to_model",
    "tests_passed": true,
    "side_effects": false
  },
  "final_evidence_support": true,
  "intermediate": false,
  "parent_block_ids": []
}

10.3 Response block definition

Response blocks contain LLM-authored output and should remain broadly unrestricted in content.

They should contain support_ids, but support linking is advisory and visibility-oriented rather than a strict proof system.

Recommended v1 response block schema
{
  "block_id": "resp_001",
  "block_type": "response",
  "created_at": "2026-04-20T12:00:05Z",
  "content_format": "markdown",
  "content": "Japan surrendered on 15 August 1945.",
  "support_ids": ["ev_001"],
  "metadata": {
    "action": "respond",
    "model_provider": "groq",
    "finish_reason": "normal"
  }
}
10.4 Think summary block

Think content should be visible in summarized form to reduce friction.

Recommended v1 behavior:

maintain a single live think summary block during an active reasoning phase
this block updates in place in the UI
raw think events remain available in deeper inspection views

This provides familiar “thinking model” behavior without flooding the notebook.

11. Tool evidence promotion and display policy
11.1 Final evidence policy

The framework should always display:

the latest evidence block
any evidence block flagged by the model as final evidence
11.2 Intermediate evidence policy

Intermediate evidence blocks are stored and accessible, but not always surfaced inline by default.

11.3 Best-approach rule for v1

For clarity and simplicity:

latest evidence always displays
any final_evidence_support = true evidence displays
intermediate evidence is accessible via expansion or drill-down

This balances low friction for users with full auditability for developers.

12. UI specification
12.1 UI principles
low-friction use similar to existing chat systems
notebook-style visual organization
readable default presentation
deeper technical details available on click
strong separation of response vs evidence
12.2 Main layout
Branding and app explanation at top
Notebook-style output canvas in center
CLI-style chat input at bottom
12.3 Notebook cell hierarchy
Always visible
user input block
most recent or final response block
final used evidence block(s)
live think summary block when active
One click deeper
intermediate evidence blocks
code used
code arguments
tool names
visibility notes
Final click or later export
full tool calls
full tool metadata
all intermediate discussion
all LLM-visible context at the time of the query
complete session event log
12.4 Visibility indicators

Each evidence block should indicate:

whether the model saw the full data
whether the model saw a restricted view
whether the content shown is the exact tool output

Example labels:

Exact tool output
Model saw restricted view
User-visible raw evidence
12.5 Force stop

The UI should expose a stop control to interrupt the loop.

On stop:

the controller ends the active cycle
current blocks remain visible
a status block records that the session was user-stopped
13. Controller loop and orchestration
13.1 Controller responsibilities

The controller:

receives user input
assembles model-visible context
requests a structured action from the LLM
validates and repairs malformed output when safe
executes tools
creates immutable evidence blocks
creates response blocks
updates think summary
enforces loop budgets
stores structured logs
13.2 Malformed action handling

If the model emits malformed structured output:

attempt basic cleanup or parsing recovery
if recovery fails, return a structured error message to the model
ask the model to correct its payload
ensure the error does not expose visibility-restricted content

This is the recommended v1 approach.

13.3 Loop budget controls

Developer-defined controls should include:

max turns
max tool calls
tool restrictions or forced tools
max clarification turns
max repeated failed tool calls
timeout seconds
input size restrictions
output size restrictions

The framework should not enforce “insufficient evidence” failure modes as a core behavior.

13.4 Context assembly

For each turn, the model should receive:

prior user messages
prior response blocks as text
model-visible projections of prior evidence blocks
tool metadata summaries where relevant
active visibility notes
applicable system instructions

The model should not receive raw content that tools marked as hidden from the model.

14. Prompting strategy
14.1 System prompt goals

The system prompt should explain:

the action structure
the notebook-style user experience
that tool outputs are visible to the user
that some data may be hidden from the model
that the model should rely on tool usage and logic rather than unsupported deduction
that it should distinguish quoted fact, inference, and speculation when possible
14.2 Developer prompt extension

Developers should be able to add extra system context easily.
Users should not be able to inject framework-level control instructions directly.

14.3 Best-approach prompting philosophy

The prompt should attempt to preserve normal tool-enabled LLM behavior while making explicit that:

the user can inspect evidence
tool outputs may be narrower or broader for the user than for the model
the model should double-check tool usage logic

This is intended to improve output quality without making the model behave unnaturally.

15. Session model and storage
15.1 Session model for v1
single-user session
ephemeral runtime memory
no persistent user preferences
no cross-session memory
15.2 Logging goals

The framework should store enough non-redundant information to recreate deterministic parts of a session.

At minimum, logs should capture:

user inputs
model action outputs
parsing corrections if any
tool call inputs
raw tool outputs
visibility partitions
evidence and response block ids
loop budget events
user stop events
15.3 Persistence for later

Future versions may add:

database-backed session storage
export session
replay
deterministic rebuild tools
16. Initial test cases
16.1 Wiki citation creator

Purpose:

demonstrate direct evidence citation
prove quote provenance workflow
show exact quote plus metadata in evidence block

Typical evidence example:

exact quote
URL
character offsets
optional line references

Typical response example:

a short natural-language paraphrase or answer using the cited quote
16.2 Basic data visualizer

Purpose:

demonstrate code + artifact transparency
expose generated plotting code and resulting chart
use a pre-determined dataset

Typical evidence example:

chart image
generated code
selected data preview
metadata about filters or aggregation
16.3 Database explorer

Purpose:

flagship use case
demonstrate model-safe restricted visibility
show SQL or dataframe operations plus results

Typical evidence example:

query text
result preview such as head(5)
execution metadata
optional full result table in expanded view

Recommended v1 visibility policy for database mode:

user sees real output preview and query
model sees only developer-selected projections, such as schema, row counts, sample-safe summaries, or obfuscated values
UI clearly states that the model did not see all row-level data
17. Plugin and provider abstraction
17.1 Core abstractions

The codebase should be object-oriented with interfaces or abstract base classes for:

LLMProviderAdapter
Tool
ToolRegistry
Controller
SessionStore
BlockRenderer
17.2 Provider abstraction

The first provider is Groq.
The provider layer should later allow:

swapping API providers
swapping model families
using local tool-enabled models
changing output parsing strategy while preserving the controller contract
17.3 Hosting abstraction

The framework should not assume online hosting.
It should run locally in v1, but the architecture should later allow:

hosted FastAPI deployment
integration with other backends
remote session storage
18. Recommended technical stack for v1
18.1 Backend
Python
FastAPI
Jinja2 templates for the initial local web UI
Pydantic models for schemas
object-oriented controller and tool architecture
18.2 Frontend
server-rendered notebook-style interface using Jinja2
progressive enhancement with JavaScript for live updates, think summary, and expansion panels
18.3 Model integration
Groq API via a dedicated adapter class
JSON as the initial structured action format
18.4 Why JSON in v1

JSON is the best default for v1 because it is:

easy to validate
easy to log
easy to replay
easy to map into UI blocks
widely supported

Alternative structured formats can be added later if needed.

19. Error handling and user experience
19.1 Tool failures

Tool failures should create inspectable evidence or status blocks that include:

tool name
safe error summary
whether the model will retry
19.2 Model correction loop

If tool calls are invalid:

return safe validation feedback to the model
avoid leaking hidden data
allow a limited number of correction attempts
19.3 User-visible philosophy

Errors should be visible enough for trust, but not overly noisy for ordinary users.

Recommended v1 default:

concise inline failure summary
full details on expansion
20. Security and responsibility model

The framework sits on top of an existing AI pipeline. Security, data access, and tool permissions are the responsibility of the implementer and developer.

Therefore:

tools may access whatever the developer permits
framework-level security is intentionally light in v1
visibility restrictions are trusted developer-side choices

This should be documented clearly so that users and developers understand the trust boundary.

21. Future plans
21.1 Future product features
hosted deployment
persistent session storage
export session
replay and rerun
user-controlled tool visibility selection
better evidence filtering
richer support visualization
multiple block output formats
multi-user support
21.2 Future framework features
MCP integration
local model support
streaming tool outputs
richer nested tool browsing
session diffing and comparison
deterministic replay utilities
evidence hash/signature support
21.3 Future UX features
user-defined tool parameter controls
editable or branchable sessions
richer graph and dashboard evidence rendering
downloadable raw audit bundles
22. Open questions intentionally left flexible

The following areas are intentionally left somewhat vague in v1 so they can be refined after testing:

exact formatting and density of think summaries
exact visual policy for promoting final evidence vs intermediate evidence
exact structure of nested tools in the user-visible tool browser
whether finish should always produce a visible block
whether some tools should emit multiple evidence blocks per call
whether response support mapping should later become more granular than block-level ids

The architecture should be modular enough that these can be amended later without changing the core framework philosophy.

23. Example end-to-end flow
23.1 Wiki example

User asks:

When did Japan surrender in World War II?

Possible loop:

User input block created
Think summary updates: model decides it needs a citation
search_tools finds wiki tools
call_tool runs a quote extraction or wiki span retrieval tool
Evidence block created with exact quote and metadata
Model emits flag_tool_output_as_evidence
Model emits respond
Optional finish

Rendered result:

Evidence block:
exact quote
URL
character range
metadata expansion
Response block:
short natural-language answer

This allows the user to compare the quoted evidence against the model’s paraphrase.

23.2 Database example

User asks:

Which customer segment had the highest revenue last quarter?

Possible loop:

User input block created
Think summary updates
search_tools inspects database tool group
call_tool runs a query-generation or query-execution tool
Evidence block stores query, execution metadata, preview, and full raw result
Tool exposes only model-safe summary to the model
Model flags evidence and responds

Rendered result:

visible evidence: query text + preview table
expanded evidence: full query details and intermediate steps
response: natural language answer
visibility note: model saw restricted data projection
24. Minimal implementation plan
Phase 1: framework skeleton
define schemas
define block models
implement controller loop
implement Groq adapter
implement tool base classes
create Jinja2 notebook UI shell
Phase 2: wiki test case
implement wiki evidence tool(s)
validate citation-style evidence block workflow
test think summary and evidence promotion
Phase 3: visualization test case
add fixed dataset tool
add plotting tool and chart evidence rendering
Phase 4: database test case
add schema-aware database tool set
add restricted model visibility projections
test query transparency and evidence drill-down
Phase 5: internal refinement
reduce friction in UI
refine live think summaries
refine logs and block schemas
identify which assumptions need revision
25. Final design recommendation

The best v1 approach is to build this as a local, modular, FastAPI-based audited agent shell with:

a notebook-style UI
structured JSON actions
immutable evidence blocks
free-form response blocks
developer-controlled model visibility rules
grouped and nested tool metadata
a Groq-backed provider adapter
isolated example tool suites for wiki, visualization, and database use cases

This approach stays close to the normal expectations of tool-enabled LLM users while adding the new notebook-style auditing layer that is the central innovation of the framework.

The design intentionally favors modularity and inspectability over overfitting early decisions. Any vague or incorrect assumptions in v1 should be easy to locate and amend after practical testing.