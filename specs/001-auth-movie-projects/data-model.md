# Data Model

All tables are owned by the backend SQLAlchemy metadata. Domain entities use plain typed Python; SQLAlchemy table
classes are infrastructure objects, not public response schemas. Times are UTC timestamptz.
UUIDv4 identifiers are generated server-side. No title, email, or filename becomes an object prefix.

## Accounts

| Entity | Fields and constraints |
|---|---|
| User | UUID id PK; email_normalized unique nonnull; display_name nullable; email_verified_at nullable; password_hash nullable; created_at; updated_at |
| SignInIdentity | UUID id; user_id FK; provider enum credentials/google/github; subject string; unique(provider, subject); unique(user_id) for this release's one sign-in method |
| Session | UUID id; user_id FK; token_hash unique; issued_at; expires_at <= issued_at + 7 days; revoked_at nullable |
| AccountChallenge | UUID id; user_id FK; purpose verify_email/reset_password; token_hash unique; expires_at; consumed_at nullable; created_at |
| ThrottleWindow | key_hash; purpose; window_start; count; blocked_until; unique(key_hash, purpose, window_start) |
| MailOutbox | UUID id; challenge_id FK; encrypted_payload; state pending/sending/sent/failed; attempts; next_attempt_at; lease_until; created_at; expires_at |

Email is trimmed and case-folded consistently at input and storage; aliases are not collapsed.
Passwords are 15–128 Unicode characters, never trimmed. A credentials identity uses immutable
user ID as subject; email lookup happens through User. Provider subjects never change when names
or emails change. Resolve existing provider subjects before looking at current provider email.
Reject a new identity whose verified email collides with any existing account. No identity linking.

Verification changes pending -> verified exactly once. Verification TTL is 24h; reset TTL is 30m.
Issuing a replacement challenge invalidates previous unused challenges of the same purpose.
Reset consumes the challenge, replaces the password hash, and revokes all sessions atomically.
Unknown emails and provider-only reset requests have the same public acknowledgment but no reset.
Registration does not overwrite an existing pending account; use verification resend instead.
Challenge GET displays a confirmation form; only POST consumes it to avoid email scanner effects.

Throttles are atomic in PostgreSQL, including unknown normalized addresses. Five failed credential
attempts per account/source pair within 15 minutes deny further attempts until that window ends.
Delivery requests use a combined per-destination budget of three messages/hour for verification
and reset. Trusted ingress supplies source IP; never trust arbitrary forwarded browser headers.
Store keyed hashes of throttle identifiers, expire windows, and avoid email/token logging.

## Projects and uploads

| Entity | Fields and constraints |
|---|---|
| MovieProject | UUID id PK; owner_id FK; title; description; duration_seconds numeric; language text; video_type enum narrative/dialogue/mixed; bucket_name; prefix; state; created_at; updated_at |
| CreationAttempt | UUID id PK; project_id unique FK; owner_id FK; idempotency_key UUID; payload_digest; expected_image_sha256; state; lease_token nullable; lease_until nullable; expires_at; last_error_code nullable; unique(owner_id,idempotency_key) |
| ReferenceImage | UUID id; project_id unique FK; original_filename; content_type; size_bytes; sha256; bucket_name; object_key; object_generation; state reserved/stored/attached/deleting/deleted; uploaded_at nullable |

Title: 1–120 trimmed characters. Description: 1–2,000 trimmed characters. Duration is finite and
positive, stored as unconstrained PostgreSQL numeric and carried as a decimal string on the wire;
never convert to binary floating point or round to chunk boundaries. Language is a nonblank
trimmed string preserving the chosen label; no inferred browser/account language or translation.
Video type is exactly narrative/dialogue/mixed with the meanings in the specification.
Reject numeric NaN/infinities explicitly, including at persistence boundaries.

Project prefix is exactly `<project-id>/`; output URI is `gs://<bucket_name>/<project-id>/`.
Persist bucket_name at reservation, so configuration changes do not relocate existing projects.
Only server settings provide the bucket. Reference object is `<project-id>/reference.<ext>` where
extension is selected from decoded jpeg/png/webp format, not the original filename. Retain original
bytes; any derived preview is separate. Enforce image size 1–20,971,520 bytes and static images.
Limit width × height to 40,000,000 pixels inclusive, isolated-worker memory to 512 MiB
(536,870,912 bytes), and validation wall time to 10 seconds from worker start through decode.
The supervisor terminates workers exceeding either resource budget; never store partially validated bytes.
Unique(bucket_name,prefix) and unique(bucket_name,object_key) prevent overlapping ownership.
ReferenceImage belongs to the same project/owner as its attempt; all access queries enforce owner.

## Creation lifecycle and consistency

1. Validate all fields, configured bucket, declared image metadata and idempotency key. Reserve a
   UUID project in `pending_upload` plus attempt and image row in one transaction. Reservation is
   not successful draft creation. Return the same reservation for a matching retry.
2. Digest a canonical payload including normalized fields and declared file SHA-256. Same owner/key
   with changed payload returns conflict. A different deliberate creation uses a new key.
3. Claim an upload lease with compare-and-set. Concurrent submissions get status/in-progress,
   not concurrent writes. Read bounded bytes into a spooled file, check checksum and actual format,
   decode in an isolated process, enforce timeout/memory budget, reject animations.
4. Upload original bytes create-only. Store metadata project_id, attempt_id, sha256. On a timeout
   or precondition collision, fetch the deterministic object's metadata and verify the same digest,
   size, and ownership markers before reuse. Never overwrite a mismatched object.
5. Recheck active session and original owner; transactionally verify the lease and attempt state,
   record generation, attach ReferenceImage, mark project `draft` and attempt `completed`.
6. Lost response: retry/status returns that completed project. Session expiry: uploaded object stays
   unattached and can be reconciled after the same owner reauthenticates; another user receives 404.

Attempt states: `pending_upload -> uploading -> completed`; transient failure -> `retryable_failure`
-> uploading; expired abandoned attempt -> `cleaning -> expired`. Completed is terminal.
Project states: pending_upload -> draft, or pending_upload -> abandoned. List only draft projects;
return explicit attempt state via its owner-only endpoint for recovery. No video-generation state.

Uploads have bounded leases; workers renew only while processing valid data. Expire incomplete
attempts after one hour from reservation (maximum upload execution 10 minutes). Cleanup worker runs
every five minutes, locks/CASes an expired inactive attempt to cleaning, and only then deletes its
specific generation. Claim cleaning with a fresh lease_token and lease_until = database time +
five minutes, reusing the attempt lease fields. A cleaning attempt whose lease expires can be
reclaimed by CAS with a new token on the next worker pass. Every state update requires the current
unexpired lease token; stale workers cannot finalize cleanup. Finalization cannot win after cleaning owns that state. If DB/object metadata
is uncertain, reconcile before deleting. Persist the verified object generation before deletion.
Delete only that generation; an already-missing generation counts as success. After deletion,
atomically mark the reference deleted, project abandoned, and attempt expired, clearing its lease.
A crash before deletion or after deletion but before commit is recovered by lease reclaim and
the same idempotent generation-specific delete. Never delete a replacement generation.
Worker retries delete failures and alerts well before 24h;
external outages can prevent the deadline and must be reported, never hidden as successful cleanup.
Keep expired attempt/idempotency tombstones to prevent replay from creating duplicates. The client
may explicitly begin a new attempt/key after expiry. Never remove completed project objects.

## Access and lifecycle limits

Private image responses use authenticated proxy streaming, no public or signed bearer URLs.
Session validity and ownership are checked for each request, including finalization and previews.
No account deletion, reference replacement, or project editing is introduced. No migration of local
`output_videos/` or ADK sessions. New generation features must consume the stored project constraints
and write all video/assets under the same project prefix.
