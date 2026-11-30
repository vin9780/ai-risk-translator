# Market Risk Limits Policy

Synthetic policy written for the AI Risk Translator demo. Not the policy of any real firm.

## LIM-1 Purpose and scope
This policy sets the interest-rate risk limits for every trading book in the Toronto, New York and London jobs. It applies to all traders, desk heads and the Market Risk team. Each book has exactly one DV01 limit, and the limit applies to the book as a whole, not to individual trades or products.

## LIM-2.1 How risk is measured
Interest-rate risk is measured as DV01: the change in a book's value for a one basis point move in interest rates. Utilisation is the absolute value of the book's total DV01, so a book at -8,500 and a book at 8,500 use the same amount of limit. DV01 is measured continuously during the day as trades are booked, and formally at end of day.

## LIM-2.2 DV01 limits by book type
Limits are set by book type and are the same in every region:
- RATES books: DV01 limit of 10,000
- CREDIT books: DV01 limit of 5,000
- FX books: DV01 limit of 8,000
- MMKT (money market) books: DV01 limit of 3,000

## LIM-2.3 Warning levels
Before a book reaches its limit, it passes a warning level. The desk head must be told on the same day a book passes its warning level, so action can be taken before a breach:
- RATES books: warning level 9,000
- CREDIT books: warning level 4,500
- FX books: warning level 7,200
- MMKT books: warning level 2,700

## LIM-3.1 What counts as a breach
A book is in breach when the absolute value of its total DV01 is greater than its limit. Being exactly at the limit is not a breach. A breach must be handled under the Limit Breach Escalation Procedure (ESC-2.1 to ESC-2.4).

## LIM-3.2 Temporary limit increases
A desk head may request a temporary limit increase for one book when there is a clear business reason, such as a large client trade that will be hedged soon. The request must state the new limit, the reason and the end date. Temporary increases need approval from the Head of Market Risk before the extra risk is taken, and last at most 5 business days. A temporary increase cannot be used to clear a breach after the fact.

## LIM-4 Limit reviews
All limits are reviewed once a year by Market Risk. A book is also reviewed early if it breaches its limit three times within 20 business days (see ESC-2.4).
