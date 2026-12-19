from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestTransactionSearch(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        accounts = cls.env["account.account"].create([
            {"name": "Cash Search Bank 1", "code": "987601", "account_type": "asset_cash"},
            {"name": "Cash Search Bank 2", "code": "987602", "account_type": "asset_cash"},
            {"name": "Cash Search Category", "code": "987603", "account_type": "expense"},
        ])
        journals = cls.env["account.journal"].create([
            {
                "name": "Cash Search Bank 1",
                "code": "CSB1",
                "type": "bank",
                "default_account_id": accounts[0].id,
            },
            {
                "name": "Cash Search Bank 2",
                "code": "CSB2",
                "type": "bank",
                "default_account_id": accounts[1].id,
            },
        ])
        cls.registers = cls.env["cash.register"].create([
            {"journal_id": journal.id, "opening_balance": 100.0}
            for journal in journals
        ])
        cls.transactions = cls.env["cash.register.transaction"].create([
            {
                "register_id": register.id,
                "date": "2026-01-05",
                "description": "Search test",
                "account_id": accounts[2].id,
                "debit": 1.0,
            }
            for register in cls.registers
        ])

    def test_register_action_uses_removable_search_default(self):
        action = self.registers[0].action_open_transactions()
        self.assertIn(action.get("domain"), (False, None, [], "[]"))
        self.assertEqual(
            action["context"]["search_default_register_id"], self.registers[0].id
        )
        self.assertNotIn("cash_transaction_register_id", action["context"])

    def test_balance_search_is_not_restricted_by_old_register_context(self):
        transactions = self.env["cash.register.transaction"].with_context(
            cash_transaction_register_id=self.registers[0].id
        ).search([
            ("id", "in", self.transactions.ids),
            ("balance", "=", 100.0),
        ])
        self.assertEqual(set(transactions.ids), set(self.transactions.ids))

    def test_return_to_list_has_no_fixed_register_domain(self):
        action = self.transactions[0].with_context(
            cash_transaction_list=True,
            cash_transaction_register_id=self.registers[0].id,
        )._action_return_to_transaction_list()
        self.assertIn(action.get("domain"), (False, None, [], "[]"))
