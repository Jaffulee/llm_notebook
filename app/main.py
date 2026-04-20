from app.factory import create_app
from examples.combined.suite import build_suite


app = create_app(build_suite())
