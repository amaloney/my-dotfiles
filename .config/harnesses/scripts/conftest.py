"""Make `llm_skills_network` importable however pytest is invoked.

`pytest.ini` here sets `pythonpath = .`, but pytest reads one config file per run: when these tests run together with
another folder's, the repo's `pyproject.toml` wins and this directory drops off `sys.path`. Pytest always prepends a
conftest's own directory, so this file's presence is the fix.
"""
