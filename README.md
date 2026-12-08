# Robby Follow-Up Engine

Looks at open quotes, decides which customers should get a follow-up text
today and why, drafts the message, and only sends it after someone
approves it.

## How to run

**Backend** (needs Python 3.11):

```bash
cd backend
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

**Frontend** (in a second terminal):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The page loads the seed data and drafts
follow-ups as of Aug 15, 2026, 8:00 PM ET. You can pick a different date
and hit Run. From there you can approve, edit, stop or send each draft.

To start over, delete `backend/data/app.db` and `sent.jsonl`. Tests:
`cd backend && pytest`.

## How it works

- Ingest loads `quotes.json` and `events.jsonl` into SQLite. Events are
  keyed by `event_id`, so duplicates are ignored and running it twice
  does nothing. Broken lines are skipped.
- State is rebuilt for a given "now" from the events, sorted by their
  timestamp rather than the order they arrived in. Events after "now"
  are ignored.
- Policy decides who gets a follow-up (below).
- Drafts come from 9 templates (3 reasons × follow-ups 1 to 3) and go
  into an outbox.
- A person approves, edits or stops each draft.
- Send rechecks the quote right before sending, writes the message to
  `sent.jsonl` (a stand-in for SMS) and records it as a new event, so
  the next run knows we reached out.

## The policy and why

Every time the engine runs, each quote ends up in one of three places:

- **Follow up**: a draft text is written for a person to approve.
- **Needs a person**: the customer is waiting on us, so someone at the
  shop should answer them directly.
- **Not eligible**: nothing to do today, with the reason shown.

A quote gets a follow-up only if:

- **It's still open.** We never text accepted or dismissed quotes.
- **The customer isn't waiting on us.** If they replied and we haven't
  answered, the quote goes to "Needs a person" instead. A templated
  nudge is the wrong response to a real question.
- **Nobody has texted that phone in the last 48 hours.** This counts
  messages in either direction. The cooldown is per phone, not per
  quote, because one customer with two quotes is still one person.
- **We've sent fewer than 3 follow-ups.** After three unanswered texts,
  more are likely to hurt the shop's reputation rather than win the job.

There also has to be a reason to reach out today (first match wins):

1. **They viewed it since we last reached out.** That's the strongest
   sign they're still deciding.
2. **They never opened it.** It may have been missed, so the message
   resends the link.
3. **It's over $5,000 and has gone quiet for 3+ days.**

Who goes first:

- Bigger quotes first, then the ones with more views.
- One follow-up per phone per run. If a customer has several quotes,
  only the top one gets a text.

When unsure, don't send:

- An unknown status, or a reply and a message with the same timestamp,
  leads to no text.
- A missed follow-up costs little. A wrong text to someone who just
  accepted, or who's waiting on an answer, costs trust.

## What the cadence looks like

The engine runs on a schedule. These assume it runs once a day, with a
tech named Ridge.

### Customer keeps viewing the quote ($2,400)

- Mon: the quote is sent. Tue: they open it. Follow-up 1: "Hi Sam, it's
  Ridge. Saw you had a look at the quote. Any questions I can answer?"
- Thu: they open it twice more. 48 hours have passed, so follow-up 2:
  "Looks like you're still weighing the quote. Happy to go over options
  or timing."
- Sun: they open it again. Follow-up 3: "One last check-in. If
  anything's holding you back, let me know."

After that the engine stops. If they had stopped opening it earlier, the
texts would have stopped too, because a small quote with no new views
has no reason for a follow-up.

### Customer never opens the quote

- Mon: the quote is sent and not opened. Follow-up 1 goes out on the
  next run: "Hi Sam, it's Ridge. Making sure your quote came through:
  [link]"
- Wed: still not opened. Follow-up 2: "Just bumping the quote in case it
  got buried: [link]"
- Fri: still not opened. Follow-up 3: "Last note from me on this one.
  The quote's here whenever you're ready: [link]"

Then it stops. Every text includes the link, since they may never have
seen the first one.

### High-value quote goes quiet ($9,000)

- Mon: the quote is sent and they open it once. Follow-up 1 (viewed):
  "Saw you had a look at the quote. Any questions I can answer?"
- Thu: nothing since, but it's a big quote with no contact for 3 days.
  Follow-up 2: "Wanted to follow up on the quote. Any questions on the
  work or timing?"
- Sun: still quiet. Follow-up 3: "Last note from me. If now's not the
  time, no problem."

A smaller quote would have stopped after Monday. The bigger the job, the
more it's worth one more check-in.

In all three, if the customer replies at any point, the texts stop and
they go to "Needs a person". If they accept or dismiss, nothing more is
sent.

## No double sends

- Each draft's ID is the quote plus the time of our last contact.
  Re-running the engine produces the same ID, so it can't create the
  same draft twice.
- Sending only works on an approved draft and can only succeed once. A
  double click or a retry does nothing.
- Right before sending, the engine checks again whether the quote was
  accepted, the customer replied, or the cooldown kicked in, and blocks
  the send if so.

## Running this for 50 shops

The core approach stays the same: keep every event, rebuild state from
it, and tie each message to a quote and its last contact so it can't go
out twice. What changes is the setup around it. SQLite moves to
Postgres, with every record tagged by shop so no shop can see or text
another shop's customers. Each shop texts from its own number and sets
its own rules (cooldown, number of follow-ups, what counts as a big
quote), since an emergency plumber and a pool builder won't agree on
what "follow up" means. Quiet hours and opt-outs aren't settings.
They're legal requirements: texts only go out during allowed hours in
the customer's time zone, and a STOP to any shop is saved on that phone
number and blocks texts from every shop under the parent.

Ingestion becomes the part most likely to break, because it's now 50
separate ServiceTitan feeds. Each shop would sync only what's new since
its last sync, and duplicate events are already ignored, so a retry is
safe. Each feed runs on its own so one broken account doesn't stall the
rest, and each shop gets a health check, since a dead feed looks like a
quiet week otherwise. Approval also becomes adjustable per shop:
everyone starts by reviewing everything, then low-risk texts can go out
on their own once the owner trusts it. Replies always stay with a
person.

## What I'd build next with another day

Right now, any customer reply goes to a person. Next I'd let an agent
handle most of those conversations itself.

- **Job context.** Pull each job's summary and invoice from ServiceTitan
  into a JSON file per job, so the agent knows what was quoted and why.
- **A texting agent.** It answers customer replies using that context.
  If a customer asks what's included or why something costs what it
  does, the agent can answer from the job details instead of waiting on
  someone at the shop.
- **Routing to the right person.** When a customer wants to schedule,
  the conversation goes to a dispatcher. Pricing or negotiation goes to
  a sales manager.
- **An escalation policy.** The agent handles the conversation on its
  own by default. It hands off when it doesn't have the context to
  answer, or when the customer is angry or upset.
- **Measuring it.** I'd track:
  - Handle rate: the share of conversations the agent resolves without
    a person.
  - Revenue captured: quotes accepted after one of our messages. I'd
    compare that revenue against the same period last year, before the
    app, to show how much more the shop converted because of it.
