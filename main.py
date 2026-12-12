# main.py - my AI job hunt agent
import base64
import json
import os
import smtplib
from datetime import date
from email.mime.text import MIMEText
from pypdf import PdfReader

import requests
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()  # reads the secrets from .env

# ---------- SETTINGS: change these to fit you ----------
SEARCH_TERMS = ["Data Analyst", "Business Analyst", "Werkstudent Data"]
LOCATION = "Essen"
RADIUS_KM = 100
DAYS_BACK = 2
MAX_JOBS = 15
MIN_SCORE_FOR_NOTE = 75
MODEL = "claude-haiku-5-5"

API = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc"
HEADERS = {"X-API-Key": "jobboerse-jobsuche", "Accept": "application/json"}
SEEN_FILE = "seen_jobs.json"

# ---------- STEP 1: GET DATA ----------
def search_jobs(term):
    params = {"was": term, "wo": LOCATION, "umkreis": RADIUS_KM,
              "angebotsart": 1, "veroeffentlichtseit": DAYS_BACK, "size": 50}
    r = requests.get(f"{API}/v6/jobs", headers=HEADERS, params=params, timeout=30)
    if r.status_code != 200:
        print("Job board said", r.status_code, "for", term)
        return []
    data = r.json()
    return data.get("ergebnisliste") or data.get("stellenangebote") or []


def normalise(raw):
    ref = raw.get("referenznummer") or raw.get("refnr")
    place = raw.get("arbeitsort") or {}
    return {
        "id": ref,
        "title": raw.get("stellenangebotsTitel") or raw.get("titel") or raw.get("beruf") or "",
        "company": raw.get("firma") or raw.get("arbeitgeber") or "",
        "city": place.get("ort", ""),
        "url": f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}",
    }

def get_description(ref):
    encoded = base64.b64encode(ref.encode()).decode()
    try:
        r = requests.get(f"{API}/v4/jobdetails/{encoded}", headers=HEADERS, timeout=30)
        if r.status_code == 200:
            d = r.json()
            return d.get("stellenangebotsBeschreibung") or d.get("stellenbeschreibung") or ""
    except requests.RequestException:
        pass
    return ""


def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f)

# ---------- STEP 2: THINK ----------
client = Anthropic()  # finds ANTHROPIC_API_KEY by itself


def ask_claude(prompt, max_tokens=2000):
    reply = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in reply.content if b.type == "text").strip()


def score_job(cv, job):
    prompt = f"""You are a careful recruiter. Compare this CV with this job.

CV:
{cv}

JOB: {job['title']} at {job['company']} in {job['city']}
DESCRIPTION:
{job['description'][:4000] or 'no description'}

Answer with ONLY JSON in exactly this shape:
{{"score": 0-100, "reasons": ["...", "...", "..."], "german_required": "none/basic/fluent/unknown"}}"""
    text = ask_claude(prompt)
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        print("Claude said:", text)
        return {"score": 0, "reasons": ["Could not read answer"], "german_required": "unknown"}


def write_note(cv, job):
    prompt = f"""Write a short, warm cover note (max 120 words) from me to this employer.
Use real facts from my CV that match the job. No placeholders like [Name].

MY CV:
{cv}

JOB: {job['title']} at {job['company']}
DESCRIPTION:
{job['description'][:3000]}"""
    return ask_claude(prompt, max_tokens=400)

# ---------- STEP 3: ACT ----------
def send_email(subject, body):
    sender = os.getenv("GMAIL_ADDRESS")
    password = os.getenv("GMAIL_APP_PASSWORD")
    to = os.getenv("EMAIL_TO") or sender
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(sender, password)
        server.send_message(msg)
    print("Email sent to", to)

# ---------- PUT IT ALL TOGETHER ----------
def main():
    from pypdf import PdfReader
    if os.path.exists("cv.pdf"):
        cv = "\n".join(page.extract_text() or "" for page in PdfReader("cv.pdf").pages)
    else:
        with open("cv.txt", encoding="utf-8", errors="ignore") as f:
            cv = f.read() 
    seen = load_seen()

    jobs = {}
    for term in SEARCH_TERMS:
        print("Searching:", term)
        for raw in search_jobs(term):
            job = normalise(raw)
            if job["id"] and job["id"] not in seen:
                jobs[job["id"]] = job
    new_jobs = list(jobs.values())[:MAX_JOBS]
    print(len(new_jobs), "new jobs to score")
    if not new_jobs:
        send_email("Job digest: no new jobs today", "Nothing new today.")
        return

    for i, job in enumerate(new_jobs, 1):
        print(f"[{i}/{len(new_jobs)}] {job['title']} - {job['company']}")
        job["description"] = get_description(job["id"])
        result = score_job(cv, job)
        job["score"] = int(result.get("score", 0))
        job["reasons"] = result.get("reasons", [])
        job["german"] = result.get("german_required", "unknown")
        job["note"] = write_note(cv, job) if job["score"] >= MIN_SCORE_FOR_NOTE else ""
        seen.add(job["id"])

    new_jobs.sort(key=lambda j: j["score"], reverse=True)
    lines = [f"Job digest for {date.today():%d %B %Y}: {len(new_jobs)} new jobs\n"]
    for j in new_jobs:
        lines.append(f"[{j['score']}/100] {j['title']} - {j['company']} ({j['city']})")
        lines.append(f"German needed: {j['german']}")
        for reason in j["reasons"]:
            lines.append(f"  - {reason}")
        lines.append(f"  Link: {j['url']}")
        if j["note"]:
            lines.append(f"\n  Draft cover note:\n{j['note']}")
        lines.append("-" * 50)

    send_email(f"Job digest: best match {new_jobs[0]['score']}/100", "\n".join(lines))
    save_seen(seen)


if __name__ == "__main__":
    main()