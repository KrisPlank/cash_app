# cash_app

Custom Odoo 19 app for managing personal finances.

## Cash module

This repository root is the installable addon directory. Add its parent
directory to Odoo's `addons_path`, update the Apps list, and install **Cash**.
It depends on Odoo's `account` module and uses its existing bank/cash journals,
liquidity accounts, company currencies, and chart of accounts.
The app label is **Cash**, and its launcher/menu icon is
[`icon.png`](./static/description/icon.png).

The Cash dashboard is the module's opening screen. It has a **Create Register**
card for choosing an existing bank or cash journal, plus one card per register
with its balance and a six-week income/expense chart. Register cards occupy a
single horizontally scrollable row above the Scheduled Transactions and Create
Register cards. Each chart shows posted
transactions by Monday-starting week, with net cash flow calculated as income
minus expenses. Both dashboard charts have an outlined plot area, a zero label,
and symmetric top and bottom axis labels. Register charts scale in 500-unit
steps; the Scheduled Transactions chart scales in 50-unit steps.
Use **Open Register** to go directly to a register or select
**Dashboard** from the Cash menu to return to the dashboard at any time.
Each register card's **Pending Validation** link counts all of that register's
draft transactions and opens them with removable register and Draft filters.
Its net amount is deposits minus withdrawals, in the register's currency.

The register's **Transactions** table remains visible. **Search Transactions**
opens that register's transactions in a separate list with Odoo's standard
search bar, filters, and Group By controls. Remove the register filter in the
search bar to see transactions from all registers; the **Transactions** menu
also opens transactions across all registers. **New Transaction** opens a form
dialog; posting returns to the register. Transactions are posted as
balanced journal entries; Deposit and Withdrawal amounts are movements in the
bank account. The Description field suggests descriptions from recent posted
transactions across the same company. Draft descriptions are not added to
suggestions. A posted transaction can be reset to draft or deleted; either
action removes its generated journal entry and any Odoo
reconciliation links on that entry. This may reopen linked invoices or payments,
and Odoo accounting lock dates can prevent the operation. Transactions included
in a reconciled Cash statement cannot be reset or deleted.

Use **Scheduled Transactions** from the Cash menu or a register to create
scheduled draft transactions. When creating one from the menu, select an
existing register from an allowed company. Choose a start date and a frequency
of once, daily, weekly, monthly, quarterly, or yearly. Once generates a single
regular transaction on the start date, with optional additional dates. The next
recurring and transaction dates initially follow the start date. For recurring
schedules, leave the end date empty to run forever, or enter an inclusive end
date. Monthly, quarterly, and yearly
schedules use the last day of shorter months and return to the original day
when possible. Add one or more **Additional Dates** within the schedule's
start and end dates to generate drafts in addition to the recurring dates.
A date matching a recurring occurrence generates only one draft. Processed
additional dates are retained and cannot be changed or deleted.
Switch between list, kanban, and calendar views in Scheduled Transactions.
The search bar initially filters to active (running) schedules. Remove the
**Active** filter to include paused, completed, and attention-needed schedules;
the register filter can also be removed when opening from a register. List and
kanban views offer Group By controls.
The calendar projects upcoming recurring and additional dates from today
through two years ahead; each entry opens its schedule. Paused and
attention-needed schedules are labeled and shown as projections, not promises
that a transaction will be generated. Completed schedules can gain future
occurrences when their end date is extended or additional dates are added.
Calendar entries cannot be dragged and viewing them does not create transactions.

The dashboard's **Scheduled Transactions** card shows counts and separate
deposit and withdrawal totals for the current calendar week (Monday-Sunday),
month, and year. **Pending Validation** counts accessible draft transactions
created by schedules; select it to open the Transactions list with removable
Draft and Scheduled filters. Scheduled transactions are marked in that list.
Its pending net is deposits minus withdrawals, converted to the current
company's currency at today's rates.
These rows include ungenerated occurrences of running
schedules, including overdue occurrences within each period. **Today** also
includes drafts generated today, and **Completed this Month** counts drafts
generated during the current month. Generation dates use the viewer's time
zone. Totals are converted to the current company's currency using today's
exchange rates for the transaction's company. Generated transactions continue
to count after their schedule is deleted, provided they are not themselves
deleted. Transactions whose schedules were deleted before this feature was
installed cannot be identified as scheduled transactions.
The card's six-month graph projects ungenerated deposits, withdrawals, and net
amounts from running schedules for the current month and next five months.
The current month includes overdue, ungenerated occurrences. The same
currency conversion applies.

Odoo checks schedules hourly using the creating user's time zone as it was
when the schedule was created (UTC if none is set). Missed dates are caught up
in batches of up to 30 occurrences per schedule per run. Generated transactions
remain drafts until posted. Pause a schedule to stop generating drafts; resume
it to catch up. The start date and frequency cannot be changed after the first
transaction is generated. A schedule that fails is marked **Needs Attention**:
review its error, correct the cause, and resume it. Deleting a schedule does
not delete previously generated transactions.

Statement reconciliation is app-only: it tracks selected posted transactions
against a statement ending balance but does not create Odoo-native bank statement
or reconciliation records. Configure the register's opening balance before
posting transactions or creating its first statement reconciliation. The
register balance includes transactions entered through this app; it does not
automatically include unrelated journal entries created elsewhere in Odoo.
