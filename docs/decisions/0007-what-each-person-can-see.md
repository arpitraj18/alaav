# 7. What each person can see, and what is kept

## Context

A report is about a person who has not asked to be in any system and who is
easy to harm: by eviction, harassment, or simply by having their sleeping
place published. The design has to help them without creating a map of where
vulnerable people are.

## Decisions

- **There is no public map.** Case locations are returned only to signed-in
  volunteers and coordinators.
- **A reporter can follow only their own report**, through an unguessable
  link. That view contains status and times, the volunteer's first name, and
  a distance rounded to 100 m. It contains no coordinates and no case id.
- **No photos.** A location and a short note are enough to find someone, and
  a photo of a sleeping person is something we do not want to hold.
- **No identity is collected about the person in need.** Not a name, not a
  description beyond what the reporter chooses to type in the note.
- **Reporters are anonymous.** No account, no phone number.
- **Records expire.** Closed cases, their history and the reporter's link are
  deleted after 45 days. Aggregate counts could be kept longer; individual
  locations are not.

## What Alaav is not

It is not an emergency service. If someone is unresponsive, the reporter is
told to call 112 first. Marking a report "unresponsive" raises its priority
and widens who is asked; it does not send an ambulance.

## Open questions

- Coordinators can see a volunteer's last position while on duty. Volunteers
  should be told this when they join.
- The note field is free text. A reporter could type something identifying.
  A real deployment needs a line of guidance next to the field and a way for
  coordinators to redact.
- Who may hold the join code is a human decision the software cannot make.
