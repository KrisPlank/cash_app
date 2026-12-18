from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class CashAppDashboard(models.Model):
    _name = "cash.app.dashboard"
    _description = "Cash App Dashboard"

    name = fields.Char(required=True, default="Cash")

    def action_open_journals(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Create Register From Journal"),
            "res_model": "account.journal",
            "view_mode": "list",
            "view_id": self.env.ref(
                "cash_app.view_cash_register_journal_list"
            ).id,
            "domain": [("type", "in", ["bank", "cash"])],
            "target": "current",
        }

    def action_open_registers(self):
        return self.env.ref("cash_app.action_cash_registers").read()[0]


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def action_open_cash_register(self):
        self.ensure_one()
        if self.type not in ("bank", "cash"):
            raise UserError(_("A cash register can only be created from a bank or cash journal."))
        register = self.env["cash.register"].search(
            [("journal_id", "=", self.id)], limit=1
        )
        if not register:
            register = self.env["cash.register"].create({"journal_id": self.id})
        return {
            "type": "ir.actions.act_window",
            "name": register.display_name,
            "res_model": "cash.register",
            "view_mode": "form",
            "res_id": register.id,
            "target": "current",
        }


class CashRegister(models.Model):
    _name = "cash.register"
    _description = "Cash Register"
    _order = "name"
    _check_company_auto = True

    name = fields.Char(compute="_compute_name", store=True)
    journal_id = fields.Many2one(
        "account.journal",
        required=True,
        ondelete="restrict",
        check_company=True,
    )
    company_id = fields.Many2one(
        related="journal_id.company_id", store=True, readonly=True
    )
    currency_id = fields.Many2one(
        "res.currency", compute="_compute_currency_id", store=True
    )
    opening_balance = fields.Monetary(
        string="Opening Balance",
        currency_field="currency_id",
        default=0.0,
        help="Starting balance used when reconciling the first statement.",
    )
    balance = fields.Monetary(
        compute="_compute_balance",
        currency_field="currency_id",
        string="Register Balance",
    )
    transaction_ids = fields.One2many(
        "cash.register.transaction", "register_id", string="Transactions"
    )
    filtered_transaction_ids = fields.One2many(
        "cash.register.transaction",
        "register_id",
        compute="_compute_filtered_transactions",
        string="Filtered Transactions",
    )
    transaction_search = fields.Char(
        string="Search all transaction fields",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_date = fields.Date(
        string="Date",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_description = fields.Char(
        string="Description",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_account_id = fields.Many2one(
        "account.account",
        string="Account",
        check_company=True,
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_deposit = fields.Char(
        string="Deposit",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_withdrawal = fields.Char(
        string="Withdrawal",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_balance = fields.Char(
        string="Balance",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_reconciled = fields.Selection(
        [
            ("all", "All"),
            ("reconciled", "Reconciled"),
            ("unreconciled", "Not Reconciled"),
        ],
        string="R",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    transaction_filter_state = fields.Selection(
        [("all", "All"), ("draft", "Draft"), ("posted", "Posted")],
        string="Status",
        compute="_compute_transaction_filter_defaults",
        inverse="_inverse_transaction_filter_defaults",
    )
    statement_ids = fields.One2many(
        "cash.register.statement", "register_id", string="Statements"
    )

    _sql_constraints = [
        (
            "cash_register_journal_unique",
            "unique(journal_id)",
            "A cash register already exists for this journal.",
        ),
    ]

    @api.depends("journal_id.name")
    def _compute_name(self):
        for register in self:
            register.name = register.journal_id.name or _("Cash Register")

    @api.depends(
        "journal_id.currency_id",
        "journal_id.default_account_id.currency_id",
        "company_id.currency_id",
    )
    def _compute_currency_id(self):
        for register in self:
            register.currency_id = (
                register.journal_id.currency_id
                or register.journal_id.default_account_id.currency_id
                or register.company_id.currency_id
            )

    @api.depends(
        "opening_balance",
        "transaction_ids.debit",
        "transaction_ids.credit",
        "transaction_ids.state",
    )
    def _compute_balance(self):
        for register in self:
            posted = register.transaction_ids.filtered(
                lambda transaction: transaction.state == "posted"
            )
            register.balance = register.opening_balance + sum(
                posted.mapped(lambda transaction: transaction.debit - transaction.credit)
            )

    @api.depends_context("uid")
    def _compute_transaction_filter_defaults(self):
        for register in self:
            register.transaction_search = False
            register.transaction_filter_date = False
            register.transaction_filter_description = False
            register.transaction_filter_account_id = False
            register.transaction_filter_deposit = False
            register.transaction_filter_withdrawal = False
            register.transaction_filter_balance = False
            register.transaction_filter_reconciled = "all"
            register.transaction_filter_state = "all"

    def _inverse_transaction_filter_defaults(self):
        return None

    @api.depends(
        "opening_balance",
        "transaction_search",
        "transaction_filter_date",
        "transaction_filter_description",
        "transaction_filter_account_id",
        "transaction_filter_deposit",
        "transaction_filter_withdrawal",
        "transaction_filter_balance",
        "transaction_filter_reconciled",
        "transaction_filter_state",
        "transaction_ids",
        "transaction_ids.date",
        "transaction_ids.description",
        "transaction_ids.account_id",
        "transaction_ids.account_id.name",
        "transaction_ids.account_id.code",
        "transaction_ids.debit",
        "transaction_ids.credit",
        "transaction_ids.state",
        "transaction_ids.is_reconciled",
    )
    def _compute_filtered_transactions(self):
        transaction_model = self.env["cash.register.transaction"]
        for register in self:
            transactions = transaction_model.search(
                [("register_id", "=", register.id)], order="date, id"
            )
            running_balance = register.opening_balance
            visible_ids = []
            query = (register.transaction_search or "").strip().casefold()
            description_filter = (
                register.transaction_filter_description or ""
            ).strip().casefold()
            account_filter = register.transaction_filter_account_id
            deposit_filter = (
                register.transaction_filter_deposit or ""
            ).strip().casefold()
            withdrawal_filter = (
                register.transaction_filter_withdrawal or ""
            ).strip().casefold()
            balance_filter = (
                register.transaction_filter_balance or ""
            ).strip().casefold()

            def amount_search_values(amount):
                rounded = register.currency_id.round(amount)
                return {
                    str(rounded),
                    f"{rounded:.{register.currency_id.decimal_places}f}",
                    f"{rounded:g}",
                }

            for transaction in transactions:
                if transaction.state == "posted":
                    running_balance += transaction.debit - transaction.credit
                balance = running_balance
                account_name = transaction.account_id.display_name or ""
                account_code = transaction.account_id.code or ""
                reconciled_text = (
                    _("Reconciled") if transaction.is_reconciled else _("Not Reconciled")
                )
                state_text = (
                    _("Draft") if transaction.state == "draft" else _("Posted")
                )
                amount_values = (
                    transaction.debit,
                    transaction.credit,
                    balance,
                )

                if query:
                    searchable_values = [
                        fields.Date.to_string(transaction.date) or "",
                        transaction.description or "",
                        account_name,
                        account_code,
                        state_text,
                        transaction.state,
                        reconciled_text,
                        "reconciled"
                        if transaction.is_reconciled
                        else "unreconciled",
                        "true" if transaction.is_reconciled else "false",
                        "R" if transaction.is_reconciled else "",
                        " ".join(
                            value
                            for amount in amount_values
                            for value in amount_search_values(amount)
                        ),
                    ]
                    if query not in " ".join(searchable_values).casefold():
                        continue

                if (
                    register.transaction_filter_date
                    and transaction.date != register.transaction_filter_date
                ):
                    continue
                if description_filter and description_filter not in (
                    transaction.description or ""
                ).casefold():
                    continue
                if account_filter and transaction.account_id != account_filter:
                    continue
                if deposit_filter and not any(
                    deposit_filter in value.casefold()
                    for value in amount_search_values(transaction.debit)
                ):
                    continue
                if withdrawal_filter and not any(
                    withdrawal_filter in value.casefold()
                    for value in amount_search_values(transaction.credit)
                ):
                    continue
                if balance_filter and not any(
                    balance_filter in value.casefold()
                    for value in amount_search_values(balance)
                ):
                    continue
                if (
                    register.transaction_filter_reconciled == "reconciled"
                    and not transaction.is_reconciled
                ):
                    continue
                if (
                    register.transaction_filter_reconciled == "unreconciled"
                    and transaction.is_reconciled
                ):
                    continue
                if (
                    register.transaction_filter_state
                    not in (False, "all", transaction.state)
                ):
                    continue
                visible_ids.append(transaction.id)

            register.filtered_transaction_ids = transaction_model.browse(visible_ids)

    @api.constrains("journal_id")
    def _check_journal(self):
        for register in self:
            journal = register.journal_id
            if journal.type not in ("bank", "cash"):
                raise ValidationError(
                    _("Cash registers require a bank or cash journal.")
                )
            if not journal.default_account_id:
                raise ValidationError(
                    _("Configure a default liquidity account on the journal first.")
                )

    def write(self, vals):
        if "opening_balance" in vals and any(
            register.transaction_ids.filtered(lambda tx: tx.state == "posted")
            or register.statement_ids
            for register in self
        ):
            raise UserError(
                _("The opening balance cannot be changed after posting transactions or creating statements.")
            )
        return super().write(vals)

    def action_new_transaction(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("New Transaction"),
            "res_model": "cash.register.transaction",
            "view_mode": "form",
            "view_id": self.env.ref(
                "cash_app.view_cash_register_transaction_form"
            ).id,
            "target": "new",
            "context": {"default_register_id": self.id},
        }

    def action_new_statement(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("New Statement Reconciliation"),
            "res_model": "cash.register.statement",
            "view_mode": "form",
            "target": "current",
            "context": {
                "default_register_id": self.id,
                "default_statement_date": fields.Date.context_today(self),
            },
        }


class CashRegisterTransaction(models.Model):
    _name = "cash.register.transaction"
    _description = "Cash Register Transaction"
    _order = "date, id"
    _check_company_auto = True

    register_id = fields.Many2one(
        "cash.register", required=True, ondelete="restrict", check_company=True
    )
    journal_id = fields.Many2one(
        related="register_id.journal_id", store=True, readonly=True
    )
    company_id = fields.Many2one(
        related="register_id.company_id", store=True, readonly=True
    )
    currency_id = fields.Many2one(
        related="register_id.currency_id", store=True, readonly=True
    )
    date = fields.Date(required=True, default=fields.Date.context_today)
    description = fields.Char(required=True)
    account_id = fields.Many2one(
        "account.account",
        string="Account",
        required=True,
        check_company=True,
    )
    debit = fields.Monetary(currency_field="currency_id", default=0.0)
    credit = fields.Monetary(currency_field="currency_id", default=0.0)
    balance = fields.Monetary(
        compute="_compute_balance", currency_field="currency_id"
    )
    is_reconciled = fields.Boolean(
        string="R", compute="_compute_is_reconciled", store=True
    )
    state = fields.Selection(
        [("draft", "Draft"), ("posted", "Posted")],
        required=True,
        default="draft",
        copy=False,
    )
    move_id = fields.Many2one(
        "account.move", string="Journal Entry", readonly=True, copy=False
    )
    statement_line_ids = fields.One2many(
        "cash.register.statement.line", "transaction_id", string="Statement Matches"
    )

    @api.depends("statement_line_ids.statement_id.state")
    def _compute_is_reconciled(self):
        for transaction in self:
            transaction.is_reconciled = any(
                line.statement_id.state == "reconciled"
                for line in transaction.statement_line_ids
            )

    @api.depends(
        "register_id",
        "register_id.opening_balance",
        "date",
        "debit",
        "credit",
        "state",
    )
    def _compute_balance(self):
        for transaction in self.filtered(lambda item: not item.register_id):
            transaction.balance = 0.0
        for register in self.mapped("register_id"):
            posted = self.search(
                [
                    ("register_id", "=", register.id),
                    ("state", "=", "posted"),
                ],
                order="date, id",
            )
            running_balance = register.opening_balance
            posted_balances = {}
            for transaction in posted:
                running_balance += transaction.debit - transaction.credit
                posted_balances[transaction.id] = running_balance

            for transaction in self.filtered(
                lambda item: item.register_id == register
            ):
                if isinstance(transaction.id, int) and transaction.id in posted_balances:
                    transaction.balance = posted_balances[transaction.id]
                    continue
                balance = register.opening_balance
                for posted_transaction in posted:
                    if not transaction.date or posted_transaction.date > transaction.date:
                        break
                    if (
                        posted_transaction.date < transaction.date
                        or not isinstance(transaction.id, int)
                        or posted_transaction.id <= transaction.id
                    ):
                        balance += (
                            posted_transaction.debit - posted_transaction.credit
                        )
                transaction.balance = balance

    @api.constrains("debit", "credit", "currency_id")
    def _check_amounts(self):
        for transaction in self:
            if transaction.debit < 0 or transaction.credit < 0:
                raise ValidationError(_("Debit and credit amounts cannot be negative."))
            if transaction.currency_id.is_zero(transaction.debit) == (
                transaction.currency_id.is_zero(transaction.credit)
            ):
                raise ValidationError(
                    _("Enter an amount in either Debit or Credit, but not both.")
                )

    @api.constrains("account_id", "register_id")
    def _check_category_account(self):
        for transaction in self:
            if (
                transaction.account_id
                and transaction.register_id.journal_id.default_account_id
                == transaction.account_id
            ):
                raise ValidationError(
                    _("Choose a category account other than the journal's liquidity account.")
                )

    def write(self, vals):
        if {"state", "move_id"}.intersection(vals):
            raise UserError(
                _("Use the Post or Reset to Draft action to change a transaction's accounting state.")
            )
        protected_fields = {
            "register_id",
            "date",
            "description",
            "account_id",
            "debit",
            "credit",
        }
        if protected_fields.intersection(vals) and any(
            transaction.state == "posted" for transaction in self
        ):
            raise UserError(_("Posted transactions cannot be edited."))
        return super().write(vals)

    def _check_not_in_reconciled_statement(self):
        reconciled_lines = self.mapped("statement_line_ids").filtered(
            lambda line: line.statement_id.state == "reconciled"
        )
        if reconciled_lines:
            raise UserError(
                _("Transactions in a reconciled statement cannot be reset or deleted.")
            )

    def _remove_linked_accounting_moves(self):
        for transaction in self:
            move = transaction.move_id
            if not move:
                continue
            if move.state == "posted":
                move.line_ids.remove_move_reconcile()
                move.button_draft()
            move.unlink()

    def action_reset_to_draft(self):
        if any(transaction.state != "posted" for transaction in self):
            raise UserError(_("Only posted transactions can be reset to draft."))
        self._check_not_in_reconciled_statement()
        self.mapped("statement_line_ids").unlink()
        self._remove_linked_accounting_moves()
        for transaction in self:
            super(CashRegisterTransaction, transaction).write(
                {"move_id": False, "state": "draft"}
            )
        return True

    def action_delete_transaction(self):
        self.ensure_one()
        register_id = self.register_id.id
        register_name = self.register_id.display_name
        self.unlink()
        return {
            "type": "ir.actions.act_window",
            "name": register_name,
            "res_model": "cash.register",
            "view_mode": "form",
            "res_id": register_id,
            "target": "current",
        }

    @api.model
    def get_description_suggestions(self, register_id):
        register = self.env["cash.register"].search(
            [("id", "=", register_id)], limit=1
        )
        if not register:
            raise UserError(_("The selected cash register is unavailable."))
        transactions = self.search(
            [
                ("company_id", "=", register.company_id.id),
                ("state", "=", "posted"),
                ("description", "!=", False),
            ],
            order="date desc, id desc",
            limit=500,
        )
        return list(dict.fromkeys(transactions.mapped("description")))[:100]

    def unlink(self):
        self._check_not_in_reconciled_statement()
        self.mapped("statement_line_ids").unlink()
        self._remove_linked_accounting_moves()
        return super().unlink()

    def action_post(self):
        register_ids = self.mapped("register_id").ids
        if len(register_ids) != 1:
            raise UserError(_("Post transactions for one register at a time."))
        for transaction in self:
            if transaction.state != "draft":
                continue
            journal = transaction.register_id.journal_id
            liquidity_account = journal.default_account_id
            if not liquidity_account:
                raise UserError(
                    _("Configure a default liquidity account on the journal first.")
                )
            if (
                transaction.account_id.currency_id
                and transaction.account_id.currency_id != transaction.currency_id
            ):
                raise UserError(
                    _("The category account is restricted to a different currency.")
                )
            amount = transaction.debit or transaction.credit
            company = transaction.company_id
            company_amount = transaction.currency_id._convert(
                amount, company.currency_id, company, transaction.date
            )
            company_amount = company.currency_id.round(company_amount)
            bank_signed_amount = transaction.debit - transaction.credit
            line_name = transaction.description or _("Cash register transaction")
            move = self.env["account.move"].create(
                {
                    "move_type": "entry",
                    "date": transaction.date,
                    "journal_id": journal.id,
                    "company_id": company.id,
                    "ref": transaction.description,
                    "line_ids": [
                        Command.create(
                            {
                                "name": line_name,
                                "account_id": liquidity_account.id,
                                "debit": company_amount if bank_signed_amount > 0 else 0.0,
                                "credit": company_amount if bank_signed_amount < 0 else 0.0,
                                "currency_id": transaction.currency_id.id,
                                "amount_currency": bank_signed_amount,
                            }
                        ),
                        Command.create(
                            {
                                "name": line_name,
                                "account_id": transaction.account_id.id,
                                "debit": company_amount if bank_signed_amount < 0 else 0.0,
                                "credit": company_amount if bank_signed_amount > 0 else 0.0,
                                "currency_id": transaction.currency_id.id,
                                "amount_currency": -bank_signed_amount,
                            }
                        ),
                    ],
                }
            )
            move.action_post()
            super(CashRegisterTransaction, transaction).write(
                {"move_id": move.id, "state": "posted"}
            )
        register = self[:1].register_id
        return {
            "type": "ir.actions.act_window",
            "name": register.display_name,
            "res_model": "cash.register",
            "view_mode": "form",
            "view_id": self.env.ref("cash_app.view_cash_register_form").id,
            "res_id": register.id,
            "target": "main",
        }

    def action_post_and_new(self):
        self.ensure_one()
        register_id = self.register_id.id
        self.action_post()
        return {
            "type": "ir.actions.act_window",
            "name": _("New Transaction"),
            "res_model": "cash.register.transaction",
            "view_mode": "form",
            "view_id": self.env.ref(
                "cash_app.view_cash_register_transaction_form"
            ).id,
            "target": "new",
            "context": {"default_register_id": register_id},
        }


class CashRegisterStatement(models.Model):
    _name = "cash.register.statement"
    _description = "Cash Register Statement"
    _order = "statement_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(compute="_compute_name", store=True)
    register_id = fields.Many2one(
        "cash.register", required=True, ondelete="restrict", check_company=True
    )
    company_id = fields.Many2one(
        related="register_id.company_id", store=True, readonly=True
    )
    currency_id = fields.Many2one(
        related="register_id.currency_id", store=True, readonly=True
    )
    statement_date = fields.Date(required=True, default=fields.Date.context_today)
    opening_balance = fields.Monetary(
        currency_field="currency_id", required=True, default=0.0
    )
    ending_balance = fields.Monetary(currency_field="currency_id", required=True)
    amount_remaining = fields.Monetary(
        compute="_compute_amount_remaining",
        currency_field="currency_id",
        string="Amount Left to Balance",
    )
    line_ids = fields.One2many(
        "cash.register.statement.line", "statement_id", string="Transactions"
    )
    state = fields.Selection(
        [("draft", "In Progress"), ("reconciled", "Reconciled")],
        required=True,
        default="draft",
        copy=False,
    )

    @api.depends("register_id", "statement_date")
    def _compute_name(self):
        for statement in self:
            statement.name = _("%(register)s - %(date)s") % {
                "register": statement.register_id.name or _("Cash Register"),
                "date": statement.statement_date or "",
            }

    @api.depends(
        "opening_balance",
        "ending_balance",
        "line_ids.selected",
        "line_ids.transaction_id.debit",
        "line_ids.transaction_id.credit",
    )
    def _compute_amount_remaining(self):
        for statement in self:
            selected = statement.line_ids.filtered("selected")
            cleared_amount = sum(
                line.transaction_id.debit - line.transaction_id.credit
                for line in selected
            )
            statement.amount_remaining = (
                statement.ending_balance - statement.opening_balance - cleared_amount
            )

    @api.onchange("register_id")
    def _onchange_register_id(self):
        if self.register_id:
            previous = self.search(
                [
                    ("register_id", "=", self.register_id.id),
                    ("state", "=", "reconciled"),
                ],
                order="statement_date desc, id desc",
                limit=1,
            )
            self.opening_balance = (
                previous.ending_balance
                if previous
                else self.register_id.opening_balance
            )

    @api.model_create_multi
    def create(self, vals_list):
        prepared_vals = []
        for vals in vals_list:
            vals = dict(vals)
            register_id = vals.get("register_id")
            if register_id and "opening_balance" not in vals:
                register = self.env["cash.register"].browse(register_id)
                previous = self.search(
                    [
                        ("register_id", "=", register.id),
                        ("state", "=", "reconciled"),
                    ],
                    order="statement_date desc, id desc",
                    limit=1,
                )
                vals["opening_balance"] = (
                    previous.ending_balance if previous else register.opening_balance
                )
            prepared_vals.append(vals)
        return super().create(prepared_vals)

    @api.constrains("register_id", "statement_date")
    def _check_statement_date(self):
        for statement in self:
            later_statement = self.search(
                [
                    ("register_id", "=", statement.register_id.id),
                    ("state", "=", "reconciled"),
                    ("statement_date", ">=", statement.statement_date),
                    ("id", "!=", statement.id),
                ],
                limit=1,
            )
            if later_statement:
                raise ValidationError(
                    _("A statement date must be later than the last reconciled statement.")
                )

    def write(self, vals):
        if "state" in vals:
            raise UserError(_("Use the Reconcile action to change a statement's state."))
        if any(statement.state == "reconciled" for statement in self):
            raise UserError(_("Reconciled statements cannot be edited."))
        return super().write(vals)

    def unlink(self):
        if any(statement.state == "reconciled" for statement in self):
            raise UserError(_("Reconciled statements cannot be deleted."))
        return super().unlink()

    def action_load_transactions(self):
        for statement in self:
            if statement.state != "draft":
                raise UserError(_("Only in-progress statements can load transactions."))
            statement.line_ids.unlink()
            already_linked = self.env["cash.register.statement.line"].search(
                [("statement_id", "!=", statement.id)]
            ).mapped("transaction_id").ids
            transactions = self.env["cash.register.transaction"].search(
                [
                    ("register_id", "=", statement.register_id.id),
                    ("state", "=", "posted"),
                    ("date", "<=", statement.statement_date),
                    ("id", "not in", already_linked),
                ],
                order="date, id",
            )
            self.env["cash.register.statement.line"].create(
                [
                    {
                        "statement_id": statement.id,
                        "transaction_id": transaction.id,
                    }
                    for transaction in transactions
                ]
            )
        return True

    def action_reconcile(self):
        for statement in self:
            if statement.state != "draft":
                continue
            if any(
                line.transaction_id.state != "posted"
                or line.transaction_id.date > statement.statement_date
                for line in statement.line_ids
            ):
                raise UserError(
                    _("Only posted transactions dated on or before the statement date can be reconciled.")
                )
            if not statement.currency_id.is_zero(statement.amount_remaining):
                raise UserError(
                    _("The statement can only be reconciled when the amount left to balance is zero.")
                )
            (statement.line_ids - statement.line_ids.filtered("selected")).unlink()
            super(CashRegisterStatement, statement).write({"state": "reconciled"})
        return True


class CashRegisterStatementLine(models.Model):
    _name = "cash.register.statement.line"
    _description = "Cash Register Statement Transaction"
    _order = "date, id"
    _check_company_auto = True

    statement_id = fields.Many2one(
        "cash.register.statement",
        required=True,
        ondelete="cascade",
        check_company=True,
    )
    company_id = fields.Many2one(
        related="statement_id.company_id", store=True, readonly=True
    )
    transaction_id = fields.Many2one(
        "cash.register.transaction", required=True, ondelete="restrict", check_company=True
    )
    selected = fields.Boolean(string="Reconcile", default=False)
    date = fields.Date(related="transaction_id.date", store=True, readonly=True)
    description = fields.Char(
        related="transaction_id.description", store=True, readonly=True
    )
    account_id = fields.Many2one(
        related="transaction_id.account_id", store=True, readonly=True
    )
    debit = fields.Monetary(
        related="transaction_id.debit",
        currency_field="currency_id",
        store=True,
        readonly=True,
    )
    credit = fields.Monetary(
        related="transaction_id.credit",
        currency_field="currency_id",
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        related="statement_id.currency_id", store=True, readonly=True
    )

    _sql_constraints = [
        (
            "cash_register_statement_transaction_unique",
            "unique(transaction_id)",
            "A transaction can only be included in one statement.",
        ),
    ]

    @api.constrains("statement_id", "transaction_id")
    def _check_same_register(self):
        for line in self:
            if line.statement_id.state == "reconciled":
                raise ValidationError(
                    _("Reconciled statements cannot be changed.")
                )
            if line.statement_id.register_id != line.transaction_id.register_id:
                raise ValidationError(
                    _("A statement can only contain transactions from its register.")
                )
            if line.transaction_id.state != "posted":
                raise ValidationError(
                    _("Only posted transactions can be included in a statement.")
                )
            if line.transaction_id.date > line.statement_id.statement_date:
                raise ValidationError(
                    _("A statement cannot contain transactions dated after its statement date.")
                )

    def write(self, vals):
        if any(line.statement_id.state == "reconciled" for line in self):
            raise UserError(_("Transactions in a reconciled statement cannot be edited."))
        return super().write(vals)

    def unlink(self):
        if any(line.statement_id.state == "reconciled" for line in self):
            raise UserError(_("Transactions in a reconciled statement cannot be deleted."))
        return super().unlink()
