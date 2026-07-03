MONITOR_EXTRACTION_PROMPT = """\
Analyze this terminal error and extract structured information.

Command: {command}
Working directory: {working_dir}

Traceback:
{traceback}

Stderr:
{stderr}

Extract:
1. error_type: The Python exception class (e.g. KeyError, FileNotFoundError)
2. error_message: The specific error message
3. affected_file: The file where the error originated
4. affected_line: The line number
5. brief_summary: One sentence describing what went wrong

Respond with ONLY JSON (no markdown fences):
{{
    "error_type": "...",
    "error_message": "...",
    "affected_file": "...",
    "affected_line": null,
    "brief_summary": "..."
}}\
"""
