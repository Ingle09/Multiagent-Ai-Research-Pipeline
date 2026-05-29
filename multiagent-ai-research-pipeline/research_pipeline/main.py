import os
import sys
import time

from shared_memory import SharedMemory
from rag_setup import build_rag
import research_agent
import writer_agent
import reviewer_agent
import citation_agent
import observability
from llm_client import agent_cooldown, ensure_proxy_ready


def show_history():
    import json
    memory_file = "./memory_store.json"
    if not os.path.exists(memory_file):
        print("No past sessions found.")
        return
    with open(memory_file, "r") as f:
        sessions = json.load(f)
    print(f"\n📚 Past Research Sessions ({len(sessions)} total):\n")
    for i, s in enumerate(sessions, 1):
        print(f"  {i}. [{s['timestamp'][:10]}] {s['topic']}")
        print(f"     Web: {s['web_results_count']} | Docs: {s['rag_results_count']} | Citations: {s['citations_count']}")
        if s.get("md_path"):
            print(f"     Report: {s['md_path']}")
        print()


def run(topic: str, on_agent_done=None, vector_store=None) -> dict:
    """
    Main pipeline function.
    Called by CLI:  python main.py "topic"
    Called by UI:   main.run(topic, on_agent_done=callback, vector_store=vs)

    Pipeline order:
      RAG Setup → Research Agent (RAG first, then web) →
      Writer Agent → Reviewer Agent →
      Mindmap (from finalized headings) →
      Citation Agent (chart + embed + PDF/MD)

    on_agent_done: optional callback for live UI updates
    vector_store:  optional pre-built RAG store (built before topic input)
                   if None, build_rag() is called here as fallback
    Returns: { memory, timings }
    """
    timings = {}
    pipeline_start = time.time()

    ensure_proxy_ready()
    observability.reset_session()

    print("=" * 60)
    print("   AI Research Agent Pipeline")
    print("=" * 60)
    print(f"   Topic : {topic}")
    print("=" * 60)

    # ── RAG: use pre-built store or build now as fallback ─────
    t = time.time()
    if vector_store is None:
        print("\n📚 Setting up RAG...")
        vector_store = build_rag()
    else:
        print("\n📚 Using pre-built RAG store...")
    timings["RAG Setup"] = round(time.time() - t, 1)
    print(f"  ⏱️  RAG Setup: {timings['RAG Setup']}s")

    # ── Shared memory ─────────────────────────────────────────
    memory = SharedMemory(topic=topic)
    memory.vector_store = vector_store

    # ── Agent 1: Research (RAG first, then web) ───────────────
    print("\n" + "-" * 60)
    t = time.time()
    memory = research_agent.run(memory)
    timings["Research Agent"] = round(time.time() - t, 1)
    print(f"  ⏱️  Research Agent: {timings['Research Agent']}s")

    if on_agent_done:
        on_agent_done("Research Agent", timings["Research Agent"], memory)

    agent_cooldown("Writer Agent")

    # ── Agent 2: Writer ───────────────────────────────────────
    print("\n" + "-" * 60)
    t = time.time()
    memory = writer_agent.run(memory)
    timings["Writer Agent"] = round(time.time() - t, 1)
    print(f"  ⏱️  Writer Agent: {timings['Writer Agent']}s")

    if on_agent_done:
        on_agent_done("Writer Agent", timings["Writer Agent"], memory)

    agent_cooldown("Reviewer Agent")

    # ── Agent 3: Reviewer ─────────────────────────────────────
    print("\n" + "-" * 60)
    t = time.time()
    memory = reviewer_agent.run(memory)
    timings["Reviewer Agent"] = round(time.time() - t, 1)
    print(f"  ⏱️  Reviewer Agent: {timings['Reviewer Agent']}s")

    if on_agent_done:
        on_agent_done("Reviewer Agent", timings["Reviewer Agent"], memory)

    # ── Agent 4: Citation (generates all visuals internally) ──
    print("\n" + "-" * 60)
    t = time.time()
    memory = citation_agent.run(memory)
    timings["Citation Agent"] = round(time.time() - t, 1)
    print(f"  ⏱️  Citation Agent: {timings['Citation Agent']}s")

    if on_agent_done:
        on_agent_done("Citation Agent", timings["Citation Agent"], memory)

    # ── Summary ───────────────────────────────────────────────
    total = round(time.time() - pipeline_start, 1)
    timings["Total"] = total

    print("\n" + "=" * 60)
    print("   Pipeline Complete!")
    print("=" * 60)
    print(f"   Web results  : {len(memory.web_results)}")
    print(f"   Doc chunks   : {len(memory.rag_results)}")
    print(f"   Citations    : {len(memory.citations)}")
    print(f"   Issues fixed : {len(memory.review_notes)}")
    print(f"\n   Timings:")
    for k, v in timings.items():
        print(f"     {k:<20} {v}s")
    print("=" * 60)

    # Print LLM observability summary
    observability.print_session_summary()

    return {"memory": memory, "timings": timings}


if __name__ == "__main__":
    # Only runs when using CLI: python main.py "topic"
    # Not when imported by app.py
    from dotenv import load_dotenv
    load_dotenv()

    if len(sys.argv) > 1 and sys.argv[1] == "--history":
        show_history()
        sys.exit(0)

    # ── Build RAG before asking for topic ────────────────────
    print("\n📚 Setting up RAG (loading docs)...")
    _vector_store = build_rag()

    if len(sys.argv) > 1:
        topic = " ".join(sys.argv[1:])
    else:
        print("\nAI Research Agent Pipeline")
        show_history()
        topic = input("\nEnter your research topic: ").strip()
        if not topic:
            print("No topic entered. Exiting.")
            sys.exit(1)

    run(topic, vector_store=_vector_store)
