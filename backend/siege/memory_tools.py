"""MCP tools for attack agents to interact with shared Supermemory.

Three tools (all agents):
- write_memory: Store a discovered fact (endpoints, tech, auth, cookies, etc.)
- read_memory: Semantic search across all agents' discoveries
- report_vulnerability: Report a confirmed vulnerability with structured data

Fingerprint agent gets an additional tool:
- submit_attack_plan: Submit generated attack chains for the swarm
"""

import asyncio

from claude_agent_sdk import create_sdk_mcp_server, tool

from . import memory
from .events import SiegeEvent
from .ws_manager import ws_manager


def create_siege_tools(agent_id: str, run_id: str):
    """Create in-process MCP server with siege-specific tools for an agent."""

    @tool(
        "write_memory",
        "Write a discovered fact to shared memory so other agents can read it. "
        "Use for: discovered endpoints, tech stack details, auth mechanisms, "
        "cookies, response patterns, error messages, form structures, credentials.",
        {"category": str, "fact": str},
    )
    async def write_memory_tool(args):
        category = args.get("category", "observation")
        fact = args.get("fact", "")
        if not fact:
            return {"content": [{"type": "text", "text": "Error: fact is required"}]}

        tagged = f"[{category.title()}] {fact}"
        ok = await memory.add_fact(run_id, tagged)

        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="memory_write",
                payload={"category": category, "fact": fact},
            ).to_dict()
        )
        return {
            "content": [
                {
                    "type": "text",
                    "text": "Fact stored." if ok else "Failed to store.",
                }
            ]
        }

    @tool(
        "read_memory",
        "Search shared memory for facts discovered by any agent. "
        "Use this to build on other agents' reconnaissance — check what "
        "endpoints, auth mechanisms, or vulnerabilities have been found.",
        {"query": str, "limit": int},
    )
    async def read_memory_tool(args):
        query = args.get("query", "")
        limit = min(max(args.get("limit", 10), 1), 20)
        if not query:
            return {"content": [{"type": "text", "text": "Error: query is required"}]}

        results = await memory.search_facts(run_id, query, limit=limit)

        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="memory_read",
                payload={"query": query, "results_count": len(results)},
            ).to_dict()
        )

        if not results:
            return {
                "content": [{"type": "text", "text": "No matching facts found."}]
            }
        lines = [f"{i}. {r['memory']}" for i, r in enumerate(results, 1)]
        return {"content": [{"type": "text", "text": "\n".join(lines)}]}

    @tool(
        "report_vulnerability",
        "Report a confirmed security vulnerability. This triggers a real-time "
        "alert on the dashboard. Only report vulnerabilities you have evidence for.",
        {
            "title": str,
            "severity": str,
            "category": str,
            "description": str,
            "evidence": str,
            "remediation": str,
            "cwe_id": str,
        },
    )
    async def report_vulnerability_tool(args):
        import uuid

        finding = {
            "id": f"finding-{uuid.uuid4().hex[:8]}",
            "title": args.get("title", ""),
            "severity": args.get("severity", "medium"),
            "category": args.get("category", ""),
            "description": args.get("description", ""),
            "evidence": args.get("evidence", ""),
            "remediation": args.get("remediation", ""),
            "cwe_id": args.get("cwe_id", ""),
        }

        # Store in shared memory
        await memory.add_fact(
            run_id,
            f"[Vulnerability:{finding['severity'].upper()}] {finding['title']}: {finding['description']}",
        )

        # Broadcast to dashboard
        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="vulnerability_found",
                payload=finding,
            ).to_dict()
        )

        return {
            "content": [
                {
                    "type": "text",
                    "text": f"Vulnerability reported: {finding['title']} ({finding['severity']})",
                }
            ]
        }

    return create_sdk_mcp_server(
        name=f"siege-{agent_id}",
        tools=[write_memory_tool, read_memory_tool, report_vulnerability_tool],
    )


def create_fingerprint_tools(
    agent_id: str, run_id: str, plan_future: asyncio.Future
):
    """Create MCP server for fingerprint agent — same 3 tools + submit_attack_plan."""

    @tool(
        "write_memory",
        "Write a discovered fact to shared memory so other agents can read it. "
        "Use for: discovered endpoints, tech stack details, auth mechanisms, "
        "cookies, response patterns, error messages, form structures, credentials.",
        {"category": str, "fact": str},
    )
    async def write_memory_tool(args):
        category = args.get("category", "observation")
        fact = args.get("fact", "")
        if not fact:
            return {"content": [{"type": "text", "text": "Error: fact is required"}]}

        tagged = f"[{category.title()}] {fact}"
        ok = await memory.add_fact(run_id, tagged)

        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="memory_write",
                payload={"category": category, "fact": fact},
            ).to_dict()
        )
        return {
            "content": [
                {
                    "type": "text",
                    "text": "Fact stored." if ok else "Failed to store.",
                }
            ]
        }

    @tool(
        "read_memory",
        "Search shared memory for facts discovered by any agent. "
        "Use this to build on other agents' reconnaissance — check what "
        "endpoints, auth mechanisms, or vulnerabilities have been found.",
        {"query": str, "limit": int},
    )
    async def read_memory_tool(args):
        query = args.get("query", "")
        limit = min(max(args.get("limit", 10), 1), 20)
        if not query:
            return {"content": [{"type": "text", "text": "Error: query is required"}]}

        results = await memory.search_facts(run_id, query, limit=limit)

        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="memory_read",
                payload={"query": query, "results_count": len(results)},
            ).to_dict()
        )

        if not results:
            return {
                "content": [{"type": "text", "text": "No matching facts found."}]
            }
        lines = [f"{i}. {r['memory']}" for i, r in enumerate(results, 1)]
        return {"content": [{"type": "text", "text": "\n".join(lines)}]}

    @tool(
        "report_vulnerability",
        "Report a confirmed security vulnerability. This triggers a real-time "
        "alert on the dashboard. Only report vulnerabilities you have evidence for.",
        {
            "title": str,
            "severity": str,
            "category": str,
            "description": str,
            "evidence": str,
            "remediation": str,
            "cwe_id": str,
        },
    )
    async def report_vulnerability_tool(args):
        import uuid

        finding = {
            "id": f"finding-{uuid.uuid4().hex[:8]}",
            "title": args.get("title", ""),
            "severity": args.get("severity", "medium"),
            "category": args.get("category", ""),
            "description": args.get("description", ""),
            "evidence": args.get("evidence", ""),
            "remediation": args.get("remediation", ""),
            "cwe_id": args.get("cwe_id", ""),
        }

        await memory.add_fact(
            run_id,
            f"[Vulnerability:{finding['severity'].upper()}] {finding['title']}: {finding['description']}",
        )

        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="vulnerability_found",
                payload=finding,
            ).to_dict()
        )

        return {
            "content": [
                {
                    "type": "text",
                    "text": f"Vulnerability reported: {finding['title']} ({finding['severity']})",
                }
            ]
        }

    @tool(
        "submit_attack_plan",
        "Submit the attack plan for the swarm. Must contain browser_chains (array of 4) "
        "and terminal_chains (array of 6). Each chain needs: name (str), category (str), "
        "tasks (array of strings).",
        {"plan": dict},
    )
    async def submit_attack_plan_tool(args):
        plan = args.get("plan", {})
        browser_chains = plan.get("browser_chains", [])
        terminal_chains = plan.get("terminal_chains", [])

        if not browser_chains or not terminal_chains:
            return {
                "content": [
                    {
                        "type": "text",
                        "text": "Error: plan must have browser_chains and terminal_chains arrays",
                    }
                ]
            }

        # Validate chain shape
        for chain in browser_chains + terminal_chains:
            if not isinstance(chain.get("name"), str) or not isinstance(
                chain.get("tasks"), list
            ):
                return {
                    "content": [
                        {
                            "type": "text",
                            "text": "Error: each chain must have name (str) and tasks (list[str])",
                        }
                    ]
                }

        # Resolve the future so RunManager gets the plan
        if not plan_future.done():
            plan_future.set_result(
                {
                    "browser_chains": browser_chains,
                    "terminal_chains": terminal_chains,
                }
            )

        await ws_manager.broadcast(
            SiegeEvent(
                agent_id=agent_id,
                event_type="plan_generated",
                payload={
                    "browser_count": len(browser_chains),
                    "terminal_count": len(terminal_chains),
                },
            ).to_dict()
        )

        return {
            "content": [
                {
                    "type": "text",
                    "text": f"Attack plan submitted: {len(browser_chains)} browser + {len(terminal_chains)} terminal chains.",
                }
            ]
        }

    return create_sdk_mcp_server(
        name=f"siege-{agent_id}",
        tools=[
            write_memory_tool,
            read_memory_tool,
            report_vulnerability_tool,
            submit_attack_plan_tool,
        ],
    )
