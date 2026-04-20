# local_mcp/agent_local_docs.py
import os
import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any

from dotenv import load_dotenv
from groq import Groq

from .tools_docs_local import TOOLS_SCHEMAS, execute_tool_call

load_dotenv()
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY is not set in .env")

client = Groq(api_key=GROQ_API_KEY)

MODEL = "llama-3.3-70b-versatile"
# MODEL = "qwen/qwen3-32b"


def _open_local_log_file() -> Path:
    """
    Create a timestamped log file under ./logs for local tool-calling runs.
    """
    root_dir = Path(__file__).resolve().parent.parent  # project root
    logs_dir = root_dir / "logs"
    logs_dir.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = logs_dir / f"local_docs_run_{timestamp}.log"
    return log_path


def run_local_docs_query(
    prompt: str,
    temperature: float = 0.2,
    max_iterations: int = 10,
    include_reasoning: bool = False
) -> str:
    """
    Run a single-query local tool-calling conversation against the docs tools.

    Uses:
      - list_docs()
      - read_doc(path: str)

    Also logs all iterations, messages, tool calls, and tool results
    to a timestamped file under ./logs.
    """
    messages: List[Dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "You are a documentation assistant. "
                "Use the tools 'list_docs' and 'read_doc' to inspect documents in the "
                "shared docs folder before answering questions about their contents."
                "Whenever using a single tool or a set of tools, ensure to comment on why you are using "
                "the single tool or a set of tools and what you are hoping to receive from the single tool or a set of tools."
                "After using single tool or a set of tools, comment on the relevancy of the result."
            ),
        },
        {"role": "user", "content": prompt},
    ]

    log_path = _open_local_log_file()
    with log_path.open("w", encoding="utf-8") as log:
        log.write("=== LOCAL DOCS RUN ===\n")
        log.write(f"Model: {MODEL}\n")
        log.write(f"Temperature: {temperature}\n")
        log.write(f"Max iterations: {max_iterations}\n")
        log.write(f"Prompt:\n{prompt}\n")
        log.write("\nInitial messages:\n")
        log.write(json.dumps(messages, indent=2, ensure_ascii=False, default=str))
        log.write("\n\n")

        for iteration in range(1, max_iterations + 1):
            log.write(f"\n========== Iteration {iteration} ==========\n")

            # Build request kwargs so we can conditionally add include_reasoning
            request_kwargs: Dict[str, Any] = {
                "model": MODEL,
                "messages": messages,
                "tools": TOOLS_SCHEMAS,
                "tool_choice": "auto",
                "temperature": temperature,
            }

            # Only send include_reasoning when we actually want it.
            # (And only use it with a reasoning-capable model.)
            if include_reasoning:
                request_kwargs["include_reasoning"] = True

            response = client.chat.completions.create(**request_kwargs)

            # Log the raw response object (stringified)
            log.write("\n--- Raw model response ---\n")
            log.write(repr(response))
            log.write("\n")

            choice = response.choices[0]
            message = choice.message

            # --- log/print reasoning if present ---
            reasoning_attr = getattr(message, "reasoning", None)
            if reasoning_attr:
                # Print to console
                print(f"[reasoning - iteration {iteration}]")
                print(reasoning_attr)
                print()

                # Log to file
                log.write("\n--- Reasoning from model ---\n")
                log.write(str(reasoning_attr))
                log.write("\n")

            # If the model wants to call tools:
                        # If the model wants to call tools:
            if message.tool_calls:
                print(f"\n[Iteration {iteration}] Model requested tool(s):")

                if message.content:
                    print(f"  Commentary: {message.content.strip()}")

                for tc in message.tool_calls:
                    raw_args = getattr(tc.function, "arguments", "")
                    print(f"  → Tool: {tc.function.name}  Args: {raw_args}")

                print("")  # spacing
                
                log.write("\nModel requested tool calls:\n")
                for tc in message.tool_calls:
                    log.write(
                        f"- tool_call id={tc.id}, "
                        f"name={tc.function.name}, "
                        f"arguments={getattr(tc.function, 'arguments', '')}\n"
                    )

                # add the assistant tool_call message into conversation
                messages.append(
                    {
                        "role": "assistant",
                        "tool_calls": message.tool_calls,
                        "content": message.content or "",
                    }
                )

                # Execute each tool locally
                for tc in message.tool_calls:
                    tool_name = tc.function.name
                    raw_args = getattr(tc.function, "arguments", "")
                    log.write(
                        f"\nExecuting tool '{tool_name}' with raw args: {raw_args}\n"
                    )

                    tool_result = execute_tool_call(tc)

                    log.write("Tool result:\n")
                    log.write(tool_result)
                    log.write("\n")

                    # Add tool result back to the conversation
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": tool_name,
                            "content": tool_result,
                        }
                    )

                # Log updated messages (again with default=str)
                log.write("\nMessages after tool execution:\n")
                log.write(
                    json.dumps(
                        messages,
                        indent=2,
                        ensure_ascii=False,
                        default=str,  
                    )
                )
                log.write("\n")
                continue

            # If no tool_calls, this is the final answer
            final_answer = message.content or ""
            log.write("\n--- Final answer (no tool calls) ---\n")
            log.write(final_answer)
            log.write("\n")
            return final_answer

        # If we exit the loop without final answer:
        log.write(
            "\n*** Stopped after max_iterations without reaching a final answer. ***\n"
        )

    return "Stopped after max_iterations without reaching a final answer."
