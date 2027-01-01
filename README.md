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

## Messenger interface and chat imports
Create a named conversation, rename it with the pencil button, search the conversation list, or import a chat export using the composer. Supported formats: UTF-8 TXT, JSON containing a message array (or an object with `messages`), and HTML/HTM. Generic HTML is converted to visible text without running scripts or loading remote images. JSON sender/date/content fields are preserved where supported; arbitrary proprietary export schemas and encrypted/ZIP exports are not supported. The browser uploads files in 1 MiB pieces automatically; select multiple exports without manually splitting them. The configurable per-file storage safety limit defaults to 512 MiB (`MAX_IMPORT_MB` in the server environment). The app checks free disk space. Full extracted text is stored in separate indexed SQLite segments with a small chat preview and a paginated full-transcript reader. The model receives a bounded recent excerpt and locally retrieved relevant earlier passages across all imported archives, not the entire transcript on every turn. Large pasted text is treated as an import. Use only conversations you have permission to share; relevant text may be sent to NVIDIA for replies.

The web application now starts independently of background knowledge indexing. It stores text chunks first so local keyword retrieval works even when NVIDIA embeddings time out, then attempts semantic vectors in smaller batches. Chat completion and screenshot transcription try the configured fallback model when the primary fails; if both fail, the UI preserves the draft for retry. Live model availability must be checked on the deployment, and keyword search is not equivalent to semantic retrieval.

### Upgrade an existing Amazon Linux installation
From the original Git checkout, run:
```sh
git pull --ff-only
sudo bash update.sh
```
This backs up the existing SQLite database and code into a root-only directory, copies updated application files without replacing credentials, certificates or private PDFs, restarts the service and checks local health. It is not a substitute for off-instance backups; inspect failures before attempting a manual restore. Do not rerun the first-install script.

If the access password has been shared or exposed, rotate both the password and session signing secret immediately:
```sh
sudo bash deploy/rotate-access.sh
```
Run this in a private terminal, save the new password securely, and sign in again. Existing sessions are invalidated after service restart.

### Large archive storage
There is no fixed character limit or fixed number of saved imports. Actual capacity depends on EC2 disk space. Uploads are finalized atomically; unfinished staging files are cleaned on subsequent upload starts after 24 hours or on cancellation. JSON supports top-level arrays and objects with a messages array. Local SQLite FTS5 retrieval is used when available, with a keyword fallback otherwise. Keyword retrieval is not exhaustive recall. Existing short imports remain accessible. Increase `MAX_IMPORT_MB` only with sufficient disk capacity; your Nginx 33 MiB request limit does not need to change because requests are 1 MiB.

### Context-aware tone coaching

By default the coach makes a short evidence-focused assessment before drafting. It looks
at the actual recipient's latest message and surrounding exchange, flags ambiguous tone,
tracks an existing thread, separates draft suggestions from real messages, and matches
the user's own language and texting style. The default response is brief guidance plus
one copy-ready reply; use "only reply", "give options" or "analyze deeper" to change the
format. The Copy reply control copies the draft without the coaching note.

The two-stage workflow runs on demand with NVIDIA (no new local model or GPU).
`ANALYSIS_MODEL` optionally selects a separate supported model; if blank, it uses
`CHAT_MODEL`. A failed assessment falls back to single-pass drafting. Set
`TONE_ANALYSIS_ENABLED=false` to use single-pass mode, or adjust
`ANALYSIS_MAX_TOKENS` (default 4096). Two passes may increase latency and API use.
Model identifiers remain configurable and must be available for your NVIDIA account.
Tone is an interpretation, not a verified emotion or intention; incomplete or ambiguous
exchanges may require a clarification. The coach uses bounded excerpts, not every archived
message on every request. Newly added logic also checks the beginning of the latest upload
for reverse-order exports. No private screenshots or transcripts are bundled.

### Digital wingman: saved coaching context

Open **Coaching context** in the composer (or **Set coaching context** on an empty chat).
Optionally set your sender label, the recipient's sender label, relationship stage, vibe,
language, current goal, preferred response format, and relevant notes. Each named chat
keeps its own settings; use Reset and Save context to clear them. Sender labels help
interpret named chat exports. The current request and actual conversation take priority
over saved preferences, and the coach can ask for clarification if evidence is missing.
Settings are stored in the existing private SQLite database and deleted with their chat.
Both the tone-assessment and drafting calls receive the configured context, so relevant
details are sent to your NVIDIA provider. Do not enter sensitive information unnecessarily.

### Overall relationship dynamics

Use **Analyze overall chat** or ask "check", "overall dynamics", or "romantic potential".
The app now distinguishes whole-history assessment from reply drafting. Both model passes
receive excerpts spread across the imported histories (up to 16 file-order windows), not
only the latest messages or keyword hits. Detailed requests also pull a few extra keyword cues for care, plans, banter and boundaries where SQLite FTS is available, and scan every stored segment
locally for recognizable timestamped WhatsApp-style message headers; the structural
results are cached per import and are deleted with the conversation. The report separates
observable participation, tone and changes over time from uncertain interpretations,
and flags inconsistent sender identities. Generic TXT/HTML/JSON still receive text
samples even if timestamps are unsupported by the header parser. Exports can overlap
or be reverse ordered; counts are not interest scores. The AI sees bounded excerpts,
not the entire archive at once, so analysis can miss events between samples. Relevant
excerpts are sent to NVIDIA; header scans run locally.
