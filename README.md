# cash_app

Custom Odoo 19 app for managing personal finances.

## Cash module

The installable addon is in [`cash_app/`](./cash_app). Add the repository root to
Odoo's `addons_path`, update the Apps list, and install **Cash**. It depends
on Odoo's `account` module and uses its existing bank/cash journals, liquidity
accounts, company currencies, and chart of accounts.
The app label is **Cash**, and its launcher/menu icon is
[`icon.png`](./cash_app/static/description/icon.png).

The Cash dashboard is the module's opening screen. Use **Create Register
From Journal** to choose an existing bank or cash journal. Register transactions
are posted as balanced journal entries; the register's Debit and Credit amounts
are movements in the bank account. Statement reconciliation is app-only: it
tracks selected posted transactions against a statement ending balance but does
not create Odoo-native bank statement or reconciliation records. Configure the
register's opening balance before posting transactions or creating its first
statement reconciliation. The register balance includes transactions entered
through this app; it does not automatically include unrelated journal entries
created elsewhere in Odoo.
