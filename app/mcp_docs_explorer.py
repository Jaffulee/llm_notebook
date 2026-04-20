from app.factory import create_app
from examples.mcp_docs_explorer.suite import build_suite


app = create_app(build_suite())
