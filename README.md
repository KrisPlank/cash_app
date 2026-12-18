# cash_app

Custom Odoo 19 app for managing personal finances.

## Cash module

This repository root is the installable addon directory. Add its parent
directory to Odoo's `addons_path`, update the Apps list, and install **Cash**.
It depends on Odoo's `account` module and uses its existing bank/cash journals,
liquidity accounts, company currencies, and chart of accounts.
The app label is **Cash**, and its launcher/menu icon is
[`icon.png`](./static/description/icon.png).

The Cash dashboard is the module's opening screen. Use **Create Register
From Journal** to choose an existing bank or cash journal. Register transactions
are managed from the register's transaction table. **New Transaction** opens a
form dialog; posting returns to the register. Transactions are posted as
balanced journal entries; Deposit and Withdrawal amounts are movements in the
bank account. The Description field suggests descriptions from recent posted
transactions across the same company. Draft descriptions are not added to
suggestions. A posted transaction can be reset to draft or deleted; either
action removes its generated journal entry and any Odoo
reconciliation links on that entry. This may reopen linked invoices or payments,
and Odoo accounting lock dates can prevent the operation. Transactions included
in a reconciled Cash statement cannot be reset or deleted.
Use **Search all transaction fields** for a text search across the register's
dates, descriptions, accounts, amounts, reconciliation status, and posting
status. The **Filter by field** controls can narrow by an exact date or account,
text in descriptions and amounts, and reconciliation or posting status. These
filters are temporary and do not change or save register data.

Statement reconciliation is app-only: it tracks selected posted transactions
against a statement ending balance but does not create Odoo-native bank statement
or reconciliation records. Configure the register's opening balance before
posting transactions or creating its first statement reconciliation. The
register balance includes transactions entered through this app; it does not
automatically include unrelated journal entries created elsewhere in Odoo.
