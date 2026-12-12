# AI Job Hunt Agent

An AI agent that runs every morning, finds new data jobs in Germany from the
Arbeitsagentur API, scores each one against my CV with Claude, drafts cover
notes for the best matches and emails me a digest.

Tech: Python, Claude API, REST APIs, Gmail SMTP, GitHub Actions

How it works: get data -> AI scores it -> email -> runs daily on a schedule