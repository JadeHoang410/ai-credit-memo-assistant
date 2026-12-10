#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/src"
python3 download.py          # SEC filings + XBRL answer key for 45 companies
python3 answer_key.py
python3 extract.py           # Haiku, Sonnet, Opus data sheets (results cached)
python3 evaluate.py ../outputs/extractions_v2 _all
python3 routing.py           # checks and routing, development and holdout
python3 charts.py
python3 memo.py              # memo drafts with quote checks
python3 business_case.py
