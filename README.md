[READ_ME_FIRST.md](https://github.com/user-attachments/files/36840463/READ_ME_FIRST.md)
# VERIFAI — Single Agent Tool


```
SUBMISSION/
├── 1 - Project Files/        ← Source code + dataset (deliverable 1)
│   └── verifai/
│       ├── agent.py            core agent: explicit loop, web_search, adversarial self-check
│       ├── main.py             FastAPI backend (/verify, /challenge)
│       ├── frontend/index.html single-file UI (gauge, trace, self-check, dig-deeper, trail)
│       ├── eval/               ← DATASET USED
│       │   ├── claims.json       15 labelled benchmark claims (ground truth)
│       │   └── eval.py           accuracy harness
│       ├── requirements.txt
│       ├── README.md           setup, run, architecture
│       ├── .env.example
│       └── .gitignore
└── 2 - Demo Video/
    ├── VERIFAI_Demo_Script.md     ← time-coded script to record from
    └── (add your recorded VERIFAI_Demo.mp4 here)   ← deliverable 2
```

## Status of each deliverable

| # | Deliverable | Status |
|---|---|---|
| 1 | Project Files (source + dataset) | ✅ Ready. `eval/claims.json` is the "dataset used" (for accuracy measurement; the agent itself reads live web sources). |
| 2 | Demo video (≤ 3 min) | ⏳ **You record it** — follow `2 - Demo Video/VERIFAI_Demo_Script.md`, then drop the `.mp4` in that folder. |

## A grader can run it in 4 steps (from `1 - Project Files/verifai/`)
```
pip install -r requirements.txt
cp .env.example .env          # then add an ANTHROPIC_API_KEY with credits
uvicorn main:app --reload     # open http://localhost:8000
python eval/eval.py           # optional: run the 15-claim accuracy benchmark
```

## ⚠️ Security
- Your real API key is **NOT** in this package (`.env` was deliberately excluded;
  only `.env.example` ships). Do not add your key before uploading.
- The keys you pasted in chat earlier should be rotated at console.anthropic.com.


## OR USE LOCALHOST:8000 ## 

Step 1 — go to the project

cd /User/Desktop/verifai
Step 2 — create your .env

cp .env.example .env
Step 3 — put your real API key in it 
Open it in TextEdit, replace your_key_here with your actual key (starts with sk-ant-), then save:

open -e .env
Step 4 — run the server (use the project's venv)

.venv/bin/python -m uvicorn main:app --reload
Then open http://localhost:8000 in your browser.
Or test headless (no browser)

.venv/bin/python agent.py "Humans have five senses" full
