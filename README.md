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
with its balance and a six-week income/expense chart. Each chart shows posted
transactions by Monday-starting week, with net cash flow calculated as income
minus expenses. Use **Open Register** to go directly to a register or select
**Dashboard** from the Cash menu to return to the dashboard at any time.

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

Statement reconciliation is app-only: it tracks selected posted transactions
against a statement ending balance but does not create Odoo-native bank statement
or reconciliation records. Configure the register's opening balance before
posting transactions or creating its first statement reconciliation. The
register balance includes transactions entered through this app; it does not
automatically include unrelated journal entries created elsewhere in Odoo.
