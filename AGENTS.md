# Nusa JMIS T27

This branch is the Python-first implementation of JMIS Experiment Specification v0.3.
Read README.md and docs/t27-jmis-experiment.md before changing the protocol.
Use the locked Python 3.12 environment and local pytest; no Docker or hosted CI is required.
Use scripted/HTTP mocks only until the owner authorizes paid calls and the study budget guard passes.
Keep ground truth and hidden checks out of worker and verifier context. Do not commit credentials, run
logs, transcripts, or data without approval. Do not retarget or merge the historical branch without approval.
