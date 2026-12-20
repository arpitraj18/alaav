# The three-minute demo video

Judges score only what the video shows, and the rules say it must show AWS.
This is a shot list that fits in 2:55. Record the pieces separately and cut
them together; do not try to do it in one take.

## Before you record

1. **Deploy with demo timers** so things happen on camera (see docs/deploy.md):

   ```powershell
   sam deploy --parameter-overrides RoundTimeoutSeconds=20 SilenceLimitSeconds=45
   ```

2. **Open four things:**

   | Where | What |
   |---|---|
   | Laptop, wide browser window | `https://YOUR-SITE/#/board`, signed in |
   | Phone (or a narrow window) | `https://YOUR-SITE/#/report` |
   | Second phone, or a private window | `https://YOUR-SITE/#/volunteer`, joined and on duty near the spot you will report |
   | Terminal | the simulated volunteers, ready to start |

   A private window matters if you use one computer: the volunteer session is
   kept per browser.

3. **Start the simulated volunteers** around your map centre:

   ```powershell
   python scripts/demo_crew.py --api $api --join-code YOUR-CODE --lat YOUR-LAT --lon YOUR-LON --count 5 --spread-m 500 --speed-mps 15 --vanish-one
   ```

   Use the place you will report from: a report only reaches volunteers
   within 4 km. `--spread-m 500 --speed-mps 15` keeps them close and quick, so
   say on camera that they were sped up. They travel in a straight line,
   since they are simulated; a real volunteer's phone sends where they are.

   `--vanish-one` puts the first simulated volunteer (Asha) exactly at
   `--lat`/`--lon`, has her answer offers within two seconds, and makes her go
   silent after accepting. Report a case at that spot and she takes it, then
   about 45 seconds later Alaav reopens it and another volunteer takes over.
   That is how you show a case being taken back and re-dispatched. Pick a
   spot at least 300 m from any case already open, or the report is merged
   into that case.

4. **Have two AWS console tabs ready:** Step Functions (the `CaseWorkflow`
   state machine, Executions tab) and DynamoDB (the table, Explore items).

## Say these two things out loud

- "The other volunteers on screen are simulated by a script; their names end
  in 'sim'. Every request they make goes through the real backend."
- "Timers are shortened for this video: 20-second offer rounds instead of 60,
  and 45 seconds of silence instead of 10 minutes."

Both are true, and saying them is what makes everything else you show credible.

## Shot list

| Time | On screen | You say (in your own words) |
|---|---|---|
| 0:00 to 0:15 | Home screen on the phone. | Every winter, people sleeping outdoors in north Indian cities die of the cold. If you walk past someone tonight, who do you tell? In most cities, nobody. |
| 0:15 to 0:35 | Phone: tap the map, tick "An elderly person", type a landmark, Send report. The tracking page says "Looking for a volunteer nearby." | Alaav takes a report in fifteen seconds. No account. Then it has to get that report to exactly one volunteer who will go. |
| 0:35 to 1:00 | Split: the board (a cold blue ring appears and pulses) and the volunteer phone (the offer with its countdown). Tap "I'll go". The ring turns amber; the reporter's page says "Meera is on the way." | It asks the three nearest volunteers first. The first to accept gets it; everyone else's offer disappears. The person who reported can see help coming, but never a location. |
| 1:00 to 1:30 | Board: send a second report near Asha (sim). She accepts, then her pings stop. After 45 seconds the case's history shows "Lost contact with Asha (sim). Case reopened", then another volunteer accepting. Click the case to show its history. | Phones die. If a volunteer goes silent, the case is taken back and offered again. Nobody has to notice; the system does. |
| 1:30 to 1:50 | Volunteer phone: "I've arrived", "Gave a blanket", "Close case". Reporter page turns amber: "They were given a blanket." | And the loop closes. The person who reported finds out what happened. |
| 1:50 to 2:25 | AWS console. Step Functions: open one execution, show the Tick and Sleep loop. DynamoDB: show the case item and its history items. Then the architecture diagram from docs/architecture.md. | Everything runs on AWS. DynamoDB holds the state, and its conditional transactions are what guarantee one volunteer per case. Each case gets one Step Functions execution as a timer that survives restarts. Three Lambda functions, all defined in one SAM template. |
| 2:25 to 2:50 | `#/proof` on the live site. Press "Run the test". Read the result off the screen: dozens of reports of one spot make 1 case; of 40 volunteers accepting at once, 1 gets it. | Dispatch systems break when two things happen at once. So this button makes that happen on purpose, on the live database: 40 volunteers accept the same case in the same instant. Exactly one gets it. You can press it yourself. |
| 2:50 to 2:55 | Home screen, with the repo link. | Alaav. Report in fifteen seconds, one volunteer, nobody lost. |

## If something does not work on camera

- **No offer appears on the volunteer phone.** The volunteer must be on duty
  within 1 km of the report and the page must be open. Tap the map on the
  volunteer page to move yourself next to the report.
- **A simulated volunteer takes your case before you tap.** Start the crew
  with `--ignore-rate 0.9` for that take, or report right next to yourself:
  the nearest three are asked first, and the sims wait 4 to 14 seconds.
- **The silence takeover takes too long.** Check the deploy used
  `SilenceLimitSeconds=45`, and remember the clock starts at the volunteer's
  last ping.

## Afterwards

Set the timers back:

```powershell
sam deploy --parameter-overrides RoundTimeoutSeconds="" SilenceLimitSeconds=""
```

Upload to YouTube as public or unlisted, keep it under three minutes, and open
the link in a signed-out browser before you submit.
