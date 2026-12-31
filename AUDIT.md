# Upgrade audit
- Replaced anonymous cookie identity with password-gated, HMAC-signed, expiring single-owner sessions.
- Added origin checks, CSP, security headers, upload byte and image pixel limits, bounded rate tracking and concurrent generation guards.
- Removed external font and inline scripts/styles; rebranded and added responsive dark UI and login.
- Added bounded recent context, transcript limits, embedding failure fallback, mismatched vector filtering, and coaching prompt improvements.
- Added tests for login, origin enforcement, deletion, logout, headers and image validation. Original retrieval tests retained.
- Remaining risks: shared password, no server-side session revocation, in-memory rate limiting, plaintext database, prompt injection, provider availability, no dependency lock or vulnerability scan. Streaming failures are displayed as text; full end-to-end behavior remains unverified. Request middleware uses Starlette's private receive attribute and needs regression testing against pinned framework versions. Public multi-user deployment is not recommended yet.

## Deployment review
- Fixed root-only virtual environment permissions under installer umask; copy only required application files.
- Bound Nginx request size to 33 MiB, use ACME webroot with a dedicated renewal timer, and check HTTPS after startup.
- Prevent overwriting existing installation files. Added systemd hardening and expanded repository secret/runtime exclusions.
- Actual EC2, certificate issuance and live NVIDIA model tests remain release gates.
