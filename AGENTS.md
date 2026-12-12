# Agent instructions

- Keep the README focused on inspecting the results and running a small trial.
- Use `.local/` for checkouts, downloads, candidate patches, and run evidence. Keep credentials in the account credential store outside the checkout. Never commit model logs, credentials, or evaluator inputs. Run coding and grading in separate environments.
- Keep published task identifiers, digests, and scores traceable to the frozen manifests. Never overwrite the published cells with rerun results.
- Run `python3 scripts/summarize.py` after changes to the result data and `python3 -m unittest discover -s tests` after changes to scripts.
