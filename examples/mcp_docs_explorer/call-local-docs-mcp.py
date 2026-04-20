# call-local-docs-mcp.py
from local_mcp.agent_local_docs import run_local_docs_query

DEFAULT_PROMPT = (
    "I have a design document outlining a project I wish to work on. "
    "Additionally, I have employee profile documents. "
    "Please find the most suitable employee to work on the project, "
    "and give a quick summary of what the project is and why this employee is suitable."
)


def main() -> None:
    prompt = DEFAULT_PROMPT
    print("Prompt:")
    print(prompt)
    print()

    answer = run_local_docs_query(prompt, include_reasoning = False)
    print("Answer:")
    print(answer)


if __name__ == "__main__":
    main()
