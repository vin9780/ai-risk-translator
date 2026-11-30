# Trade Booking and Amendment Standard

Synthetic standard written for the AI Risk Translator demo. Not the standard of any real firm.

## BKG-1 Booking deadline
Every trade must be booked in the front-office system within 15 minutes of execution, so that risk and limits on the dashboard are always current. Trades booked later are flagged as late bookings.

## BKG-2 Late bookings
A late booking must include a reason. Three or more late bookings by the same trader in one week are reported to the desk head. Late bookings matter because a book can look within its limit while unbooked trades have already taken it over.

## BKG-3 Amendments
Changes to a booked trade (notional, DV01-relevant terms, counterparty or book) are made as amendments, never by deleting and re-booking. Each amendment needs a reason code. Amendments after end of day need Middle Office approval because they change numbers that have already been reported.

## BKG-4 Booking events and duplicates
Each booking or amendment is published as an event with a unique event ID. Downstream systems must treat an event they have already processed as a duplicate and ignore it, so that a trade is never counted twice in risk or PnL.

## BKG-5 Rejected bookings
An event that cannot be processed, for example because the book does not exist or required fields are missing, is moved to an exceptions queue. Operations must review the exceptions queue at least twice a day and fix or re-send each event.
