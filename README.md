# goods-in-desk

A small tool for the quiet part of operations: a delivery arrives, someone checks it against the purchase order, the stock number has to stay right, and once a month somebody has to decide what to order. It does four jobs:

1. **Checks each delivery** against its purchase order.
2. **Keeps the stock number** and compares it with a physical count.
3. **Reviews the stock** each month: what to order, what will run out, what has not moved.
4. **Lists who to chase today**, with how long each problem has been open.

Everything in `data/` is made up: seven items for a small production workshop, six purchase orders, four deliveries and a few weeks of usage. I put the mistakes in on purpose so I would know what the tool should find.

    python -m goodsin.report data 2026-12-14 2026-11-16
    python -m pytest

The first command prints the month report for the period from 16 November to 14 December. The second runs 40 tests.

## How it decides

**Delivery check** (`goodsin/receiving.py`). Each line is compared with the order. Short, damaged, not delivered and late are deviations: the good pieces still go into stock and the supplier gets a message. A wrong item or more than ordered goes on hold and stays out of stock until someone has spoken to the supplier. Some items have a tolerance in percent, because a pack of screws that arrives 3 percent over is not worth a phone call, while a footshell that arrives 3 over is a question.

**Damaged pieces** do not count as received. That means the order still shows them as open, so a replacement is owed and the order shows up as late. I think that is right, but it is a choice, and a company with a different rule for credit notes would want it differently.

**Stock and counts** (`goodsin/stock.py`). Stock is the opening number, plus accepted deliveries, minus what was issued. A count within 2 percent of the system is fine. Anything bigger is listed to be checked. Count accuracy is the share of counted items that are fine.

**Monthly review.** If stock plus what is already on order is at or under the minimum, it proposes an order up to the maximum. It compares days of cover with the supplier lead time, and says so differently when the cover only holds because of an open order. Items that have not moved in 60 days are listed as not moving.

**Chasing** (`goodsin/followup.py`). A deviation is a first message, then after 3 working days a reminder, then after 7 working days it goes to the purchasing lead. Late deliveries are noted but not chased, because there is nothing left to fix.

## What worked and what didn't

The planted problems all show up in the sample run, and each one has a test: the damaged footshells, the wrong adapter, the 4 extra boxes of gloves, the short delivery of resin, the order that never arrived, and one item with negative stock.

My first run got negative stock wrong in a way I would not have caught by reading the code. The bushing was at minus 3 pieces, so the review proposed to order 23 (up to the maximum of 20 from minus 3) and said it would run out in "minus 7.9 working days". A negative number means a booking is missing, not that you need more. Now negative stock is flagged on its own, it does not change the order, and it does not get a cover calculation.

Two of my own sums were wrong when I first wrote the late-delivery tests, because I forgot that the day an order is promised does not count as a day late.

## What this is not

- It does not talk to any warehouse or ERP system. It reads JSON files.
- Prices, batch numbers and expiry dates are not handled. For anything like resin, they would matter.
- The thresholds (2 percent for counts, 3 and 7 working days for chasing, 60 days for not moving) are my guesses. They sit in constants at the top of the files so they are easy to change.
