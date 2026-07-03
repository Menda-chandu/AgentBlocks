"""
agentblocks.agents — agentic infrastructure shared by all LLM-powered features.

Public surface:
- agentblocks.agents.core.agentic_loop.AgenticLoop
- agentblocks.agents.core.json_parser.parse_json_response
- agentblocks.agents.providers.factory.create_provider
- agentblocks.agents.providers.base.LLMProvider, TokenUsage
- agentblocks.agents.tools.* — read_file, run_command, search_files, list_directory,
                                 git_inspect, check_dependencies, patch_file
- agentblocks.agents.tools.registry — list_tools(), build_tool(name, **kwargs)
- agentblocks.agents.presets.{researcher, summarizer, extractor, coder} — preset Node classes
- agentblocks.agents.custom.loader — discovers UI-built custom agents

The heal subsystem at agentblocks.heal.* uses this package internally.
"""
