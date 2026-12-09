# Tests

Run (no network, ~2s):

    ~/workspace/.venv-stocks/bin/python ~/workspace/stocks/tests/run_tests.py

15 regression tests encoding current behavior for bug classes that
shipped once: NVDA buy+sell area contradiction, options bad-pull
guard, score/value verdicts, CN ZH score tip, TA message builders
(against fixtures/ snapshots of ta_latest.json / ta_latest_cn.json),
weekend intraweek guard, shared monthly download, atomic state IO.
Run before committing engine changes.
