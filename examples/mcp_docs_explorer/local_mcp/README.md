<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Remote MCP Documentation Explorer</title>
</head>
<body>

  <h2>Remote MCP Documentation Explorer</h2>

  <p>
    Provides a toy MCP server exposing documentation files and enables querying them through Groq via the MCP protocol.
  </p>

  <h3>Project Structure</h3>

  <pre><code>
├── docs/                           # Documents exposed via MCP
│   ├── design-spec.md
│   ├── employee-profile-JT.txt
│   ├── employee-profile-VB.txt
│   └── notes.txt
├── local_mcp/                      # Local tool-calling implementation
│   ├── agent_local_docs.py
│   ├── tools_docs_local.py
│   └── README.md
├── remote_mcp/                     # Remote MCP server implementation
│   ├── agent_remote_docs.py
│   ├── client_docs_mcp.py
│   ├── server_docs_mcp.py
│   └── README.md
├── call-local-docs-mcp.py          # Entry point for local MCP example
├── call-remote-docs-mcp.py         # Entry point for remote MCP example
└── requirements.txt
  </code></pre>

  <h3>Requirements</h3>

  <p>
    A Groq Cloud API key must be set in the repo root <code>.env</code>:
  </p>

  <pre><code>GROQ_API_KEY=gsk_...</code></pre>

  <h3>Test the server locally (optional)</h3>

  <p>Tests the remote MCP server via stdio:</p>

  <pre><code class="language-powershell">python -m remote_mcp.client_docs_mcp</code></pre>

  <h3>Deploy the Remote MCP server locally</h3>

  <p>Open <strong>Terminal 1</strong>:</p>

  <pre><code class="language-powershell">.\.venv\Scripts\activate
python -m remote_mcp.server_docs_mcp</code></pre>

  <p>
    This starts the FastMCP HTTP server on:
  </p>

  <pre><code>http://127.0.0.1:8000/mcp</code></pre>

  <p>Leave this running.</p>

  <h3>Expose the Remote MCP server via ngrok</h3>

  <p>Open <strong>Terminal 2</strong>:</p>

  <pre><code class="language-powershell">.\.venv\Scripts\activate
ngrok http 8000</code></pre>

  <p>
    Copy the first HTTPS forwarding link, e.g.:
  </p>

  <pre><code>https://xxxxx.ngrok-free.app</code></pre>

  <p>
    Then set the MCP endpoint in <code>.env</code>:
  </p>

  <pre><code>DOCS_MCP_URL=https://xxxxx.ngrok-free.app/mcp</code></pre>

  <p>
    <strong>Note:</strong> <code>/mcp</code> must be appended to the forwarding URL.
  </p>

  <h3>Trigger the Groq agent via Remote MCP</h3>

  <p>Open <strong>Terminal 3</strong>:</p>

  <pre><code class="language-powershell">.\.venv\Scripts\activate
python call-remote-docs-mcp.py</code></pre>

  <p>The model will then:</p>

  <ul>
    <li>Call Groq via API</li>
    <li>Discover available MCP tools</li>
    <li>Call <code>list_docs</code> and <code>read_doc</code> as needed</li>
    <li>Return a final summarised response</li>
  </ul>

  <h3>Example Queries</h3>

  <p>Simple example:</p>
  <pre><code class="language-python">"List the docs and summarise design-spec.md in 3 bullets."</code></pre>

  <p>Complex example:</p>

  <pre><code class="language-python">
"I have a design document outlining a project I wish to work on. \
Additionally, I have employee profile documents. \
Please find me the most suitable employee to work on the project, \
and give a quick summary what the project is and why this employee is suitable."
  </code></pre>

  <p>Example output:</p>

  <pre><code class="language-powershell">
Based on the design document and employee profiles, the most suitable employee to work on the project is JT...
  </code></pre>

  <h3>Tearing Down</h3>

  <p>Terminate each terminal with <code>Ctrl+C</code>:</p>

  <ul>
    <li>Terminal 1: FastMCP server</li>
    <li>Terminal 2: ngrok tunnel</li>
    <li>Terminal 3: Groq client script (after completion)</li>
  </ul>

</body>
</html>
