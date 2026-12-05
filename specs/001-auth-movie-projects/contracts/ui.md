# UI Contracts

## Routes

- `/login`: email/password form, Google and GitHub buttons, registration/recovery links.
- `/register`: email, password policy, validation; generic check-email acknowledgment.
- `/verify-email`: challenge confirmation/resend; GET must not consume a token.
- `/forgot-password` and `/reset-password`: generic request acknowledgment and reset form.
- `/projects`: authenticated project list, empty state, new project action.
- `/projects/new`: creation form and upload progress; completed creation navigates to detail.
- `/projects/{id}`: owner-only saved metadata and private reference preview, draft status.

No edit/delete/share/generate actions in this feature. A protected page reads authoritative session
state before rendering. Layout gating alone is insufficient; its data service and API enforce access.

## Forms and ownership

Every form has `forms/<operation>/index.ts` exporting a React Hook Form hook, `schema.ts`, inferred
`types.ts`, `defaultValues.ts`, and `mappers.ts`. UI lives in matching PascalCase component folders
with `index.tsx`. Hooks use reusable mutation hooks; those call services and then shared HTTP client.
Forms own File selection and field errors; TanStack Query owns server state. No duplicate Zustand
or React Context form state. Use exact public DTOs and centrally defined query keys.

Create form fields: title, description, duration in seconds, language, type, and one image. All
required. Type starts unselected and displays the three exact definitions from spec.md. Duration
and language have no inferred defaults. Use string duration through validation/mapping to avoid
floating-point changes. Image input explains characters and environment; preview offers reselection
before submission. Surface accepted formats, 20 MiB and 40-million-pixel limits before file selection.
Show field-specific image validation-limit errors with guidance to choose a smaller image;
worker unavailability shows a retry action. A local preview never establishes server acceptance.

Create states: editing -> reserving -> transferring -> validating/storing -> completed, or retryable
failure. File byte progress uses the shared HTTP transport's upload-progress facility, never an
HTTP call in a component. Do not label transfer completion as storage success. Poll the attempt
endpoint with backoff while processing. Preserve the same attempt/key for retries and same-owner
reauthentication; clear on logout/account switch. Reload may require image reselection.

Project reference preview uses the authenticated BFF endpoint, no shared image optimization. Revoke
local object URLs on reselection/unmount/logout. Clear QueryClient and sensitive local form state
on logout and account change; revalidate session on focus/pageshow and cross-tab logout. Conceal
private content until validation completes on history restoration.

## Accessibility and validation

Material UI supplies the component baseline and theme. Label fields, link errors to inputs, provide
keyboard focus for the first error, announce status changes without stealing focus, and keep visible
retry paths. Pending submit cannot start duplicate work. Automated tests cover keyboard flows,
form errors, no sensitive session fields in browser output, upload phases, and cross-account caches.
