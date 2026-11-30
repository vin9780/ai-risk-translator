# Risk Glossary

Synthetic glossary written for the AI Risk Translator demo.

## GLO-1 DV01
The change in a position's or book's value for a one basis point (0.01 percentage point) move in interest rates. Negative DV01 means the position loses value when rates rise.

## GLO-2 Basis point
One hundredth of a percentage point. A move in rates from 4.00 to 4.01 is one basis point.

## GLO-3 Book
A group of trades managed together by one desk, with its own DV01 limit, for example TOR_RATES or LDN_CREDIT.

## GLO-4 Job
A regional trading desk that owns several books, for example the Toronto, New York or London job.

## GLO-5 Headroom
How much more DV01 a book can take before reaching its limit: the limit minus the absolute value of the book's DV01, when the book is within its limit.

## GLO-6 Over by
How far a book in breach is above its limit: the absolute value of the book's DV01 minus the limit.

## GLO-7 Notional
The face amount a trade is based on. It is used to calculate payments but is not the amount at risk; DV01 is a better measure of interest-rate risk.

## GLO-8 Product
The type of instrument, such as IR Swap, Bond, CDS, FX Forward, FX Swap or Money Market. Risk can be viewed by product, but limits are set per book.
