"""Submit all required queries and wait for results. Run while the API is listening."""

import time

import httpx

QUERIES = [
    "How does the pH scale work?",
    "Why do atoms form covalent bonds?",
    "What is the difference between ionic and covalent bonding?",
]

with httpx.Client(base_url="http://localhost:8000", timeout=30) as client:
    jobs = [
        client.post(
            "/api/v1/videos", json={"query": query}, headers={"Idempotency-Key": f"demo-{i}"}
        )
        .raise_for_status()
        .json()
        for i, query in enumerate(QUERIES)
    ]
    pending = {job["id"] for job in jobs}
    while pending:
        for job_id in list(pending):
            job = client.get(f"/api/v1/videos/{job_id}").raise_for_status().json()
            print(job_id, job["status"], f"{job['progress']}%")
            if job["status"] in ("completed", "failed"):
                pending.remove(job_id)
        time.sleep(2)
    print("Open http://localhost:8000/docs to inspect or download artifacts.")
