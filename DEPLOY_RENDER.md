# Render deployment (deployment branch)

This branch contains deployment-only configuration. The `main` branch and the
local Docker Compose workflow remain unchanged.

## Services

The Render Blueprint creates:

1. `research-pipeline-ui`: free React/Vite static site.
2. `research-pipeline-api`: free FastAPI web service.
3. `research-pipeline-llm`: free LiteLLM Docker web service.

The LiteLLM proxy retains the model aliases and configured guardrails. Its
optional PostgreSQL-backed Admin UI/model persistence and spend-log storage are
disabled in this free deployment because Render's free Postgres expires after
30 days. The application continues to call LiteLLM using the shared
`LITELLM_MASTER_KEY`.

## Required secret

During Blueprint creation, Render prompts for `GROQ_API_KEY`. Enter it only
in Render's secret field. Do not commit it to GitHub.

Render generates `LITELLM_MASTER_KEY` through the shared environment group.

## Important free-tier limitations

- Render free web services have 512 MB RAM and spin down after 15 minutes
  without inbound traffic; waking can take about a minute.
- Free web services have ephemeral filesystems. ChromaDB, generated PDFs,
  Markdown reports, and `memory_store.json` are temporary and can be lost on
  spin-down, restart, or redeploy.
- The backend loads the Hugging Face `all-MiniLM-L6-v2` embedding model at
  startup. Its memory use may exceed the free service's 512 MB limit. The
  first deployment is therefore a compatibility test, not a guarantee.
- Free services are intended for hobby/testing use, not production.
- The Render free instance-hour allowance is shared across free services in
  the workspace. Monitor usage and do not upgrade any resource without
  explicitly reviewing the cost first.

## Deploy

1. In Render, choose **New > Blueprint** and connect this repository.
2. Select the `deployment` branch (not `main`).
3. Review the resources: both web services must be **Free**, and the frontend
   must be a **Static Site**. Do not accept a paid plan or add a database.
4. Enter `GROQ_API_KEY` when prompted. Keep it secret.
5. Create the Blueprint and wait for all three deploys to finish.
6. Test the API health endpoint, then open the static-site URL and run one
   research topic. Confirm all four agents complete and both PDF/Markdown
   downloads work.

If the backend runs out of memory during RAG initialization, stop here rather
than upgrading automatically. We will need to adjust the deployment design
while keeping the local workflow unchanged.
