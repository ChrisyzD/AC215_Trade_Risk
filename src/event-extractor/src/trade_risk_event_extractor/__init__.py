"""Event extraction: layer 3's output in, event mentions of two types (policy, disruption) out.

    layer 3 run (data processor) --inputs--> input run, each article routed to a scope
        --l3input--> dataset run + full-text run (cleaned text in chunks)
        --extractrun (scope policy: extraction.py | scope disruption: disruption.py)--> extraction runs
        --unified--> event_mentions (schema.EVENT_MENTIONS) --> event clustering

The data processor's code is never imported: its outputs are read as files (upstream.py), as event clustering reads
this package's. The modules came from trade_risk_processor.event_data (now compatibility aliases of these) and
trade_risk_processor.policy_input (now inputs.py; its alias was removed).

The offline gold event dataset (build.py: articles with weak AI event labels from the committed gold files, and
textrun/fulltext.py: their pages fetched) is the older input path of the same extractor; its three tables (articles,
weak_labels, splits) are kept apart so that no source field is ever filled from a label or a model.
"""
