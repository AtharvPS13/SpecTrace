"""Single stable OpenAI function list. All arguments validated before dispatch."""

import jsonschema


def obj(fields, required=()):
    return {
        "type": "object",
        "properties": fields,
        "required": list(required),
        "additionalProperties": False,
    }


S = {"type": "string", "minLength": 1}
NONNEGATIVE_INDEX = {"type": "integer", "minimum": 0}


def bounds(a, b):
    return {"type": "integer", "minimum": a, "maximum": b}


def tool(name, description, fields, required=()):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": obj(fields, required),
        },
    }


TOOLS = [
    tool(
        "exec_cmd",
        "Run a task shell command. Starts in scratch/work. Use absolute input paths. Build outputs under scratch/work and publish with write_file(copy_from=...). Full log is range-readable.",
        {"command": S, "timeout_sec": bounds(1, 600)},
        ["command"],
    ),
    tool(
        "read_file_range",
        "Read UTF-8 byte range of a project or scratch file. Supply optional query to search the log by literal text.",
        {
            "path": S,
            "offset": NONNEGATIVE_INDEX,
            "length": bounds(1, 48000),
            "query": S,
        },
        ["path"],
    ),
    tool(
        "write_file",
        "Write text, or publish binary data from a regular scratch/work file using copy_from. Supply exactly one.",
        {"path": S, "text": {"type": "string"}, "copy_from": S},
        ["path"],
    ),
    tool(
        "edit_file",
        "Replace one exact occurrence in a writable text file.",
        {"path": S, "old": S, "new": {"type": "string"}},
        ["path", "old", "new"],
    ),
    tool(
        "evidence_search",
        "Search source chunks. Graph mode follows scoped links on page one. Use lexical for unfiltered history or paging. Empty query browses.",
        {
            "query": {"type": "string"},
            "cursor": NONNEGATIVE_INDEX,
            "mode": {"enum": ["lexical", "current", "graph"]},
        },
    ),
    tool(
        "evidence_read",
        "Read an evidence chunk by integer id or full MCP result by handle.",
        {
            "id": {"type": ["integer", "string"]},
            "offset": NONNEGATIVE_INDEX,
            "length": bounds(1, 16000),
        },
        ["id"],
    ),
    tool(
        "drawing_view",
        "Inspect a PDF page. bbox uses displayed page points, page is one-based.",
        {
            "id": S,
            "page": bounds(1, 100000),
            "bbox": {
                "type": "array",
                "items": {"type": "number"},
                "minItems": 4,
                "maxItems": 4,
            },
            "dpi": bounds(36, 450),
        },
        ["id", "page"],
    ),
    tool(
        "ledger_update",
        "Upsert source, requirement, entity, decision or deliverable records according to the system instructions.",
        {
            "kind": {
                "enum": [
                    "sources",
                    "requirements",
                    "entities",
                    "decisions",
                    "deliverables",
                ]
            },
            "record": {"type": "object"},
        },
        ["kind", "record"],
    ),
    tool(
        "run_audit",
        "Reopen current files, execute generated checks, and mutation-test a passing audit.",
        {},
    ),
    tool(
        "mcp_search",
        "Discover task apps by term or browse a named server with empty query.",
        {"query": {"type": "string"}, "server": S, "cursor": NONNEGATIVE_INDEX},
    ),
    tool(
        "mcp_schema",
        "Read the exact inputSchema for one selected tool.",
        {"server": S, "tool_name": S},
        ["server", "tool_name"],
    ),
    tool(
        "mcp_call",
        "Call one task MCP tool using its exact argument schema. Returns a result handle.",
        {"server": S, "tool_name": S, "arguments": {"type": "object"}},
        ["server", "tool_name", "arguments"],
    ),
    tool(
        "declare_phase_complete",
        "Signal that this phase is complete. Summarize concrete results, evidence, or gaps.",
        {"summary": S},
        ["summary"],
    ),
]
VALIDATORS = {
    t["function"]["name"]: jsonschema.Draft202012Validator(t["function"]["parameters"])
    for t in TOOLS
}


def validate(name, args):
    if name not in VALIDATORS:
        raise ValueError("unknown tool")
    VALIDATORS[name].validate(args)
