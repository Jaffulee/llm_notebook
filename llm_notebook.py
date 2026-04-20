import json
import datetime
import inspect


def addition(x, y):
    """Return the sum of two numbers."""
    return float(x) + float(y)


def subtraction(x, y):
    """Return the difference of two numbers."""
    return float(x) - float(y)


tools = {
    'addition': addition,
    'subtraction': subtraction,
}


class LLMNotebook:
    def __init__(self, max_turns, char_limit, turn_init=0, model=None):
        self.max_turns = max_turns
        self.char_limit = char_limit
        self.turn = turn_init
        self.entries = []
        self.model = model
        self.current_entry = None
        self.init_notebook()

    def start_conversation(self):
        while True:
            user_input = input(
                "What type of entry would you like to add? "
                "('text'/'tool') or type 'exit' to quit: \n>>> "
            )

            if user_input.lower() == 'exit':
                break

            if user_input.lower() == 'tool':
                print(f"Available tools: {', '.join(tools.keys())}")
                tool_name = input(
                    "Enter the tool name or index (e.g., 'addition' or '0'): \n>>> "
                )

                if tool_name.isdigit():
                    tool_index = int(tool_name)
                    if 0 <= tool_index < len(tools):
                        tool_name = list(tools.keys())[tool_index]
                    else:
                        print("Invalid tool index.")
                        continue
                if tool_name in tools:
                    args = input("Enter the tool arguments (comma-separated): \n>>> ").split(',')
                    args = [arg.strip() for arg in args]

                    try:
                        output = self.get_tool_output_entry(tools[tool_name], *args)
                        print(f"Tool output: {output}")
                        self.add_text_entry()
                        self.update_entries()
                        self.log_entry()
                    except Exception as e:
                        print(f"Error executing tool: {e}")
                else:
                    print("Invalid tool name.")

            elif user_input.lower() == 'text':
                text_content = input("Enter the text content: \n>>> ")
                try:
                    self.get_text_output_entry(text_content)
                    self.add_text_entry()
                    self.update_entries()
                    self.log_entry()
                except Exception as e:
                    print(f"Error adding text entry: {e}")

            else:
                print("Invalid entry type.")

    def build_entry(self, entry_type, content):
        return {
            'turn_id': self.turn,
            'type': entry_type,
            'content': content,
            'metadata': {
                'timestamp': datetime.datetime.now().isoformat(),
                'model': self.model,
                'tool': None,
                'tool_name': None,
                'qualname': None,
                'tool_module': None,
                'signature': None,
                'doc': None,
                'args': None,
                'kwargs': None,
            }
        }

    def add_text_entry(self):
        self.check_validity_content(self.current_entry['content'])
        with open('notebook.md', 'a') as f:
            f.write(
                f'--- \n\nTurn {self.turn} / {self.max_turns-1}: \n\n'
                f'{self.current_entry["content"]}\n\n'
            )

    def get_tool_output_entry(self, f, *args, **kwargs):
        output = f(*args, **kwargs)
        content = str(output)

        entry = self.build_entry('tool_output', content)
        entry['metadata'].update({
            'tool': f.__name__,
            'tool_name': f.__name__,
            'qualname': f.__qualname__,
            'tool_module': f.__module__,
            'signature': str(inspect.signature(f)),
            'doc': inspect.getdoc(f),
            'args': args,
            'kwargs': kwargs,
        })

        self.current_entry = entry
        return output

    def get_text_output_entry(self, text):
        self.current_entry = self.build_entry('text_output', text)

    def get_entries(self):
        return self.entries

    def update_entries(self):
        self.entries.append(self.current_entry)
        self.turn += 1

    def log_entry(self):
        json_entry_str = json.dumps(self.entries, indent=4)
        with open('log.json', 'w') as f:
            f.write(json_entry_str)

    def check_validity_content(self, content):
        if self.turn >= self.max_turns:
            raise Exception("Maximum number of turns exceeded.")
        if len(content) > self.char_limit:
            raise Exception("Entry exceeds character limit.")

    def init_notebook(self):
        with open('notebook.md', 'w') as f:
            f.write('LLM Notebook\n')
            f.write('---\n\n')


if __name__ == "__main__":
    notebook = LLMNotebook(max_turns=10, char_limit=1000, model=None)
    notebook.start_conversation()