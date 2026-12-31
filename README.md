# mr.anuragonline
Private, lightweight AI conversation coach using FastAPI, SQLite and NVIDIA NIM. No frontend build or external fonts.

## Run locally
Python 3.11+. Create a NVIDIA API key at https://build.nvidia.com and confirm the configured models are available to your account.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```
Set SESSION_SECRET to the generated value, ACCESS_PASSWORD to a unique strong password, and NVIDIA_API_KEY to your key. Do not use example credentials. Run `python -m pytest` and `uvicorn app.main:app --port 8000`. Open http://localhost:8000. On Windows activate with `.venv\Scripts\activate`.

## Deployment (private single-owner instance)
Set PRODUCTION=true, COOKIE_SECURE=true and PUBLIC_ORIGIN to the exact HTTPS origin (no trailing slash). Run one worker behind an HTTPS reverse proxy with a body-size limit (e.g. 33 MB for defaults), request timeouts, and streaming buffering disabled. Restrict direct access to the app port. Docker: `docker build -t mr-anuragonline .` then `docker run --env-file .env -p 127.0.0.1:8000:8000 -v mr-anuragonline-data:/srv/data mr-anuragonline`. Use a private network or correctly configured trusted proxy for client IP handling. Back up SQLite using its backup API, encrypt backups and restrict filesystem access. Rotate the session secret to invalidate all existing sessions. Logout removes the browser cookie, not stolen copies. This is a shared single-owner password, not a multi-user account system. Existing anonymous chats are not automatically migrated to the new owner.

## AI and privacy
Edit config/instructions.md to change coaching behavior. Put trusted text, Markdown or text-based PDFs in knowledge/ and restart to index. Screenshot images are resized and stripped of metadata; transcripts and conversation history are stored in SQLite and sent to NVIDIA as needed. Delete a chat to remove its active database records; backups and SQLite remnants may persist. No guarantee of unlimited context, prompt injection resistance or model availability. Retrieval can degrade gracefully when embedding or reranking is unavailable. Use only authorized screenshots, and do not send real personal data to trial endpoints. Check provider terms, retention and production licensing before use.

## Release gates
This is a hardened private-deployment candidate, not a certified production service. Before public launch implement individual accounts, revocable sessions, password hashing or OIDC, consent and retention controls, moderation, encrypted storage, distributed rate limiting if scaling, dependency locking/scanning, operational monitoring, load testing, live model integration tests and an independent security review. No live NVIDIA calls or browser visual tests were performed in this environment.

## Amazon Linux 2023 deployment
Use a dedicated EC2 instance with DNS pointing to its public IP and inbound TCP 80/443; restrict SSH to your IP. Do not expose 8000. Run `sudo bash deploy.sh chat.example.com admin@example.com` from the extracted project. Enter the NVIDIA key at the hidden prompt. The script generates a password and session secret, installs dependencies, issues TLS, and enables systemd services and certificate renewal. It refuses to overwrite an existing installation, including its Nginx config and service directory. Certificate renewal uses the ACME webroot and reloads Nginx without stopping it. Use an up-to-date Amazon Linux 2023 AMI (2023.3 or newer). Store the generated password securely. If installation fails, inspect logs and manually resume or remove only the partial installation after safeguarding any secrets and data. The installer is intentionally first-install only. This is a private single-owner deployment, not a multi-user service.

## Response style and conversation memory
The default is two short, copy-ready options in the user’s demonstrated texting style; advice is adapted to the situation and consent. The original concise texting playbook is in `knowledge/texting_playbook.md`. Do not add third-party books or private conversations to the public repository.

Memory compacts older messages once eight are eligible or the configured character threshold is met, retaining recent unsummarized messages within a bounded window (24 by default when compaction fails). The summary distinguishes actual messages from drafts and retains relevant style, boundaries and confirmed facts. Summaries and retrieval are best-effort, not guaranteed recall; compaction may make additional NVIDIA API calls.

## Curated knowledge base
The `knowledge/guidance/` directory contains original, small topic-focused notes adapted from the themes of ten supplied PDFs, with no verbatim book passages or canned texting lines. See `docs/knowledge-sources.md` for scope and exclusions. The existing RAG indexer automatically processes the Markdown files when the application starts; the changed file digest triggers reindexing. Embeddings and relevant excerpts are processed by NVIDIA. Source PDFs were not committed.

If you have permission to use additional full-text PDFs with this external processing workflow, place them only in the private instance's `knowledge/private/` directory (not the public Git repository) and restart. Git and Docker exclude these PDFs by default. No upload of the originals is required for the curated guidance. Reindexing uses provider credits and can be delayed by an unavailable API.

For an existing native EC2 installation, pull the new code into the checkout, then copy just the curated guidance into the installed knowledge folder. Run from the checkout:
```sh
git pull --ff-only
sudo install -d -m 755 /opt/mr-anuragonline/knowledge/guidance
```

Then sync the new notes and restart (preserves private PDFs, existing data and secrets):
```sh
sudo rsync -a knowledge/guidance/ /opt/mr-anuragonline/knowledge/guidance/
sudo systemctl restart mr-anuragonline
sudo journalctl -u mr-anuragonline -n 100 --no-pager
```
Check for the indexing success log: `indexed ... chunks from ... files`. If indexing fails, check the NVIDIA key, model availability and network access; the app can continue serving with the previous index.
