# SP-API Credentials Rotation

A self-contained, reusable microservice that **automatically rotates an Amazon
SP-API (Login with Amazon) client secret** before it expires, and stores the
current value in AWS Secrets Manager for other services to read.

Amazon requires the LWA **client secret** to be rotated every **180 days**. This
service does it automatically and unattended, so no human has to remember.

## Two ways to use it

Yes, this **is** a microservice: it owns one responsibility (rotate one app's
client secret), deploys as its own SAM stack, and talks to the outside world only
through SQS (in) and Secrets Manager (out). That gives you two ways to adopt it:

1. **Standalone (use this repo as a template).** Click *Use this template* (or
   fork/clone), fill in your `Stage`/`region`/`AlertEmail`, and deploy the stack
   on its own. This is the fastest path if you just need rotation handled and
   have no existing service tree to fit it into.

2. **As a microservice alongside your existing services.** Vendor it into your
   monorepo (or deploy it beside your other stacks) and let your apps read the
   rotated secret from Secrets Manager. It shares no runtime with your other
   services — the only contract is the secret name and the SQS subscription. See
   [Embedding this service in another repository](#embedding-this-service-in-another-repository)
   for the CI/CD wiring.

Either way the operational model is identical; only where the stack lives
differs.

## What it does

Amazon's rotation is an asynchronous, two-phase conversation over a single SQS
queue:

```mermaid
sequenceDiagram
    participant A as Amazon SP-API
    participant Q as ClientSecretRotationQueue<br/>(standard SQS)
    participant L as RotateClientSecretFunction
    participant S as Secrets Manager<br/>sp-api/{stage}/lwa-credentials

    A->>Q: 1. EXPIRY notification
    Q->>L: deliver
    L->>A: rotateApplicationClientSecret
    A->>Q: 2. NEW_SECRET notification
    Q->>L: deliver
    L->>S: stage new value as AWSPENDING
    L->>A: verify (token exchange)
    L->>S: promote AWSPENDING → AWSCURRENT<br/>(old → AWSPREVIOUS)
```

1. **EXPIRY notification** — Amazon warns us ahead of the deadline. The Lambda
   calls `rotateApplicationClientSecret`.
2. **NEW_SECRET notification** — Amazon generates the new secret and delivers it.
   The Lambda **stages** it as `AWSPENDING`, **verifies** it with a token
   exchange, then **promotes** it to `AWSCURRENT` (the old one becomes
   `AWSPREVIOUS`, which Amazon keeps valid for a 7-day grace window).

Because consumers only ever read `AWSCURRENT`, and it is not moved until the new
secret is proven to work, **there is no outage window**.

## Prerequisites

- **AWS CLI** configured with credentials for the target account/region.
- **AWS SAM CLI** (`sam --version`).
- **[uv](https://docs.astral.sh/uv/)** for Python tooling (no plain `pip`).
- A registered **SP-API application** whose `client_id`, current `client_secret`,
  and `refresh_token` you have on hand.
- Access to the **Developer Console** on the Solution Provider Portal — the queue
  registration (step 4) can only be done there. If you don't have it, someone who
  does must perform that one step.
- Python 3.13 (uv will fetch it if missing).

Install dev tooling:

```bash
uv sync
```

## Setup (once per environment)

```bash
# 1. Bootstrap + seed the secret (its value is never in the template).
uv run python scripts/bootstrap_secret.py \
    --stage prod --region us-east-1 \
    --client-id  amzn1.application-oa2-client.xxx \
    --client-secret amzn1.oa2-cs.v1.xxx \
    --refresh-token 'Atzr|...'

# 2. Build & deploy the stack.
sam build
sam deploy --parameter-overrides Stage=prod AlertEmail=you@example.com

# 3. Print the queue ARN — you need it for the console step below.
aws cloudformation describe-stacks \
    --stack-name sp-api-credentials-rotation \
    --query "Stacks[0].Outputs[?OutputKey=='NotificationQueueArn'].OutputValue" \
    --output text
```

### 4. Register the queue in the Developer Console (manual)

**This step is a console click-through, not a script**, and it is what actually
arms rotation. Until it is done the stack is just an idle queue Amazon has never
been told about.

These three clicks are the entire step:

1. Sign in to the **Solution Provider Portal** and open the **Developer Console**.
2. Select **Notification Preferences** and find this application.
3. In the **Application Client Secret Expiry** row, select the queue ARN printed
   by step 3 above.

One row is all Amazon documents, and one queue receives *both* rotation
notification types — the new secret is delivered to the same queue the expiry
warning came from. If the console happens to show a separate row for the new
secret, point it at this same ARN: the Lambda dispatches on `notificationType`
and expects both phases on one queue.

That is Step 2 of Amazon's
[Set up credential rotation notifications](https://developer-docs.amazon.com/sp-api/docs/set-up-credential-rotation-notifications)
tutorial. **You do not need to work through the rest of it** — the link is the
source of truth for what these clicks do, not extra work:

- Its **Step 1** (grant SP-API permission to write to your SQS queue) is already
  done by this stack: the queue policy allows principal `437568002678` to
  `SendMessage`/`GetQueueAttributes`.
- Its **Step 3** (listen for expiring credentials) is what this stack's Lambda
  does.

**Once per environment.** The registration lives inside Amazon's SP-API, not in
your stack, so ordinary `sam deploy`s never affect it. Redo it only for a new
environment, or if the queue is ever *replaced* and its ARN changes.

#### Why this is not automated

The `APPLICATION_OAUTH_CLIENT_SECRET_EXPIRY` and `APPLICATION_OAUTH_CLIENT_NEW_SECRET`
notification types cannot be subscribed with the credentials this service holds.
Both `getSubscription` and `createSubscription` return `403 Unauthorized` for
them — with a grantless token *and* with a selling-partner-authorized
(refresh-token) one. Amazon's
[Notifications API guide](https://developer-docs.amazon.com/sp-api/docs/notifications-api-v1-use-case-guide)
lists those two operations as requiring "the role that is associated with the
notification type", which no token here carries; neither type appears in the
[notification type values](https://developer-docs.amazon.com/sp-api/docs/notification-type-values)
catalog at all; and the tutorial above is the only path Amazon documents — it
lists Developer Console access as a prerequisite and never mentions the
Notifications API.

Note what this does *not* establish: a 403 is also what you get for an ordinary
seller-level type your application lacks the role for, so it is evidence that
*we* cannot subscribe these types, not proof that no caller can. Reaching for
"more powerful credentials" does not obviously help either — roles are granted to
an application in the Developer Console, so any credential able to do this would
itself have to be minted through the console you were trying to avoid.

(Destination *creation* — `createDestination` — is grantless and does work. It is
not useful here: Notification Preferences takes the SQS ARN directly and never
asks for a destination id.)

After the console step it is hands-off: Amazon warns before expiry → SQS →
rotate → stage → verify → promote.

### 5. Point your application at the secret

Your consuming application must read the client secret from
`sp-api/{stage}/lwa-credentials` (key `client_secret`) at runtime — for example
via the AWS SDK `GetSecretValue` — instead of holding a hard-coded copy, and its
role needs `secretsmanager:GetSecretValue` on that secret's ARN. Otherwise, when
this service rotates the secret, your app keeps using the old value and breaks
once Amazon's 7-day grace window ends.

### 6. Verify

- `aws secretsmanager get-secret-value --secret-id sp-api/prod/lwa-credentials`
  returns the current credentials.
- Trigger a rotation (Seller Central → "Rotate secret") and watch the Lambda
  logs in CloudWatch: `EXPIRY → rotate → NEW_SECRET → stage → verify → promote`,
  with your application continuing to work off the new value.

## Deployment config

`samconfig.toml` holds the shared, get-them-wrong-once defaults (capabilities,
S3 resolution, changeset confirmation). The only per-adopter values are
`stack_name`, `region`, and `Stage`. No secrets live in it. `AlertEmail` is a
**required** parameter (there is no default) — pass it on every deploy.

## CI/CD (GitHub Actions)

This repo ships a deploy workflow at `.github/workflows/deploy.yml` that runs
`sam build` + `sam deploy` on a push to `main` (or manual dispatch).

**Deployment is opt-in.** The workflow does nothing until you enable it, so a
freshly-created repo never deploys by accident. Enable it by setting a repository
variable `DEPLOY_ENABLED` to `true`:

- **UI:** Settings → Secrets and variables → Actions → Variables → new variable
  `DEPLOY_ENABLED` = `true`
- **CLI:** `gh variable set DEPLOY_ENABLED --body true`

Enabling is a Settings change, not a file edit, so pulling template updates never
conflicts. Then also set:

- repository **secrets** `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`
- `ALERT_EMAIL` (a workflow `env:` variable — edit it in-file)
- the region, if you don't deploy to `us-east-1`

It does **not** run the one-time bootstrap or the Developer Console registration —
those stay manual (see Setup above). For why the console step has no scripted
equivalent, see [Why this is not automated](#why-this-is-not-automated).

### Embedding this service in another repository

Vendoring this service into an existing monorepo? Copy
`.github/workflows/deploy.yml` into that repo, add a `SERVICE_DIR` env value
pointing at the service's path (and use it as the `working-directory` of the
build and deploy steps), and scope `on.push.paths` to that path.

## Local development

```bash
uv sync                       # install dev tooling
uv run ruff format .          # format
uv run ruff check .           # lint
uvx ty check                  # type-check
sam validate --lint           # validate the template
```

## FAQs

### Why a single queue

Amazon delivers **both** notification types (`EXPIRY` and `NEW_SECRET`) to the
**single queue you register** — the new secret goes to "your preregistered SQS
queue", the same one the expiry warning came from. Using one queue with a Lambda that dispatches
on `notificationType` keeps the whole two-phase rotation state machine in one
place. Splitting into two queues would force two destinations, two
subscriptions, and two Lambdas for one logical workflow — more moving parts, no
benefit.

### Why the DLQ exists (and our reliability backstop)

The queue has a **dead-letter queue**. If the Lambda fails to process a
notification `maxReceiveCount` times — for example, a newly rotated secret fails
verification — the message lands in the DLQ instead of being retried forever or
silently dropped. A CloudWatch alarm on DLQ depth then pages a human.

We deliberately **do not** run a scheduled "safety-net" that polls for a missed
rotation. That would guard against a lost notification — but SP-API → SQS
delivery is reliable AWS-to-AWS delivery, and Amazon **also emails multiple
advance reminders** before the 180-day deadline. So our backstop is layered:

| Failure | Caught by |
|---|---|
| Notification processed but failed (e.g. verify failure) | **DLQ + DLQ alarm** |
| Lambda raised an unexpected error | **Lambda error alarm** |
| Notification never arrived at all (very unlikely) | **Amazon's reminder emails** (human tier) |

**Accepted residual risk:** if a notification were ever lost *and* every Amazon
reminder email ignored, a rotation could be missed. Given the layered backstop,
that is an accepted risk, not an ignored one.

### One app per deployment (and how agencies use it)

An Amazon selling **business registers one SP-API application** = one
`client_id` + one client secret. Many of its selling accounts and marketplaces
can authorize that same app, but the only thing that rotates is **the app's
client secret**. So the natural unit is **one app**, and **one deployment of
this service manages one app**.

**Agencies** fall into two cases, both of which stay "one app per deployment":

- **Agency owns one public/solution-provider app** that all its clients
  authorize → deploy this service **once**; a single rotation propagates to
  every client automatically (they share one secret).
- **Each client has its own app** → deploy **one instance per app** (typically
  one per client/environment), each with its own secret and its own queue.

There is intentionally no multi-app mode — running multiple apps in one account
just means deploying the stack more than once (different `Stage`/`stack_name`).

### The secret

- **Name:** `sp-api/{stage}/lwa-credentials` (e.g. `sp-api/prod/lwa-credentials`)
- **Shape:**

  ```json
  {
    "client_id": "amzn1.application-oa2-client...",
    "client_secret": "amzn1.oa2-cs.v1...",
    "refresh_token": "Atzr|..."
  }
  ```

- Only `client_secret` is rotated; `client_id` and `refresh_token` are carried
  through unchanged (the refresh token is bound to the client id, not the
  secret). Non-secret config (marketplace, seller id, region) is **not** stored
  here — it belongs in the consuming app's env vars.

The secret is **created and owned outside this stack** (see bootstrap above). The
stack only reads and writes it, so a `sam deploy` can never clobber a
freshly-rotated value.
