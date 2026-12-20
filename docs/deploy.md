# Deploying to AWS

About 30 minutes the first time, backend and site together. Commands are written for Windows PowerShell.
On macOS or Linux the `sam` commands are identical; use `curl` for the checks.

## You need

- An AWS account, and the AWS CLI signed in (`aws sts get-caller-identity` should print your account).
- The AWS SAM CLI (`sam --version`).
- Either Python 3.12 on your PATH, or Docker Desktop running.

Pick a region and use it throughout. Mumbai is `ap-south-1`.

## 1. Make three secrets

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"   # SessionSecret
```

Choose a volunteer join code (6+ characters) and a coordinator code
(8+ characters) yourself. Keep all three out of git and out of chat.

## 2. Build

From the repository root:

```powershell
sam build -t infra/template.yaml
```

If SAM complains that it cannot find Python 3.12, build inside a container instead:

```powershell
sam build -t infra/template.yaml --use-container
```

## 3. Deploy

```powershell
sam deploy --guided --stack-name alaav --region ap-south-1 --capabilities CAPABILITY_IAM
```

Answers to the prompts:

| Prompt | Answer |
|---|---|
| Parameter SessionSecret | the long random string from step 1 |
| Parameter VolunteerJoinCode | your join code |
| Parameter CoordinatorCode | your coordinator code |
| Parameter AllowedOrigin | `*` for now; your site's URL once the frontend is hosted |
| Parameter RoundTimeoutSeconds | leave empty |
| Parameter SilenceLimitSeconds | leave empty |
| Confirm changes before deploy | `y` |
| Allow SAM CLI IAM role creation | `y` |
| ApiFunction has no authentication. Is this okay? | `y` (the app checks sessions itself) |
| Save arguments to configuration file | `y` |

When it finishes, copy the `ApiUrl` output. Later deploys are just
`sam build -t infra/template.yaml` and `sam deploy`.

`samconfig.toml` now holds your deploy settings and may hold your codes. It
is in `.gitignore`; keep it there.

## 4. Check it

```powershell
$api = "https://xxxxxxxx.execute-api.ap-south-1.amazonaws.com"   # your ApiUrl

Invoke-RestMethod "$api/health"

Invoke-RestMethod -Method Post -Uri "$api/reports" -ContentType "application/json" `
  -Body '{"client_key":"first-test-0001","lat":25.61,"lon":85.14}'
```

The second command should return a `tracking_token`. In the AWS console, open
Step Functions: there is now one running execution, named after the case.
With no volunteers on duty it will keep looking and give up after 12 hours.
To close it now, sign in as coordinator and cancel the case (see docs/api.md).

## 5. Run the contention test on real DynamoDB

```powershell
Invoke-RestMethod -Method Post -Uri "$api/sandbox/storm" | ConvertTo-Json -Depth 5
```

This is the first time the code meets real concurrent transactions; the test
suite uses an in-memory stand-in. Expect `"passed": true`. Save the JSON it
returns: it is the measured result for the README and the demo.

If it reports `asked_to_retry` above zero, that is callers being told to try
again after losing the write race several times. It is correct behaviour, not
a failure. If `passed` is false, please open an issue with the full output.

## 6. Put the site online

Build the frontend against your API:

```powershell
cd frontend
npm ci
"VITE_API_URL=$api" | Out-File -Encoding ascii .env.production
npm run build
```

This writes the site to `frontend/dist`. It is plain static files, so any
static host works. With AWS Amplify Hosting, from the `frontend` folder:

```powershell
# Zip with index.html at the top. "tar ... -C dist ." prefixes every path
# with "./" and Amplify then serves a 404. Compress-Archive has its own path
# problems on older PowerShell, so use tar.
tar -a -cf site.zip -C dist index.html assets

$app = aws amplify create-app --name alaav --region ap-south-1 --query app.appId --output text
aws amplify create-branch --app-id $app --branch-name main --region ap-south-1
$dep = aws amplify create-deployment --app-id $app --branch-name main --region ap-south-1 | ConvertFrom-Json
curl.exe -T site.zip "$($dep.zipUploadUrl)"
aws amplify start-deployment --app-id $app --branch-name main --job-id $dep.jobId --region ap-south-1

# After a minute:
"https://main." + (aws amplify get-app --app-id $app --region ap-south-1 --query app.defaultDomain --output text)
```

To publish a new build later, rebuild the zip and repeat the last three
commands (`create-deployment`, `curl.exe`, `start-deployment`) with the same
`$app`. The console's "Deploy without Git" option does the same thing, if
your console shows it.

The site uses `#/` addresses, so no rewrite rules are needed.

Then check on a phone: open the site, report a spot, and follow the link it
gives you. HTTPS is what lets "Use my location" work.

Optionally, restrict the API to your site:

```powershell
sam deploy --parameter-overrides AllowedOrigin=https://main.xxxx.amplifyapp.com
```

## Settings for a demo

Real timers are too slow to film. Redeploy with shorter ones:

```powershell
sam deploy --parameter-overrides RoundTimeoutSeconds=20 SilenceLimitSeconds=45
```

Parameters you do not mention keep their current values. Say on screen that
the timers were shortened, and set both back to empty afterwards.

## Things that can trip you up

- **Lambda concurrency on a new account.** New accounts can start with a low
  limit on concurrent executions (Service Quotas, Lambda, "Concurrent
  executions"). The contention test runs inside one invocation, so it is not
  affected, but many phones polling at once would be. Request an increase if
  yours is low.
- **CORS errors in the browser.** `AllowedOrigin` must match the site's
  origin exactly, with `https://` and no trailing slash.
- **Weather.** The API function calls Open-Meteo over the internet. If that
  fails, reports still work and priority simply leaves out the cold.

## Cost

Everything is pay-per-use: DynamoDB on-demand, Lambda, HTTP API and Step
Functions standard workflows. At the volume of a hackathon demo this should
stay within the free tier or a few rupees of credits, but check the Billing
page; do not take this file's word for it.

## Removing everything

```powershell
sam delete --stack-name alaav --region ap-south-1
```
