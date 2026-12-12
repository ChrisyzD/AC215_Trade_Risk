"""A small agent harness: a model that calls read-only tools until it calls the one that ends the run.

It knows nothing about trade. A task (v2/verify.py is the first) brings its instructions, its tools and its checks:

    loop.py      the loop, its limits (turns, cost, time), the trace of every tool call
    gemini.py    Gemini on Vertex AI behind the loop's Chat interface, with the price of each call
    ledger.py    what runs cost, appended to a file, so a daily cap survives a restart

Why our own loop and not a framework: the loop is about a hundred lines on the Gemini calls the API already makes,
every step of it is in the trace the page shows, and its limits are ours (docs/official-verification/PLAN_VERIFY.md).
"""
