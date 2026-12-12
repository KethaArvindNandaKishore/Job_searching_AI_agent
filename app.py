# app.py - a simple web dashboard for my job agent
import pandas as pd
import streamlit as st
from pypdf import PdfReader

import main as agent  # reuse all the functions I already wrote in main.py

st.set_page_config(page_title="AI Job Hunt Agent", page_icon="🤖", layout="wide")
st.title("🤖 AI Job Hunt Agent")
st.write("Upload your CV, choose what to search for, and let Claude score new jobs for you.")

# ---------- SIDEBAR: your inputs ----------
with st.sidebar:
    st.header("Your settings")
    cv_file = st.file_uploader("Your CV (PDF)", type="pdf")
    terms_text = st.text_area(
        "Job titles (one per line)",
        "Werkstudent Data Analyst\nWerkstudent Business Analyst\nWerkstudent Data",
    )
    location = st.text_input("City", "Essen")
    radius = st.slider("Radius (km)", 10, 200, 100, step=10)
    days = st.slider("Posted in the last N days", 1, 14, 3)
    max_jobs = st.slider("Max jobs to score", 5, 30, 10)
    min_note = st.slider("Write cover notes from score", 50, 100, 75, step=5)
    start = st.button("🔍 Find and score jobs", type="primary")

    # ---------- WHEN THE BUTTON IS CLICKED ----------
if start:
    if cv_file is None:
        st.error("Please upload your CV first.")
        st.stop()

    cv = "\n".join(page.extract_text() or "" for page in PdfReader(cv_file).pages)

    # pass the sidebar choices into main.py's settings
    agent.LOCATION = location
    agent.RADIUS_KM = radius
    agent.DAYS_BACK = days

    jobs = {}
    with st.spinner("Searching the job board..."):
        for term in [t.strip() for t in terms_text.splitlines() if t.strip()]:
            for raw in agent.search_jobs(term):
                job = agent.normalise(raw)
                if job["id"]:
                    jobs[job["id"]] = job
    jobs = list(jobs.values())[:max_jobs]

    if not jobs:
        st.warning("No jobs found. Try more days, a bigger radius or other titles.")
        st.stop()

    progress = st.progress(0.0, text="Scoring jobs...")
    for i, job in enumerate(jobs, 1):
        job["description"] = agent.get_description(job["id"])
        result = agent.score_job(cv, job)
        job["score"] = int(result.get("score", 0))
        job["reasons"] = result.get("reasons", [])
        job["german"] = result.get("german_required", "unknown")
        job["note"] = agent.write_note(cv, job) if job["score"] >= min_note else ""
        progress.progress(i / len(jobs), text=f"Scored {i} of {len(jobs)}: {job['title']}")

    jobs.sort(key=lambda j: j["score"], reverse=True)
    st.session_state["jobs"] = jobs  # remember results when the page refreshes

    # ---------- SHOW THE RESULTS ----------
jobs = st.session_state.get("jobs")
if jobs:
    scores = [j["score"] for j in jobs]
    c1, c2, c3 = st.columns(3)
    c1.metric("Jobs scored", len(jobs))
    c2.metric("Best match", f"{max(scores)}/100")
    c3.metric("Strong matches", sum(s >= min_note for s in scores))

    table = pd.DataFrame([
        {"Score": j["score"], "Job": j["title"], "Company": j["company"],
         "City": j["city"], "German": j["german"], "Link": j["url"]}
        for j in jobs
    ])
    st.dataframe(
        table,
        hide_index=True,
        column_config={
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
            "Link": st.column_config.LinkColumn("Link", display_text="Open"),
        },
    )

    st.subheader("Details")
    for j in jobs:
        with st.expander(f"{j['score']}/100 · {j['title']} – {j['company']}"):
            for reason in j["reasons"]:
                st.write("•", reason)
            st.write("**German needed:**", j["german"])
            st.link_button("Open job posting", j["url"])
            if j["note"]:
                st.text_area("Draft cover note", j["note"], height=200, key=f"note_{j['id']}")

    st.download_button("⬇️ Download as CSV", table.to_csv(index=False), "jobs.csv", "text/csv")
else:
    st.info("👈 Upload your CV, check the settings, and click **Find and score jobs**.")