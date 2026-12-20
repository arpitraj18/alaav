# 8. What the site borrows from similar services, and how it adapts to screens

## Context

Alaav is not the first service of its kind, and the people who run the others
have learned things worth copying. The site also has three very different
users: someone on a pavement with a phone, a volunteer on a scooter with a
phone, and a coordinator at a desk with a laptop.

## Borrowed

**From StreetLink (UK) and the council pages that send people to it.**

- The emergency number comes before the form. Council pages tell people to
  call 999 first if someone needs urgent medical attention
  ([Woking](https://www.woking.gov.uk/node/47/refer-someone-who-sleeping-rough),
  [Bristol](https://www.bristol.gov.uk/residents/housing/help-with-housing/homeless-or-at-risk-of-being-homeless/tell-us-about-someone-sleeping-rough)).
  Ours says "call 112" at the top of the report form, and again, louder, if
  the reporter ticks "not responding".
- A precise location is asked for before anything else about the situation.
- The person is told what happens next before they send, not after.
- The reporter can find out what happened. StreetLink sends an update on
  request, which councils describe as arriving
  [within ten working days](https://www.oldham.gov.uk/info/200257/homelessness/798/report_someone_sleeping_rough).
  Alaav's link shows it as it happens.
- It says plainly that it is not an emergency service.

**From Be My Eyes.**

- The first screen offers one clear way in for each kind of person
  ([their page](https://community.bemyeyes.com/english) has "For blind and
  low-vision users" beside "For sighted volunteers"). Ours has three: you saw
  someone, you go out at night, you run the group.
- Promises are stated in plain words: no account, no photos, who can see what.

## Deliberately not borrowed

StreetLink asks for a description of the person: gender, approximate age,
clothing ([Croydon's guide](https://www.croydon.gov.uk/housing/housing-support/homelessness/support-rough-sleepers/streetlink)).
That helps an outreach team find the right person, and they visit days later.

Alaav asks for a landmark and nothing about the person. A volunteer arrives
within minutes, at night, at a pinned spot, so the description matters less,
and we would rather not hold descriptions of vulnerable people
([decision 7](0007-what-each-person-can-see.md)). This is a judgement, not a
measurement. If volunteers report trouble finding people, it should be revisited.

## How it adapts to the screen

Phone first: one column, main controls at least 52 px tall, the main button
within reach of the thumb.

From 60rem wide (a laptop), anything with a map puts the map beside its
controls instead of above them: reporting, starting a shift, answering an
offer, working a case, and the contention test's result. The coordinator
board is the reverse: built for a laptop, and on a narrow screen it stacks as
map, selected case, then lists, with the legend moved out from over the map.

Breakpoints are 40rem (tablet: more navigation, two-column steps) and 60rem
(laptop: side-by-side). They are in `rem`, so they follow the reader's text size.

## The look

- **Night blue-grey, not white.** It is used outdoors after dark.
- **Cold to warm is the only colour story.** Blue means nobody has reached
  them yet. Amber means help is coming or has come, and is the colour of the
  one button that matters on each screen. Red-orange is kept for "urgent" and
  for problems.
- **The name is set in Devanagari, in Yatra One**, a display typeface inspired
  by hand-painted railway signs. Everything else is Mukta, which covers Hindi and
  English in one family.
- **Rows and hairlines instead of boxes.** Fewer borders to read around on a
  small, dim screen.
- **Two things move by themselves:** a waiting case pulses, and the example
  on the home page steps through its stages. Both stop for people who ask
  their device for less motion.
