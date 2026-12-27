# Discovery note: Dellivery NDR rescue pilot

**Author:** Tushar Agarwal, forward deployed engineer.
**Client:** Ritu Malhotra, Head of Last-Mile Operations, Dellivery.
**Sources:** the client brief and the kick-off call with Ritu, Karan (TMS) and Fatima (NDR desk).

## Who the users are

Three, and they want different things.

**The NDR desk.** Forty people in Gurugram calling customers from a spreadsheet. Fatima's team is measured on how many shipments they save and they get shouted at while doing it. What they need is a queue that tells them who to call first, and a way to jump into a conversation that is already going badly.

**Ritu, the ops head.** She does not want a demo, she wants a number: how many we rescued and what each rescue cost. Brands are leaving over RTO and she has to explain the spend to finance.

**Karan, the TMS engineer.** He owns the system everything writes back to. His fear is a vendor that hammers his API or books the same shipment twice, because the courier gets penalised for that.

The customer is not our user. The customer is the person we are trying not to annoy.

## Today's process

The courier attempts delivery. If it fails, the TMS creates an NDR and the shipment starts a clock towards return-to-origin. The desk pulls the NDR list into a spreadsheet, calls from it, and reaches about 35% of customers, usually after the courier has already marked the parcel for return. Every RTO costs the brand INR 150 to 200 in two-way freight.

The window that matters is the first 30 minutes after the failed attempt. After that the parcel is on a van heading back.

## What the pilot has to move

- RTO rate on pilot brands: 31% down to below 24%.
- Re-attempt success above 70%.
- Median time to resolve under 2 hours.
- Cost per rescued shipment under INR 10, or a story for finance.

## What the data says

I read the 2,000 events before designing anything.

38% are customer not reachable, 23% address issue, 14% future delivery requested, 13% customer refused, 12% COD not ready. All COD, ten brands, eight cities.

That changes the build. Reachability is the biggest bucket, but it is the one chat cannot fix on its own: a customer who is not answering the phone is not necessarily going to answer a message. Address and COD-not-ready are 35% of the book, and they are exactly what chat fixes well. So the first win is address correction and prepaid switching, not chasing the unreachable.

The 300 gold conversations break down as English 94, Hinglish 88, Hindi 69, Tamil 49. Hinglish in Roman script is the second largest language in the set, and it is the one a template system gets wrong.

## In scope

- Poll the NDR feed, paginated, inside 30 requests a minute, tolerating 500s.
- Start the right conversation per reason code, in the customer's language.
- Collect a structured outcome and confirm it back to the customer.
- Write the outcome to the TMS with an idempotency key, and keep a per-shipment timeline.
- The ops console: queue, conversation view, human takeover, metrics.
- Safety: masked PII, no promises, STOP opt-out.

## Out of scope for the five days

- Voice calls, except as a bonus.
- Per-brand configuration beyond tone and language.
- Any change to the courier app.
- Analytics beyond the pilot metrics.

## Risks

**Double reschedule.** Karan's story about a courier getting the same shipment twice is the one failure that gets us thrown out. Every write carries an Idempotency-Key and a retry reuses it.

**Pincode rejection.** The TMS rejects pincodes it does not serve, and the pincode is wrong very often. Serviceability is checked before an address is written, not after.

**A promise nobody can keep.** No refunds, no discounts, no free delivery, in any language. The agent has no vocabulary for it, and the prompt is not the only guard.

**PII in third-party logs.** Names, phones and addresses are masked before anything leaves our process.

**Angry customers.** Close politely, mark it, move on. Do not argue about whether they ordered it.

**The TMS losing the response to a write that succeeded.** Their tests simulate this. The write path records intent before it sends and reconciles after, so a lost response does not become a second re-attempt.

## Open questions for the desk

- Which reason codes should never be messaged, only routed to a human?
- If a customer asks for a slot outside the three-day window, is that a rejection or a callback?
- For "I never ordered this", does the desk want the brand told?
