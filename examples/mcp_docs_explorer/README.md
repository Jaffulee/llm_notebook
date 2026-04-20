<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>MCP Documentation Explorer</title>
</head>
<body>

<h1>MCP Documentation Explorer</h1>

<p>
  This project demonstrates two approaches for enabling an LLM to explore and reason
  over a shared <code>docs/</code> folder using the Model Context Protocol (MCP):
</p>

<ul>
  <li><strong>Local MCP Tool-Calling</strong> — tools executed within the Python process</li>
  <li><strong>Remote MCP Server</strong> — a standalone HTTP MCP server exposed to an LLM</li>
</ul>

<hr/>

<h2>1. Local MCP Tool-Calling</h2>

<p>
  The local approach provides an “agentic loop” directly within Python, using Groq’s
  <code>chat.completions</code> API with structured tool-calling. The model is exposed to two tools:
</p>

<ul>
  <li><code>list_docs()</code> — returns all filenames in <code>docs/</code></li>
  <li><code>read_doc(path)</code> — returns file contents by name</li>
</ul>

<p>
  A conversational loop is constructed manually. The sequence runs as follows:
</p>

<ol>
  <li>
    The script creates an initial forged chat history:
    <ul>
      <li><strong>system</strong> – instructs the model to act as a documentation assistant and to explain why it is using each tool and what it expects to get back.</li>
      <li><strong>user</strong> – contains the actual query.</li>
    </ul>
  </li>
  <li>
    On each iteration, the full chat history plus the tool schemas is sent to the model.
    The model responds with either:
    <ul>
      <li>one or more structured <strong>tool calls</strong>, or</li>
      <li>a natural-language answer with <strong>no tool calls</strong>.</li>
    </ul>
  </li>
  <li>
    When tool calls are present:
    <ul>
      <li>An <strong>assistant</strong> message containing the tool call(s) and the model’s commentary is added to the conversation.</li>
      <li>Each tool is executed locally in Python.</li>
      <li>A corresponding <strong>tool</strong> message containing the raw result is added.</li>
      <li>The loop continues with the updated history.</li>
    </ul>
  </li>
  <li>
    When the model returns a message with <strong>no tool calls</strong>, this is treated as the final answer.
  </li>
  <li>
    The loop hard-stops after a small max iteration count to prevent infinite tool usage.
  </li>
</ol>

<p>
  At each iteration the script:
</p>

<ul>
  <li>Prints a short “thoughts” trace to the console showing:
    <ul>
      <li>the iteration number,</li>
      <li>the model’s commentary about why it is using tools, and</li>
      <li>the tool name(s) and raw argument JSON.</li>
    </ul>
  </li>
  <li>Logs the full conversation, raw responses, tool calls, and tool results to a timestamped file under <code>./logs/</code>.</li>
</ul>

<p>
  The local agent can be executed directly from the project root using:
</p>

<pre><code class="language-powershell">python call-local-docs-mcp.py</code></pre>

<h3>Local MCP – Example prompt</h3>

<pre><code class="language-text">
I have a design document outlining a project I wish to work on.
Additionally, I have employee profile documents.
Please find the most suitable employee to work on the project,
and give a quick summary of what the project is and why this employee is suitable.
</code></pre>

<h3>Local MCP – Example “thoughts” trace (console)</h3>

<pre><code class="language-text">
[Iteration 1] Model requested tool(s):
  Commentary: I will first list all documents in the shared docs folder to see what is available.
  → Tool: list_docs  Args: {}

[Iteration 2] Model requested tool(s):
  Commentary: I will read the design specification to understand the project requirements.
  → Tool: read_doc  Args: {"path": "design-spec.md"}

[Iteration 3] Model requested tool(s):
  Commentary: I will now inspect the employee profiles to find the best match for this project.
  → Tool: read_doc  Args: {"path": "employee-profile-JT.txt"}
  → Tool: read_doc  Args: {"path": "employee-profile-VB.txt"}
</code></pre>

<h3>Local MCP – Example model answer</h3>

<pre><code class="language-text">
The project outlined in the design document is for a Retrieval-Augmented Generation (RAG)
data pipeline to support an MCP-based agent. The pipeline will ingest documents from a
designated project folder, transform them into searchable vector representations, and
expose retrieval capabilities as MCP tools that can be invoked by the Groq-hosted model.

Based on the employee profiles, Jeffrey Brian Thompson (Data Engineer and Scientist) is
the most suitable employee to work on this project. His primary expertise includes Data
Engineering, SQL, Python, and AWS S3 Buckets, which are relevant to the project's
requirements. Additionally, his experience in data warehousing, analytics engineering,
and technical documentation will be valuable in designing and implementing the RAG
data pipeline.
</code></pre>

<p>
  This local mode does not require networking, hosting, tunneling, or external MCP connectors.
  Only a Groq API key (for the LLM) and access to the local <code>docs/</code> folder are required.
</p>

<hr/>

<h2>2. Remote MCP Server</h2>

<p>
  The remote approach runs a standalone MCP HTTP server exposing the same tools
  (<code>list_docs</code> and <code>read_doc</code>). The LLM communicates with the tools through
  the Model Context Protocol rather than through direct, locally orchestrated tool-calling.
</p>

<p>
  Key differences:
</p>

<ul>
  <li>
    The server is an independent FastMCP HTTP process that defines the tools and serves them over an endpoint
    (e.g. <code>http://127.0.0.1:8000/mcp</code>).
  </li>
  <li>
    The LLM does <strong>not</strong> receive a hand-rolled conversation loop; instead it uses an MCP connector
    to discover tools and call them automatically.
  </li>
  <li>
    For remote access, the MCP server must be reachable at a URL, which can be achieved via tunneling tools
    such as <code>ngrok</code>.
  </li>
  <li>
    The Python script that queries the LLM only needs to provide the MCP endpoint and API key; the orchestration
    of calls through MCP is handled by the Groq Responses API.
  </li>
</ul>

<p>
  This architecture more closely matches real MCP deployments, where tools are offered as network services and
  consumed via standard protocols.
</p>

<p>
  For remote usage details, environment variables, and setup workflows,
  see the dedicated instructions in:
</p>

<pre><code>remote_mcp/README.md</code></pre>

<hr/>

<h2>Project Structure</h2>

<pre><code>
├── docs/                       # Shared document corpus
│   ├── design-spec.md
│   ├── employee-profile-JT.txt
│   ├── employee-profile-VB.txt
│   └── notes.txt
├── local_mcp/                  # Local tool-calling implementation
│   ├── agent_local_docs.py
│   ├── tools_docs_local.py
│   └── README.md
├── remote_mcp/                 # Standalone MCP server implementation
│   ├── agent_remote_docs.py
│   ├── client_docs_mcp.py
│   ├── server_docs_mcp.py
│   └── README.md
├── call-local-docs-mcp.py      # Run local agent
├── call-remote-docs-mcp.py     # Run remote agent via MCP
└── requirements.txt
</code></pre>

</body>
</html>
